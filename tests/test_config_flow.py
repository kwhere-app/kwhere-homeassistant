"""Setup, reauth, reconfigure and options."""

from __future__ import annotations

from unittest.mock import patch

from homeassistant.config_entries import SOURCE_USER
from homeassistant.data_entry_flow import FlowResultType
import pytest

from custom_components.kwhere.api import (
    KWhereAuthError,
    KWhereError,
    KWherePremiumError,
    KWhereScopeError,
)
from custom_components.kwhere.const import CONF_API_KEY, DOMAIN, OPT_HIDDEN, OPT_METERS

from .conftest import ACCOUNT_ID, KEY, SECOND_ID, VEHICLE_ID, payload


async def test_user_flow(hass, mock_api) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["type"] is FlowResultType.FORM
    with patch("custom_components.kwhere.async_setup_entry", return_value=True):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_API_KEY: f"  {KEY} "})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "kWhere"
    assert result["data"] == {CONF_API_KEY: KEY}
    assert result["result"].unique_id == ACCOUNT_ID


@pytest.mark.parametrize(
    ("side_effect", "error"),
    [
        (KWhereAuthError("x", 401), "invalid_auth"),
        (KWhereScopeError("x", 403), "missing_scope"),
        (KWherePremiumError("x", 403), "premium_required"),
        (KWhereError("x"), "cannot_connect"),
        (RuntimeError("x"), "unknown"),
    ],
)
async def test_user_flow_errors_recover(hass, mock_api, side_effect, error) -> None:
    mock_api.vehicles.side_effect = side_effect
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_API_KEY: KEY})
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": error}

    mock_api.vehicles.side_effect = None
    with patch("custom_components.kwhere.async_setup_entry", return_value=True):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_API_KEY: KEY})
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_missing_account_id(hass, mock_api) -> None:
    mock_api.vehicles.return_value = {"vehicles": []}
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_API_KEY: KEY})
    assert result["errors"] == {"base": "unknown"}


async def test_already_configured(hass, mock_api, entry) -> None:
    entry.add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_API_KEY: KEY})
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_reauth(hass, setup, mock_api) -> None:
    result = await setup.start_reauth_flow(hass)
    assert result["step_id"] == "reauth_confirm"
    mock_api.vehicles.side_effect = KWhereAuthError("x", 401)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_API_KEY: "kwha_old"})
    assert result["errors"] == {"base": "invalid_auth"}
    mock_api.vehicles.side_effect = None
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_API_KEY: "kwha_new"})
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert setup.data[CONF_API_KEY] == "kwha_new"


async def test_reauth_wrong_account(hass, setup, mock_api) -> None:
    result = await setup.start_reauth_flow(hass)
    other = payload()
    other["account_id"] = "someone-else"
    mock_api.vehicles.return_value = other
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_API_KEY: "kwha_other"})
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "wrong_account"
    assert setup.data[CONF_API_KEY] == KEY


async def test_reconfigure(hass, setup, mock_api) -> None:
    result = await setup.start_reconfigure_flow(hass)
    assert result["step_id"] == "reconfigure"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_API_KEY: "kwha_new"})
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert setup.data[CONF_API_KEY] == "kwha_new"


async def test_options(hass, setup, mock_api) -> None:
    result = await hass.config_entries.options.async_init(setup.entry_id)
    assert result["step_id"] == "init"
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"vehicles": [VEHICLE_ID]})
    assert result["step_id"] == "meter"
    assert result["description_placeholders"] == {"vehicle": "Family car"}
    hass.states.async_set("sensor.wallbox_energy", "100", {"device_class": "energy", "unit_of_measurement": "kWh"})
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"meter": "sensor.wallbox_energy"})
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert setup.options == {OPT_HIDDEN: [SECOND_ID], OPT_METERS: {VEHICLE_ID: "sensor.wallbox_energy"}}
    # Reloaded: the hidden car has no entities any more, the estimate is there.
    assert hass.states.get("sensor.second_car_state_of_charge") is None
    assert hass.states.get("sensor.family_car_state_of_charge_estimated") is not None
