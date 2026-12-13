"""The blueprints run as automations against the integration."""

from __future__ import annotations

import asyncio
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

from homeassistant.components.automation.config import AUTOMATION_BLUEPRINT_SCHEMA
from homeassistant.components.blueprint.models import Blueprint, BlueprintInputs
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.template import Template
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from homeassistant.util.yaml import load_yaml
from pytest_homeassistant_custom_component.common import async_fire_time_changed, async_mock_service

from custom_components.kwhere.const import DOMAIN

from .conftest import VEHICLE_ID, payload

FOLDER = Path(__file__).parent.parent / "blueprints" / "automation" / "kwhere"


async def _automation(hass, name: str, inputs: dict) -> None:
    blueprint = Blueprint(load_yaml(FOLDER / name), expected_domain="automation", schema=AUTOMATION_BLUEPRINT_SCHEMA)
    config = BlueprintInputs(blueprint, {"use_blueprint": {"path": name, "input": inputs}}).async_substitute()
    config["id"] = name
    assert await async_setup_component(hass, "automation", {"automation": [config]})
    await hass.async_block_till_done()


async def _settle() -> None:
    """A running automation waits for a trigger; async_block_till_done would wait with it."""
    for _ in range(20):
        await asyncio.sleep(0)


async def _later(hass, freezer, minutes: float) -> None:
    freezer.tick(timedelta(minutes=minutes))
    async_fire_time_changed(hass, dt_util.utcnow())
    await _settle()


async def test_report_wallbox_charging(hass, setup, mock_api, freezer) -> None:
    device = dr.async_get(hass).async_get_device(identifiers={(DOMAIN, VEHICLE_ID)})
    hass.states.async_set("sensor.wallbox_status", "idle")
    hass.states.async_set("sensor.wallbox_energy", "1000000", {"unit_of_measurement": "Wh"})
    await _automation(
        hass,
        "report_wallbox_charging.yaml",
        {
            "kwhere": setup.entry_id,
            "vehicle": device.id,
            "charging": "sensor.wallbox_status",
            "charging_state": "charging",
            "meter": "sensor.wallbox_energy",
            "price": 0.3,
        },
    )
    start = dt_util.utcnow()
    hass.states.async_set("sensor.wallbox_status", "charging")
    await _settle()
    await _later(hass, freezer, 90)
    hass.states.async_set("sensor.wallbox_energy", "1012500", {"unit_of_measurement": "Wh"})
    hass.states.async_set("sensor.wallbox_status", "idle")
    await _settle()
    await _later(hass, freezer, 1)
    assert not mock_api.report.called
    await _later(hass, freezer, 2)

    kwargs = mock_api.report.call_args.kwargs
    assert kwargs["energy_kwh"] == 12.5
    assert kwargs["cost"] == 3.75
    assert kwargs["vehicle_id"] == VEHICLE_ID
    assert abs((kwargs["start"] - start).total_seconds()) < 2
    assert abs((kwargs["end"] - (start + timedelta(minutes=90))).total_seconds()) < 2


async def test_report_skips_tiny_sessions(hass, setup, mock_api, freezer) -> None:
    hass.states.async_set("binary_sensor.wallbox_charging", "off")
    hass.states.async_set("sensor.wallbox_energy", "500.0", {"unit_of_measurement": "kWh"})
    await _automation(
        hass,
        "report_wallbox_charging.yaml",
        {"kwhere": setup.entry_id, "charging": "binary_sensor.wallbox_charging", "meter": "sensor.wallbox_energy"},
    )
    hass.states.async_set("binary_sensor.wallbox_charging", "on")
    await _settle()
    hass.states.async_set("sensor.wallbox_energy", "500.05", {"unit_of_measurement": "kWh"})
    hass.states.async_set("binary_sensor.wallbox_charging", "off")
    await _later(hass, freezer, 1)
    await _later(hass, freezer, 2)
    assert not mock_api.report.called


async def test_charge_to_target(hass, setup, mock_api) -> None:
    calls = async_mock_service(hass, "switch", "turn_off")
    hass.states.async_set("switch.wallbox", "on")
    await _automation(
        hass,
        "charge_to_target.yaml",
        {"soc_sensor": "sensor.family_car_state_of_charge", "target": 60, "charger": "switch.wallbox"},
    )
    fresh = payload()
    fresh["vehicles"][0]["status"]["soc"] = 61
    mock_api.vehicles.return_value = fresh
    await setup.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert len(calls) == 1
    assert calls[0].data["entity_id"] == ["switch.wallbox"]


async def test_plug_in_reminder(hass, setup, mock_api, freezer) -> None:
    """The phone notification is a mobile_app device action; it is replaced by a mock here."""
    phone = dr.async_get(hass).async_get_or_create(
        config_entry_id=setup.entry_id, identifiers={("mobile_app", "phone")}, name="Phone"
    )

    async def validate(hass, config):
        return config

    with (
        patch("homeassistant.components.device_automation.action.async_validate_action_config", validate),
        patch("homeassistant.components.device_automation.action.async_call_action_from_config") as notify,
    ):
        await _automation(
            hass,
            "plug_in_reminder.yaml",
            {
                "trip_event": "event.family_car_trip",
                "soc_sensor": "sensor.family_car_state_of_charge",
                "threshold": 60,
                "place": "home",
                "notify_device": phone.id,
            },
        )

        async def trip(trip_id: str, place: str) -> None:
            # Event states are timestamps in milliseconds: two events in the same millisecond are one state.
            freezer.tick(timedelta(seconds=1))
            fresh = payload()
            fresh["vehicles"][0]["last_trip"] = {"id": trip_id, "end_location": place}
            mock_api.vehicles.return_value = fresh
            await setup.runtime_data.async_refresh()
            await hass.async_block_till_done()

        await trip("A1000000-0000-4000-8000-000000000008", "Work")
        assert not notify.called
        await trip("A1000000-0000-4000-8000-000000000009", "Home")
        assert notify.call_count == 1
        config = notify.call_args.args[1]
        assert config["device_id"] == phone.id
        assert Template(config["message"], hass).async_render(dict(notify.call_args.args[2])) == "54 %"
