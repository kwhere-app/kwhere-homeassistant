"""Shared charging stations, monthly and yearly figures, advice and reminders (H7)."""

from __future__ import annotations

from homeassistant.const import STATE_OFF, STATE_ON, STATE_UNAVAILABLE
from homeassistant.helpers import device_registry as dr, entity_registry as er
from pytest_homeassistant_custom_component.common import async_mock_service

from custom_components.kwhere import async_remove_config_entry_device
from custom_components.kwhere.api import KWhereError
from custom_components.kwhere.const import DOMAIN, STATION_PREFIX
from custom_components.kwhere.diagnostics import async_get_config_entry_diagnostics

from .conftest import SLOW_ID, STATION_ID, flush, payload, stations
from .test_blueprints import _automation

FAST = "supermarket_fast_charger"
SLOW = "town_hall"


async def test_vehicle_extras(hass, setup) -> None:
    assert hass.states.get("sensor.family_car_distance_this_month").state == "812.5"
    cost = hass.states.get("sensor.family_car_charging_cost_this_month")
    assert cost.state == "38.4"
    assert cost.attributes["unit_of_measurement"] == "EUR"
    assert hass.states.get("sensor.family_car_savings_this_year").state == "1104.9"
    soc = hass.states.get("sensor.family_car_needed_state_of_charge")
    assert soc.state == "72"
    assert soc.attributes["day"] == "2026-12-14"
    assert hass.states.get("sensor.family_car_charging_advice").state == "charge"
    assert hass.states.get("sensor.family_car_battery_health").state == "94.5"
    aux = hass.states.get("sensor.family_car_12_v_battery")
    assert aux.state == "12.31"
    assert aux.attributes["unit_of_measurement"] == "V"
    assert hass.states.get("sensor.family_car_next_reminder").state == "Tyre check"
    assert hass.states.get("binary_sensor.family_car_reminder_due").state == STATE_ON
    tyres = hass.states.get("binary_sensor.family_car_tyre_change_advised")
    assert tyres.state == STATE_ON
    assert tyres.attributes["target"] == "winter"
    # Rarely needed values start disabled.
    registry = er.async_get(hass)
    assert registry.async_get("sensor.family_car_home_charging_share_this_year").disabled_by is not None


async def test_vehicle_extras_missing(hass, setup) -> None:
    """The second car's app does not send them: nothing breaks, the values are unknown."""
    assert hass.states.get("sensor.second_car_needed_state_of_charge").state == "unknown"
    assert hass.states.get("binary_sensor.second_car_reminder_due").state == STATE_OFF
    assert hass.states.get("binary_sensor.second_car_tyre_change_advised").state == STATE_OFF


async def test_station_entities(hass, setup) -> None:
    free = hass.states.get(f"sensor.{FAST}_free_charge_points")
    assert free.state == "2"
    assert free.attributes["total"] == 6
    assert free.attributes["out_of_order"] == 1
    assert hass.states.get(f"sensor.{FAST}_free_fast_chargers").state == "1"
    assert hass.states.get(f"sensor.{FAST}_status").state == "available"
    load = hass.states.get(f"sensor.{FAST}_usual_occupancy")
    assert load.state == "63"
    assert len(load.attributes["next_hours"]) == 12
    assert hass.states.get(f"sensor.{FAST}_usually_free_from").state == "2026-12-13T11:00:00+00:00"
    dc = hass.states.get(f"sensor.{FAST}_price_dc")
    assert dc.state == "0.69"
    assert dc.attributes["unit_of_measurement"] == "EUR/kWh"
    assert hass.states.get(f"binary_sensor.{FAST}_charge_point_free").state == STATE_ON
    device = dr.async_get(hass).async_get_device(identifiers={(DOMAIN, f"{STATION_PREFIX}{STATION_ID}")})
    assert device.name == "Supermarket fast charger"
    assert device.manufacturer == "Example Energy"


async def test_station_without_live_data(hass, setup) -> None:
    """A slow station without live status gets no fast charger or price sensor; its values stay unknown."""
    assert hass.states.get(f"sensor.{SLOW}_free_charge_points").state == "unknown"
    assert hass.states.get(f"sensor.{SLOW}_free_fast_chargers") is None
    assert hass.states.get(f"sensor.{SLOW}_price_ac") is None
    assert hass.states.get(f"binary_sensor.{SLOW}_charge_point_free").state == "unknown"
    assert hass.states.get("sensor.gone_free_charge_points") is None


