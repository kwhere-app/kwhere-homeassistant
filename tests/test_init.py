"""Setup, entities, event stream, events, repairs."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_OFF, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.helpers import device_registry as dr, entity_registry as er, issue_registry as ir

from custom_components.kwhere import async_remove_config_entry_device
from custom_components.kwhere.api import KWhereAuthError, KWhereError, KWherePremiumError
from custom_components.kwhere.const import DOMAIN

from .conftest import SECOND_ID, VEHICLE_ID, flush, payload


async def test_entities(hass, setup) -> None:
    assert setup.state is ConfigEntryState.LOADED
    soc = hass.states.get("sensor.family_car_state_of_charge")
    assert soc.state == "54.3"
    assert soc.attributes["unit_of_measurement"] == "%"
    assert soc.attributes["device_class"] == "battery"
    assert hass.states.get("sensor.family_car_range").state == "231"
    assert hass.states.get("sensor.family_car_state_of_charge_source").state == "obd"
    assert hass.states.get("sensor.family_car_state_of_charge_time").state == "2026-12-13T08:15:00+00:00"
    assert hass.states.get("sensor.family_car_outside_temperature").state == "4"
    assert hass.states.get("sensor.family_car_distance_this_week").state == "182.4"
    assert hass.states.get("sensor.family_car_consumption_this_week").state == "17.8"
    assert hass.states.get("sensor.family_car_last_trip_distance").state == "24.6"
    assert hass.states.get("sensor.family_car_last_trip_end").state == "2026-12-13T08:15:00+00:00"
    cost = hass.states.get("sensor.family_car_last_charging_cost")
    assert cost.state == "6.55"
    assert cost.attributes["unit_of_measurement"] == "EUR"
    assert hass.states.get("sensor.family_car_ac_charging_efficiency").state == "90.0"
    assert hass.states.get("binary_sensor.family_car_recording_trip").state == STATE_OFF
    assert hass.states.get("event.family_car_trip").state == STATE_UNKNOWN
    # Without trips the second car's trip sensors are unknown, not errors.
    assert hass.states.get("sensor.second_car_state_of_charge").state == "80"
    assert hass.states.get("sensor.second_car_last_trip_distance").state == STATE_UNKNOWN

    registry = er.async_get(hass)
    assert registry.async_get("sensor.family_car_range_urban").disabled_by is er.RegistryEntryDisabler.INTEGRATION
    device = dr.async_get(hass).async_get_device(identifiers={(DOMAIN, VEHICLE_ID)})
    assert device.name == "Family car"
    assert device.manufacturer == "kWhere"


async def test_stream_refreshes(hass, setup, mock_api) -> None:
    calls = mock_api.vehicles.call_count
    await mock_api.events.put(("ready", {}))
    await flush(hass)
    assert mock_api.vehicles.call_count == calls  # first ready: data is fresh

    fresh = payload()
    fresh["vehicles"][0]["status"]["soc"] = 61
    fresh["vehicles"][0]["status"]["recording"] = True
    mock_api.vehicles.return_value = fresh
    await mock_api.events.put(("live", {"vehicle_id": VEHICLE_ID}))
    await flush(hass)
    assert mock_api.vehicles.call_count == calls + 1
    assert hass.states.get("sensor.family_car_state_of_charge").state == "61"
    assert hass.states.get("binary_sensor.family_car_recording_trip").state == "on"


async def test_trip_event(hass, setup, mock_api) -> None:
    fresh = payload()
    fresh["vehicles"][0]["last_trip"] = {
        "id": "A1000000-0000-4000-8000-000000000002",
        "end": "2026-12-13T09:00:00Z",
        "distance_km": 12.0,
        "end_location": "Work",
    }
    mock_api.vehicles.return_value = fresh
    await setup.runtime_data.async_refresh()
    await hass.async_block_till_done()
    state = hass.states.get("event.family_car_trip")
    assert state.state not in (STATE_UNKNOWN, STATE_UNAVAILABLE)
    assert state.attributes["event_type"] == "trip_ended"
    assert state.attributes["distance_km"] == 12.0
    assert state.attributes["end_location"] == "Work"
    # Same trip again: no second event.
    first = state.state
    await setup.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get("event.family_car_trip").state == first
    # The charging session did not change.
    assert hass.states.get("event.family_car_charging_session").state == STATE_UNKNOWN


async def test_new_vehicle_appears(hass, setup, mock_api) -> None:
    fresh = payload()
    fresh["vehicles"].append({"id": "11111111-2222-4333-8444-555555555555", "name": "Third car", "status": {"soc": 12}})
    mock_api.vehicles.return_value = fresh
    await setup.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get("sensor.third_car_state_of_charge").state == "12"


async def test_vehicle_gone_unavailable_and_removable(hass, setup, mock_api) -> None:
    fresh = payload()
    fresh["vehicles"] = fresh["vehicles"][:1]
    mock_api.vehicles.return_value = fresh
    await setup.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get("sensor.second_car_state_of_charge").state == STATE_UNAVAILABLE
    devices = dr.async_get(hass)
    gone = devices.async_get_device(identifiers={(DOMAIN, SECOND_ID)})
    still = devices.async_get_device(identifiers={(DOMAIN, VEHICLE_ID)})
    assert await async_remove_config_entry_device(hass, setup, gone) is True
    assert await async_remove_config_entry_device(hass, setup, still) is False


async def test_server_down(hass, setup, mock_api) -> None:
    mock_api.vehicles.side_effect = KWhereError("down")
    await setup.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get("sensor.family_car_state_of_charge").state == STATE_UNAVAILABLE


async def test_premium_issue(hass, setup, mock_api) -> None:
    issues = ir.async_get(hass)
    mock_api.vehicles.side_effect = KWherePremiumError("x", 403)
    await setup.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert issues.async_get_issue(DOMAIN, f"premium_required_{setup.entry_id}") is not None

    mock_api.vehicles.side_effect = None
    await setup.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert issues.async_get_issue(DOMAIN, f"premium_required_{setup.entry_id}") is None


async def test_setup_auth_failed_starts_reauth(hass, entry, mock_api) -> None:
    mock_api.vehicles.side_effect = KWhereAuthError("x", 401)
    entry.add_to_hass(hass)
    assert not await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_ERROR
    flows = hass.config_entries.flow.async_progress()
    assert [flow["context"]["source"] for flow in flows] == ["reauth"]


async def test_setup_retry_when_offline(hass, entry, mock_api) -> None:
    mock_api.vehicles.side_effect = KWhereError("down")
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.SETUP_RETRY


async def test_stream_revoked_starts_reauth(hass, setup, mock_api) -> None:
    await mock_api.events.put(KWhereAuthError("revoked", 401))
    await flush(hass)
    flows = hass.config_entries.flow.async_progress()
    assert [flow["context"]["source"] for flow in flows] == ["reauth"]


async def test_unload(hass, setup) -> None:
    assert await hass.config_entries.async_unload(setup.entry_id)
    await hass.async_block_till_done()
    assert setup.state is ConfigEntryState.NOT_LOADED
