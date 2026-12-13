"""Sensors for state of charge, range, week and the last trip and charging session."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    PERCENTAGE,
    EntityCategory,
    UnitOfEnergy,
    UnitOfEnergyDistance,
    UnitOfLength,
    UnitOfTemperature,
)
from homeassistant.core import Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.helpers.restore_state import ExtraStoredData, RestoreEntity
from homeassistant.util import dt as dt_util

from .const import OPT_METERS, SOC_SOURCES
from .coordinator import KWhereConfigEntry, KWhereCoordinator
from .entity import KWhereEntity, add_vehicle_entities, dig, number

PARALLEL_UPDATES = 0


def _time(value: Any) -> datetime | None:
    return dt_util.parse_datetime(value) if isinstance(value, str) else None


@dataclass(frozen=True, kw_only=True)
class KWhereSensorDescription(SensorEntityDescription):
    """How to read one value from a vehicle."""

    value_fn: Callable[[dict[str, Any]], Any]
    unit_fn: Callable[[dict[str, Any]], str | None] | None = None


def _num(*path: str, scale: float = 1) -> Callable[[dict[str, Any]], float | None]:
    def read(vehicle: dict[str, Any]) -> float | None:
        value = number(dig(vehicle, *path))
        return value if value is None or scale == 1 else value * scale

    return read


SENSORS: tuple[KWhereSensorDescription, ...] = (
    KWhereSensorDescription(
        key="soc",
        device_class=SensorDeviceClass.BATTERY,
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
        value_fn=_num("status", "soc"),
    ),
    KWhereSensorDescription(
        key="range",
        device_class=SensorDeviceClass.DISTANCE,
        native_unit_of_measurement=UnitOfLength.KILOMETERS,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
        value_fn=_num("status", "range_km"),
    ),
    *(
        KWhereSensorDescription(
            key=f"range_{road}",
            device_class=SensorDeviceClass.DISTANCE,
            native_unit_of_measurement=UnitOfLength.KILOMETERS,
            state_class=SensorStateClass.MEASUREMENT,
            suggested_display_precision=0,
            entity_registry_enabled_default=False,
            value_fn=_num("status", f"range_{road}_km"),
        )
        for road in ("urban", "rural", "motorway")
    ),
    KWhereSensorDescription(
        key="soc_source",
        device_class=SensorDeviceClass.ENUM,
        options=SOC_SOURCES,
        value_fn=lambda v: s if (s := dig(v, "status", "soc_source")) in SOC_SOURCES else None,
    ),
    KWhereSensorDescription(
        key="soc_at",
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=lambda v: _time(dig(v, "status", "soc_at")),
    ),
    KWhereSensorDescription(
        key="temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
        value_fn=_num("status", "temperature_c"),
    ),
    KWhereSensorDescription(
        key="week_distance",
        device_class=SensorDeviceClass.DISTANCE,
        native_unit_of_measurement=UnitOfLength.KILOMETERS,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
        value_fn=_num("status", "week", "distance_km"),
    ),
    KWhereSensorDescription(
        key="week_consumption",
        device_class=SensorDeviceClass.ENERGY_DISTANCE,
        native_unit_of_measurement=UnitOfEnergyDistance.KILO_WATT_HOUR_PER_100_KM,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        value_fn=_num("status", "week", "consumption_kwh_100km"),
    ),
    KWhereSensorDescription(
        key="last_trip_distance",
        device_class=SensorDeviceClass.DISTANCE,
        native_unit_of_measurement=UnitOfLength.KILOMETERS,
        suggested_display_precision=1,
        value_fn=_num("last_trip", "distance_km"),
    ),
    KWhereSensorDescription(
        key="last_trip_energy",
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=1,
        value_fn=_num("last_trip", "energy_kwh"),
    ),
    KWhereSensorDescription(
        key="last_trip_consumption",
        device_class=SensorDeviceClass.ENERGY_DISTANCE,
        native_unit_of_measurement=UnitOfEnergyDistance.KILO_WATT_HOUR_PER_100_KM,
        suggested_display_precision=1,
        value_fn=_num("last_trip", "consumption_kwh_100km"),
    ),
    KWhereSensorDescription(
        key="last_trip_end",
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=lambda v: _time(dig(v, "last_trip", "end")),
    ),
    KWhereSensorDescription(
        key="last_charging_energy",
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=1,
        value_fn=_num("last_charging", "energy_kwh"),
    ),
    KWhereSensorDescription(
        key="last_charging_cost",
        device_class=SensorDeviceClass.MONETARY,
        suggested_display_precision=2,
        value_fn=_num("last_charging", "cost"),
        unit_fn=lambda v: c if isinstance(c := dig(v, "last_charging", "currency"), str) and c else None,
    ),
    KWhereSensorDescription(
        key="last_charging_end",
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=lambda v: _time(dig(v, "last_charging", "end")),
    ),
    KWhereSensorDescription(
        key="charging_efficiency_ac",
        native_unit_of_measurement=PERCENTAGE,
        entity_category=EntityCategory.DIAGNOSTIC,
        suggested_display_precision=0,
        value_fn=_num("status", "charging_efficiency_ac", scale=100),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: KWhereConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    coordinator = entry.runtime_data
    meters: dict[str, str] = entry.options.get(OPT_METERS, {})

    def build(vehicle_id: str) -> list:
        entities: list = [KWhereSensor(coordinator, vehicle_id, description) for description in SENSORS]
        if meter := meters.get(vehicle_id):
            entities.append(KWhereEstimatedSoc(coordinator, vehicle_id, meter))
        return entities

    add_vehicle_entities(entry, async_add_entities, build)


class KWhereSensor(KWhereEntity, SensorEntity):
    """One value from the vehicle list."""

    entity_description: KWhereSensorDescription

    def __init__(self, coordinator: KWhereCoordinator, vehicle_id: str, description: KWhereSensorDescription) -> None:
        super().__init__(coordinator, vehicle_id, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> Any:
        return self.entity_description.value_fn(self.vehicle)

    @property
    def native_unit_of_measurement(self) -> str | None:
        if self.entity_description.unit_fn:
            return self.entity_description.unit_fn(self.vehicle)
        return super().native_unit_of_measurement


@dataclass
class _Baseline(ExtraStoredData):
    """Meter reading at the moment the shown state of charge was measured."""

    soc_at: str | None = None
    meter_kwh: float | None = None

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


_METER_FACTOR = {UnitOfEnergy.WATT_HOUR: 0.001, UnitOfEnergy.KILO_WATT_HOUR: 1.0, UnitOfEnergy.MEGA_WATT_HOUR: 1000.0}


class KWhereEstimatedSoc(KWhereEntity, SensorEntity, RestoreEntity):
    """State of charge that keeps counting with the wallbox meter until the app reports a new one."""

    _attr_device_class = SensorDeviceClass.BATTERY
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 0

    def __init__(self, coordinator: KWhereCoordinator, vehicle_id: str, meter: str) -> None:
        super().__init__(coordinator, vehicle_id, "soc_estimated")
        self._meter = meter
        self._baseline = _Baseline()

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if (last := await self.async_get_last_extra_data()) is not None:
            data = last.as_dict()
            self._baseline = _Baseline(data.get("soc_at"), number(data.get("meter_kwh")))
        self._take_baseline()
        self.async_on_remove(async_track_state_change_event(self.hass, [self._meter], self._meter_changed))

    @property
    def extra_restore_state_data(self) -> _Baseline:
        return self._baseline

    def _meter_kwh(self) -> float | None:
        state = self.hass.states.get(self._meter)
        if state is None:
            return None
        try:
            value = float(state.state)
        except ValueError:
            return None
        factor = _METER_FACTOR.get(state.attributes.get("unit_of_measurement"), 1.0)
        return value * factor

    def _take_baseline(self) -> None:
        soc_at = self.status.get("soc_at")
        if isinstance(soc_at, str) and soc_at != self._baseline.soc_at:
            self._baseline = _Baseline(soc_at, self._meter_kwh())

    @callback
    def _meter_changed(self, _event: Event[EventStateChangedData]) -> None:
        if self._baseline.meter_kwh is None and self._baseline.soc_at is not None:
            # The meter was unavailable when the state of charge came in.
            self._baseline = _Baseline(self._baseline.soc_at, self._meter_kwh())
        self.async_write_ha_state()

    @callback
    def _handle_coordinator_update(self) -> None:
        self._take_baseline()
        super()._handle_coordinator_update()

    @property
    def native_value(self) -> float | None:
        soc = number(self.status.get("soc"))
        if soc is None:
            return None
        capacity = number(self.vehicle.get("battery_net_kwh"))
        meter = self._meter_kwh()
        if not capacity or capacity <= 0 or meter is None or self._baseline.meter_kwh is None:
            return soc
        efficiency = number(self.status.get("charging_efficiency_ac")) or 0.9
        added = max(meter - self._baseline.meter_kwh, 0)
        return round(min(soc + added * efficiency / capacity * 100, 100), 1)
