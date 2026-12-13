"""Whether the kWhere app is recording a trip."""

from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import KWhereConfigEntry
from .entity import KWhereEntity, add_vehicle_entities

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant, entry: KWhereConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    coordinator = entry.runtime_data
    add_vehicle_entities(
        entry, async_add_entities, lambda vehicle_id: [KWhereRecording(coordinator, vehicle_id, "recording")]
    )


class KWhereRecording(KWhereEntity, BinarySensorEntity):
    """On while the app records a trip."""

    @property
    def is_on(self) -> bool | None:
        value = self.status.get("recording")
        return value if isinstance(value, bool) else None
