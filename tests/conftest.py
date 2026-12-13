"""Shared fixtures: a fake kWhere server answer and a controllable event stream."""

from __future__ import annotations

import asyncio
import copy
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.kwhere.api import KWhereClient
from custom_components.kwhere.const import CONF_API_KEY, DOMAIN

pytest_plugins = "pytest_homeassistant_custom_component"

ACCOUNT_ID = "0b6f3c1e-8f53-4d0e-9a51-6f7c2a1d9e01"
VEHICLE_ID = "6F1C2E1A-3B4D-4C5E-8F90-A1B2C3D4E5F6"
SECOND_ID = "0D2E3F40-5A6B-4C7D-8E9F-0A1B2C3D4E5F"
KEY = "kwha_test_key_0123456789abcdef"

PAYLOAD = {
    "account_id": ACCOUNT_ID,
    "vehicles": [
        {
            "id": VEHICLE_ID,
            "name": "Family car",
            "battery_net_kwh": 60,
            "status": {
                "v": 1,
                "event": "status",
                "vehicle": {"id": VEHICLE_ID, "name": "Family car", "battery_net_kwh": 60},
                "soc": 54.3,
                "soc_source": "obd",
                "soc_at": "2026-12-13T08:15:00Z",
                "range_km": 231,
                "range_urban_km": 260,
                "range_rural_km": 240,
                "range_motorway_km": 180,
                "temperature_c": 4,
                "recording": False,
                "charging_efficiency_ac": 0.9,
                "week": {"distance_km": 182.4, "consumption_kwh_100km": 17.8},
            },
            "last_trip": {
                "id": "A1000000-0000-4000-8000-000000000001",
                "start": "2026-12-13T07:40:00Z",
                "end": "2026-12-13T08:15:00Z",
                "distance_km": 24.6,
                "energy_kwh": 4.3,
                "consumption_kwh_100km": 17.5,
                "end_location": "Home",
            },
            "last_charging": {
                "id": "C1000000-0000-4000-8000-000000000001",
                "start": "2026-12-12T18:00:00Z",
                "end": "2026-12-12T21:30:00Z",
                "energy_kwh": 23.4,
                "cost": 6.55,
                "currency": "EUR",
                "location": "Home",
            },
            "updated_at": "2026-12-13T08:15:05Z",
        },
        {
            "id": SECOND_ID,
            "name": "Second car",
            "battery_net_kwh": 40,
            "status": {"v": 1, "event": "status", "soc": 80, "soc_at": "2026-12-12T10:00:00Z"},
            "last_trip": None,
            "last_charging": None,
            "updated_at": "2026-12-12T10:00:00Z",
        },
    ],
}


def payload() -> dict:
    return copy.deepcopy(PAYLOAD)


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    yield


@pytest.fixture
def mock_api():
    """Patches the client: `vehicles` and `report_charging` are mocks, `events` reads from a queue."""
    queue: asyncio.Queue = asyncio.Queue()

    async def events(self):
        while True:
            item = await queue.get()
            if isinstance(item, Exception):
                raise item
            yield item

    with (
        patch.object(KWhereClient, "vehicles", autospec=True) as vehicles,
        patch.object(KWhereClient, "report_charging", autospec=True) as report,
        patch.object(KWhereClient, "events", events),
    ):
        vehicles.return_value = payload()
        report.return_value = {"id": "C2000000-0000-4000-8000-000000000002", "vehicle_id": VEHICLE_ID, "created": True}
        yield SimpleNamespace(vehicles=vehicles, report=report, events=queue)


@pytest.fixture
def entry() -> MockConfigEntry:
    return MockConfigEntry(domain=DOMAIN, title="kWhere", data={CONF_API_KEY: KEY}, unique_id=ACCOUNT_ID)


@pytest.fixture
async def setup(hass, entry, mock_api):
    """A loaded entry."""
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def flush(hass) -> None:
    """Lets the background stream task take the next queue item."""
    for _ in range(5):
        await asyncio.sleep(0)
    await hass.async_block_till_done()
