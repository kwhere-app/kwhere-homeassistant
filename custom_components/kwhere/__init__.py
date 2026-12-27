"""kWhere: state of charge, range, trips and charging sessions of the cars in the kWhere app."""

from __future__ import annotations

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv, device_registry as dr
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.device_registry import DeviceEntry
from homeassistant.helpers.typing import ConfigType

from .api import KWhereClient
from .const import CONF_API_KEY, CONF_URL, DEFAULT_URL, DOMAIN, OPT_HIDDEN, STATION_PREFIX
from .coordinator import KWhereConfigEntry, KWhereCoordinator
from .services import async_setup_services

PLATFORMS = [Platform.BINARY_SENSOR, Platform.EVENT, Platform.SENSOR]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    async_setup_services(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: KWhereConfigEntry) -> bool:
    client = KWhereClient(
        async_get_clientsession(hass), entry.data[CONF_API_KEY], entry.data.get(CONF_URL, DEFAULT_URL)
    )
    coordinator = KWhereCoordinator(hass, entry, client)
    await coordinator.async_config_entry_first_refresh()
    # Stations must not hold up the setup: without them the vehicles still work.
    await coordinator.stations.async_refresh()
    entry.runtime_data = coordinator
    _remove_hidden_devices(hass, entry)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(coordinator.start_events())
    return True


def _remove_hidden_devices(hass: HomeAssistant, entry: KWhereConfigEntry) -> None:
    """Vehicles switched off in the options leave no unavailable entities behind."""
    hidden = set(entry.options.get(OPT_HIDDEN, []))
    registry = dr.async_get(hass)
    for device in dr.async_entries_for_config_entry(registry, entry.entry_id):
        if any(domain == DOMAIN and vehicle_id in hidden for domain, vehicle_id in device.identifiers):
            registry.async_update_device(device.id, remove_config_entry_id=entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: KWhereConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_config_entry_device(hass: HomeAssistant, entry: KWhereConfigEntry, device: DeviceEntry) -> bool:
    """Lets the user delete a vehicle or charging station that kWhere no longer shares."""
    coordinator = entry.runtime_data
    for domain, ident in device.identifiers:
        if domain != DOMAIN:
            continue
        if ident.startswith(STATION_PREFIX):
            if coordinator.stations.station(ident.removeprefix(STATION_PREFIX)) is not None:
                return False
        elif coordinator.vehicle(ident) is not None:
            return False
    return True
