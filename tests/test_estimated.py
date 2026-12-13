"""Estimated state of charge with a wallbox meter."""

from __future__ import annotations

from custom_components.kwhere.const import OPT_METERS

from .conftest import VEHICLE_ID, payload

METER = "sensor.wallbox_energy"
ENTITY = "sensor.family_car_state_of_charge_estimated"


async def test_counts_with_meter(hass, entry, mock_api) -> None:
    hass.states.async_set(METER, "100", {"unit_of_measurement": "kWh"})
    entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(entry, options={OPT_METERS: {VEHICLE_ID: METER}})
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(ENTITY).state == "54.3"

    # 6 kWh from the wallbox, 90 % into a 60 kWh battery: +9 %.
    hass.states.async_set(METER, "106", {"unit_of_measurement": "kWh"})
    await hass.async_block_till_done()
    assert hass.states.get(ENTITY).state == "63.3"

    # Meter in Wh, never above 100 %.
    hass.states.async_set(METER, "200000", {"unit_of_measurement": "Wh"})
    await hass.async_block_till_done()
    assert hass.states.get(ENTITY).state == "100"

    # A new state of charge from the app takes over and resets the baseline.
    hass.states.async_set(METER, "130", {"unit_of_measurement": "kWh"})
    fresh = payload()
    fresh["vehicles"][0]["status"].update({"soc": 70, "soc_at": "2026-12-13T12:00:00Z"})
    mock_api.vehicles.return_value = fresh
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get(ENTITY).state == "70.0"
    hass.states.async_set(METER, "133", {"unit_of_measurement": "kWh"})
    await hass.async_block_till_done()
    assert hass.states.get(ENTITY).state == "74.5"


async def test_meter_unavailable(hass, entry, mock_api) -> None:
    entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(entry, options={OPT_METERS: {VEHICLE_ID: METER}})
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(ENTITY).state == "54.3"
    # Meter appears later: counting starts from there.
    hass.states.async_set(METER, "50", {"unit_of_measurement": "kWh"})
    await hass.async_block_till_done()
    hass.states.async_set(METER, "56", {"unit_of_measurement": "kWh"})
    await hass.async_block_till_done()
    assert hass.states.get(ENTITY).state == "63.3"
