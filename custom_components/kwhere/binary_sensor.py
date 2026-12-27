"""Binary sensors: trip recording, reminder due, tyre change advised; per shared station: charge point free."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import KWhereConfigEntry
from .entity import KWhereEntity, KWhereStationEntity, add_station_entities, add_vehicle_entities, dig, number

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant, entry: KWhereConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    coordinator = entry.runtime_data
    add_vehicle_entities(
        entry,
        async_add_entities,
        lambda vehicle_id: [
            KWhereRecording(coordinator, vehicle_id, "recording"),
            KWhereReminderDue(coordinator, vehicle_id, "reminder_due"),
            KWhereTireChange(coordinator, vehicle_id, "tire_change"),
        ],
    )
    add_station_entities(
        entry,
        async_add_entities,
        lambda station_id, _station: [KWhereStationFree(coordinator.stations, station_id, "station_free")],
    )


class KWhereRecording(KWhereEntity, BinarySensorEntity):
    """On while the app records a trip."""

    @property
    def is_on(self) -> bool | None:
        value = self.status.get("recording")
        return value if isinstance(value, bool) else None


class KWhereReminderDue(KWhereEntity, BinarySensorEntity):
    """On while a reminder of the car (service, inspection, insurance …) is overdue."""

    @property
    def is_on(self) -> bool | None:
        reminders = self.status.get("reminders")
        if not isinstance(reminders, dict):
            return False
        return (number(reminders.get("due")) or 0) > 0

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        reminders = self.status.get("reminders")
        if not isinstance(reminders, dict):
            return None
        return {"due": number(reminders.get("due")) or 0, "soon": number(reminders.get("soon")) or 0}


class KWhereTireChange(KWhereEntity, BinarySensorEntity):
    """On when the app advises changing tyres (season or frost), with the target as attribute."""

    @property
    def is_on(self) -> bool | None:
        return self.status.get("tire_change") in ("summer", "winter")

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        target = self.status.get("tire_change")
        return {"target": target} if target in ("summer", "winter") else None


class KWhereStationFree(KWhereStationEntity, BinarySensorEntity):
    """On while at least one charge point of the station is free (unknown without live status)."""

    @property
    def is_on(self) -> bool | None:
        if not isinstance(self.station.get("live"), dict):
            return None
        return (number(dig(self.station, "live", "available")) or 0) > 0
