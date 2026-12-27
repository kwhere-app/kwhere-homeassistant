"""Polls the vehicle list and listens to the server's event stream."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from datetime import timedelta
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import KWhereAuthError, KWhereClient, KWhereError, KWherePremiumError, KWhereScopeError
from .const import DOMAIN, HELP_URL

_LOGGER = logging.getLogger(__name__)

POLL = timedelta(minutes=10)
# Occupancy changes by the minute; with no shared stations there is nothing to fetch but the list itself.
POLL_STATIONS = timedelta(minutes=5)
POLL_STATIONS_IDLE = timedelta(minutes=30)
BACKOFF_MAX = 60
BACKOFF_REFUSED = 300  # Premium ended or too many streams: no need to knock every minute.

type KWhereConfigEntry = ConfigEntry[KWhereCoordinator]


class KWhereCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Keeps `{account_id, vehicles: {id: vehicle}}` as the server last returned it."""

    config_entry: KWhereConfigEntry

    def __init__(self, hass: HomeAssistant, entry: KWhereConfigEntry, client: KWhereClient) -> None:
        super().__init__(hass, _LOGGER, config_entry=entry, name=DOMAIN, update_interval=POLL)
        self.client = client
        self.stations = KWhereStationCoordinator(hass, entry, client)
        self._stream: asyncio.Task | None = None

    @property
    def issue_id(self) -> str:
        return f"premium_required_{self.config_entry.entry_id}"

    async def _async_update_data(self) -> dict[str, Any]:
        try:
            payload = await self.client.vehicles()
        except KWhereAuthError as err:
            raise ConfigEntryAuthFailed(translation_domain=DOMAIN, translation_key="auth_failed") from err
        except KWhereScopeError as err:
            raise ConfigEntryAuthFailed(translation_domain=DOMAIN, translation_key="missing_scope") from err
        except KWherePremiumError as err:
            ir.async_create_issue(
                self.hass,
                DOMAIN,
                self.issue_id,
                is_fixable=False,
                severity=ir.IssueSeverity.WARNING,
                translation_key="premium_required",
                learn_more_url=HELP_URL,
            )
            raise UpdateFailed(translation_domain=DOMAIN, translation_key="premium_required") from err
        except KWhereError as err:
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="cannot_connect",
                translation_placeholders={"error": str(err)},
            ) from err
        ir.async_delete_issue(self.hass, DOMAIN, self.issue_id)
        vehicles = payload.get("vehicles") or []
        return {
            "account_id": payload.get("account_id"),
            "vehicles": {item["id"]: item for item in vehicles if isinstance(item, dict) and item.get("id")},
        }

    def vehicle(self, vehicle_id: str) -> dict[str, Any] | None:
        return (self.data or {}).get("vehicles", {}).get(vehicle_id)

    def start_events(self) -> Callable[[], None]:
        """Opens the event stream in the background; the returned callback closes it."""
        self._stream = self.config_entry.async_create_background_task(self.hass, self._listen(), "kwhere-events")

        def _stop() -> None:
            if self._stream:
                self._stream.cancel()
                self._stream = None

        return _stop

    async def _listen(self) -> None:
        backoff = 1
        connected_before = False
        while True:
            try:
                async for event, _payload in self.client.events():
                    backoff = 1
                    if event == "ready":
                        # Right after setup the data is fresh; after a reconnect something may have changed.
                        if connected_before:
                            await self.async_request_refresh()
                        connected_before = True
                        continue
                    if event == "stations_changed":
                        await self.stations.async_request_refresh()
                        continue
                    await self.async_request_refresh()
            except asyncio.CancelledError:
                raise
            except (KWhereAuthError, KWhereScopeError):
                # New or revoked key: the stream ends, the reconnect is refused.
                self.config_entry.async_start_reauth(self.hass)
                return
            except KWhereError as err:
                if err.status in (403, 429):
                    backoff = BACKOFF_REFUSED
                _LOGGER.debug("kWhere event stream: %s", err)
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, BACKOFF_MAX) if backoff < BACKOFF_MAX else backoff


class KWhereStationCoordinator(DataUpdateCoordinator[dict[str, dict[str, Any]]]):
    """Keeps the shared charging stations `{id: station}` with live occupancy, expected load and price.

    Errors only mark the stations unavailable; reauth and the Premium repair come from the vehicle coordinator.
    """

    config_entry: KWhereConfigEntry

    def __init__(self, hass: HomeAssistant, entry: KWhereConfigEntry, client: KWhereClient) -> None:
        super().__init__(hass, _LOGGER, config_entry=entry, name=f"{DOMAIN}_stations", update_interval=POLL_STATIONS)
        self.client = client

    async def _async_update_data(self) -> dict[str, dict[str, Any]]:
        try:
            payload = await self.client.stations()
        except KWhereError as err:
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="cannot_connect",
                translation_placeholders={"error": str(err)},
            ) from err
        stations = {
            str(item["id"]): item
            for item in payload.get("stations") or []
            if isinstance(item, dict) and item.get("id") is not None
        }
        self.update_interval = POLL_STATIONS if stations else POLL_STATIONS_IDLE
        return stations

    def station(self, station_id: str) -> dict[str, Any] | None:
        return (self.data or {}).get(station_id)
