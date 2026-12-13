"""Events when the app saves a trip or a charging session."""

from __future__ import annotations

from typing import Any

from homeassistant.components.event import EventEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import KWhereConfigEntry, KWhereCoordinator
from .entity import KWhereEntity, add_vehicle_entities

PARALLEL_UPDATES = 0

# Fields passed on with the event. No coordinates exist; locations are names of saved places.
TRIP_FIELDS = (
    "id",
    "start",
    "end",
    "distance_km",
    "energy_kwh",
    "recuperated_kwh",
    "consumption_kwh_100km",
    "start_soc",
    "end_soc",
    "end_location",
)
CHARGING_FIELDS = (
    "id",
    "start",
    "end",
    "energy_kwh",
    "into_battery_kwh",
    "kind",
    "current",
    "start_soc",
    "end_soc",
    "location",
    "cost",
    "currency",
)


async def async_setup_entry(
    hass: HomeAssistant, entry: KWhereConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    coordinator = entry.runtime_data

    def build(vehicle_id: str) -> list:
        return [
            KWhereEvent(coordinator, vehicle_id, "trip", "last_trip", "trip_ended", TRIP_FIELDS),
            KWhereEvent(coordinator, vehicle_id, "charging", "last_charging", "charging_saved", CHARGING_FIELDS),
        ]

    add_vehicle_entities(entry, async_add_entities, build)


class KWhereEvent(KWhereEntity, EventEntity):
    """Fires once per new trip or charging session (recognised by its ID)."""

    def __init__(
        self,
        coordinator: KWhereCoordinator,
        vehicle_id: str,
        key: str,
        field: str,
        event_type: str,
        fields: tuple[str, ...],
    ) -> None:
        super().__init__(coordinator, vehicle_id, key)
        self._field = field
        self._event_type = event_type
        self._fields = fields
        self._attr_event_types = [event_type]
        self._seen = self._current_id()

    def _item(self) -> dict[str, Any] | None:
        item = self.vehicle.get(self._field)
        return item if isinstance(item, dict) else None

    def _current_id(self) -> str | None:
        item = self._item()
        return item.get("id") if item else None

    @callback
    def _handle_coordinator_update(self) -> None:
        current = self._current_id()
        if current and current != self._seen:
            item = self._item() or {}
            self._trigger_event(self._event_type, {key: item.get(key) for key in self._fields if key in item})
        if current:
            self._seen = current
        super()._handle_coordinator_update()