async def test_stations_changed_event(hass, setup, mock_api) -> None:
    fresh = stations()
    fresh["stations"][0]["live"]["available"] = 0
    fresh["stations"][0]["state"] = "occupied"
    fresh["stations"].append({**stations()["stations"][1], "id": "ocm:1", "name": "Library"})
    mock_api.stations.return_value = fresh
    calls = mock_api.vehicles.call_count
    await mock_api.events.put(("stations_changed", {}))
    await flush(hass)
    assert hass.states.get(f"sensor.{FAST}_free_charge_points").state == "0"
    assert hass.states.get(f"binary_sensor.{FAST}_charge_point_free").state == STATE_OFF
    assert hass.states.get("sensor.library_status") is not None
    # The vehicle list is not fetched again for a station change.
    assert mock_api.vehicles.call_count == calls


async def test_station_unshared_unavailable_and_removable(hass, setup, mock_api) -> None:
    fresh = stations()
    fresh["stations"] = fresh["stations"][:1]
    mock_api.stations.return_value = fresh
    await setup.runtime_data.stations.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get(f"sensor.{SLOW}_status").state == STATE_UNAVAILABLE
    devices = dr.async_get(hass)
    gone = devices.async_get_device(identifiers={(DOMAIN, f"{STATION_PREFIX}{SLOW_ID}")})
    still = devices.async_get_device(identifiers={(DOMAIN, f"{STATION_PREFIX}{STATION_ID}")})
    assert await async_remove_config_entry_device(hass, setup, gone) is True
    assert await async_remove_config_entry_device(hass, setup, still) is False


async def test_station_server_down(hass, setup, mock_api) -> None:
    mock_api.stations.side_effect = KWhereError("down")
    await setup.runtime_data.stations.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get(f"sensor.{FAST}_status").state == STATE_UNAVAILABLE
    # The cars are not affected.
    assert hass.states.get("sensor.family_car_state_of_charge").state == "54.3"


async def test_diagnostics_hide_stations(hass, setup) -> None:
    result = await async_get_config_entry_diagnostics(hass, setup)
    text = str(result)
    assert STATION_ID not in text
    assert "Supermarket" not in text
    assert result["stations"][0]["live"]["available"] == 2


async def test_charge_to_target_from_sensor(hass, setup, mock_api) -> None:
    calls = async_mock_service(hass, "switch", "turn_off")
    hass.states.async_set("switch.wallbox", "on")
    await _automation(
        hass,
        "charge_to_target.yaml",
        {
            "soc_sensor": "sensor.family_car_state_of_charge",
            "target": 90,
            "target_sensor": "sensor.family_car_needed_state_of_charge",
            "charger": "switch.wallbox",
        },
    )
    fresh = payload()
    fresh["vehicles"][0]["status"]["soc"] = 71
    mock_api.vehicles.return_value = fresh
    await setup.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert not calls
    fresh = payload()
    fresh["vehicles"][0]["status"]["soc"] = 73
    mock_api.vehicles.return_value = fresh
    await setup.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert len(calls) == 1


async def test_charge_to_target_falls_back(hass, setup, mock_api) -> None:
    """Without a value from the target sensor the fixed target counts."""
    calls = async_mock_service(hass, "switch", "turn_off")
    hass.states.async_set("switch.wallbox", "on")
    fresh = payload()
    del fresh["vehicles"][0]["status"]["advice"]
    mock_api.vehicles.return_value = fresh
    await setup.runtime_data.async_refresh()
    await hass.async_block_till_done()
    await _automation(
        hass,
        "charge_to_target.yaml",
        {
            "soc_sensor": "sensor.family_car_state_of_charge",
            "target": 60,
            "target_sensor": "sensor.family_car_needed_state_of_charge",
            "charger": "switch.wallbox",
        },
    )
    fresh = payload()
    del fresh["vehicles"][0]["status"]["advice"]
    fresh["vehicles"][0]["status"]["soc"] = 61
    mock_api.vehicles.return_value = fresh
    await setup.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert len(calls) == 1
