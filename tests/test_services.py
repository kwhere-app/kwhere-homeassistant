"""Action kwhere.report_charging."""

from __future__ import annotations

from datetime import UTC, datetime

from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import device_registry as dr
import pytest

from custom_components.kwhere.api import KWhereError, KWhereScopeError
from custom_components.kwhere.const import DOMAIN

from .conftest import VEHICLE_ID

CALL = {"start": "2026-12-12T19:00:00+01:00", "end": "2026-12-12T21:30:00Z", "energy_kwh": 23.4}


async def test_report_charging(hass, setup, mock_api) -> None:
    device = dr.async_get(hass).async_get_device(identifiers={(DOMAIN, VEHICLE_ID)})
    response = await hass.services.async_call(
        DOMAIN,
        "report_charging",
        {"config_entry_id": setup.entry_id, "vehicle": device.id, **CALL, "cost": 6.55, "currency": "eur"},
        blocking=True,
        return_response=True,
    )
    assert response == {
        "id": "C2000000-0000-4000-8000-000000000002",
        "vehicle_id": VEHICLE_ID,
        "created": True,
        "merged": False,
    }
    kwargs = mock_api.report.call_args.kwargs
    assert kwargs["start"] == datetime(2026, 12, 12, 18, 0, tzinfo=UTC)
    assert kwargs["end"] == datetime(2026, 12, 12, 21, 30, tzinfo=UTC)
    assert kwargs["vehicle_id"] == VEHICLE_ID
    assert kwargs["currency"] == "EUR"
    assert kwargs["cost"] == 6.55
    assert kwargs["pv_kwh"] is None


async def test_without_vehicle(hass, setup, mock_api) -> None:
    await hass.services.async_call(
        DOMAIN, "report_charging", {"config_entry_id": setup.entry_id, **CALL}, blocking=True
    )
    assert mock_api.report.call_args.kwargs["vehicle_id"] is None


@pytest.mark.parametrize(
    ("data", "key"),
    [
        ({"config_entry_id": "nope"}, "entry_not_found"),
        ({"vehicle": "unknown-device"}, "vehicle_not_found"),
        ({"end": "2026-12-12T17:00:00Z"}, "end_before_start"),
    ],
)
async def test_validation(hass, setup, data, key) -> None:
    with pytest.raises(ServiceValidationError) as caught:
        await hass.services.async_call(
            DOMAIN, "report_charging", {"config_entry_id": setup.entry_id, **CALL, **data}, blocking=True
        )
    assert caught.value.translation_key == key


@pytest.mark.parametrize(
    ("error", "key"),
    [
        (KWhereScopeError("x", 403, "forbidden", {"reason": "missing_scope"}), "missing_scope"),
        (KWhereError("x", 400, "bad_request", {"field": "vehicle_id", "reason": "vehicle_ambiguous"}), "rejected"),
        (KWhereError("timeout"), "cannot_connect"),
    ],
)
async def test_server_errors(hass, setup, mock_api, error, key) -> None:
    mock_api.report.side_effect = error
    with pytest.raises(HomeAssistantError) as caught:
        await hass.services.async_call(
            DOMAIN, "report_charging", {"config_entry_id": setup.entry_id, **CALL}, blocking=True
        )
    assert caught.value.translation_key == key


async def test_entry_not_loaded(hass, setup) -> None:
    await hass.config_entries.async_unload(setup.entry_id)
    with pytest.raises(ServiceValidationError) as caught:
        await hass.services.async_call(
            DOMAIN, "report_charging", {"config_entry_id": setup.entry_id, **CALL}, blocking=True
        )
    assert caught.value.translation_key == "entry_not_loaded"
