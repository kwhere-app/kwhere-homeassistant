"""One device per vehicle and one per shared charging station."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any

from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import APP_URL, DOMAIN, OPT_HIDDEN, STATION_PREFIX
from .coordinator import KWhereConfigEntry, KWhereCoordinator, KWhereStationCoordinator


class KWhereEntity(CoordinatorEntity[KWhereCoordinator]):
    """A value of one vehicle, as the kWhere app last shared it."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: KWhereCoordinator, vehicle_id: str, key: str) -> None:
        super().__init__(coordinator)
        self.vehicle_id = vehicle_id
        self._attr_unique_id = f"{vehicle_id}_{key}"
        self._attr_translation_key = key
        name = (coordinator.vehicle(vehicle_id) or {}).get("name") or "kWhere"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, vehicle_id)},
            name=name,
            manufacturer="kWhere",
            configuration_url=APP_URL,
        )

    @property
    def vehicle(self) -> dict[str, Any]:
        return self.coordinator.vehicle(self.vehicle_id) or {}

    @property
    def status(self) -> dict[str, Any]:
        status = self.vehicle.get("status")
        return status if isinstance(status, dict) else {}

    @property
    def available(self) -> bool:
        return super().available and self.coordinator.vehicle(self.vehicle_id) is not None


def add_vehicle_entities(
    entry: KWhereConfigEntry,
    async_add_entities: Callable[[Iterable[Entity]], None],
    build: Callable[[str], list[Entity]],
) -> None:
    """Adds entities for the vehicles there are now and for the ones that appear later."""
    coordinator = entry.runtime_data
    hidden = set(entry.options.get(OPT_HIDDEN, []))
    known: set[str] = set()

    @callback
    def _sync() -> None:
        fresh: list[Entity] = []
        for vehicle_id in (coordinator.data or {}).get("vehicles", {}):
            if vehicle_id in known or vehicle_id in hidden:
                continue
            known.add(vehicle_id)
            fresh.extend(build(vehicle_id))
        if fresh:
            async_add_entities(fresh)

    _sync()
    entry.async_on_unload(coordinator.async_add_listener(_sync))


class KWhereStationEntity(CoordinatorEntity[KWhereStationCoordinator]):
    """A value of one charging station the kWhere app shares (live occupancy, expected load, price)."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: KWhereStationCoordinator, station_id: str, key: str) -> None:
        super().__init__(coordinator)
        self.station_id = station_id
        self._attr_unique_id = f"{STATION_PREFIX}{station_id}_{key}"
        self._attr_translation_key = key
        station = coordinator.station(station_id) or {}
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"{STATION_PREFIX}{station_id}")},
            name=station.get("name") or station_id,
            manufacturer=station.get("operator") or "kWhere",
            configuration_url=APP_URL,
        )

    @property
    def station(self) -> dict[str, Any]:
        return self.coordinator.station(self.station_id) or {}

    @property
    def available(self) -> bool:
        return super().available and bool(self.station.get("found"))


def add_station_entities(
    entry: KWhereConfigEntry,
    async_add_entities: Callable[[Iterable[Entity]], None],
    build: Callable[[str, dict[str, Any]], list[Entity]],
) -> None:
    """Adds entities for the shared stations there are now and for the ones the app shares later."""
    coordinator = entry.runtime_data.stations
    known: set[str] = set()

    @callback
    def _sync() -> None:
        fresh: list[Entity] = []
        for station_id, station in (coordinator.data or {}).items():
            if station_id in known or not station.get("found"):
                continue
            known.add(station_id)
            fresh.extend(build(station_id, station))
        if fresh:
            async_add_entities(fresh)

    _sync()
    entry.async_on_unload(coordinator.async_add_listener(_sync))


def dig(data: Any, *path: str) -> Any:
    """`dig(vehicle, "status", "week", "distance_km")` without KeyErrors."""
    for key in path:
        if not isinstance(data, dict):
            return None
        data = data.get(key)
    return data


def number(value: Any) -> int | float | None:
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None
