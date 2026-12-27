"""Diagnostics: the key, account, place names and which stations are shared are removed."""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.core import HomeAssistant

from .const import CONF_API_KEY
from .coordinator import KWhereConfigEntry

TO_REDACT = {CONF_API_KEY, "account_id", "end_location", "location", "unique_id"}
# A station id or name tells where someone charges.
STATION_REDACT = {"id", "name", "operator"}


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: KWhereConfigEntry) -> dict[str, Any]:
    coordinator = entry.runtime_data
    return {
        "entry": async_redact_data(entry.as_dict(), TO_REDACT),
        "last_update_success": coordinator.last_update_success,
        "data": async_redact_data(coordinator.data or {}, TO_REDACT),
        "stations": async_redact_data(list((coordinator.stations.data or {}).values()), STATION_REDACT),
    }
