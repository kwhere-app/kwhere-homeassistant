"""Async client for api.kwhere.app.

Has no Home Assistant imports on purpose: it becomes the PyPI package `kwhere` for the core integration.
"""

from __future__ import annotations

from collections.abc import AsyncIterable, AsyncIterator
from datetime import UTC, datetime
import json
from typing import Any

import aiohttp

DEFAULT_URL = "https://api.kwhere.app"
EVENTS_READ_TIMEOUT = 90  # The server sends a ping every 25 s.


class KWhereError(Exception):
    """The API refused the call or could not be reached."""

    def __init__(
        self,
        message: str,
        status: int | None = None,
        code: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.details = details or {}

    @property
    def reason(self) -> str | None:
        """Machine-readable reason, e.g. premium_required, missing_scope, vehicle_ambiguous."""
        reason = self.details.get("reason")
        return reason if isinstance(reason, str) else None


class KWhereAuthError(KWhereError):
    """The key is unknown or was revoked (401)."""


class KWherePremiumError(KWhereError):
    """The account has no active kWhere Premium (403 premium_required)."""


class KWhereScopeError(KWhereError):
    """The key lacks a right, e.g. a key made only for charging reports (403 missing_scope)."""


def _iso(value: datetime) -> str:
    if value.tzinfo is None:
        raise ValueError("datetime must be timezone-aware")
    return value.astimezone(UTC).replace(microsecond=0).strftime("%Y-%m-%dT%H:%M:%SZ")


def _error(status: int, payload: Any, fallback: str | None) -> KWhereError:
    code = message = None
    details: dict[str, Any] = {}
    if isinstance(payload, dict):
        code = payload.get("error")
        message = payload.get("message")
        if isinstance(payload.get("details"), dict):
            details = payload["details"]
    text = str(message or code or fallback or f"HTTP {status}")
    if status == 401:
        return KWhereAuthError(text, status, code, details)
    if status == 403 and details.get("reason") == "premium_required":
        return KWherePremiumError(text, status, code, details)
    if status == 403 and details.get("reason") == "missing_scope":
        return KWhereScopeError(text, status, code, details)
    return KWhereError(text, status, code, details)


async def parse_sse(lines: AsyncIterable[bytes]) -> AsyncIterator[tuple[str, dict[str, Any]]]:
    """Turns a text/event-stream into (event, data) pairs. Comments (pings) are skipped."""
    event = "message"
    data: list[str] = []
    async for raw in lines:
        line = raw.decode("utf-8", "replace").rstrip("\r\n")
        if line == "":
            if data:
                try:
                    payload = json.loads("\n".join(data))
                except ValueError:
                    payload = {}
                yield event, payload if isinstance(payload, dict) else {}
            event = "message"
            data = []
        elif line.startswith(":"):
            continue
        elif line.startswith("event:"):
            event = line[6:].strip()
        elif line.startswith("data:"):
            data.append(line[5:].strip())


class KWhereClient:
    """Reads the vehicles a kWhere app shares and reports charging sessions."""

    def __init__(self, session: aiohttp.ClientSession, api_key: str, url: str = DEFAULT_URL) -> None:
        self._session = session
        self._url = (url or DEFAULT_URL).rstrip("/")
        self._headers = {"X-kWhere-Key": api_key, "Accept": "application/json"}

    async def vehicles(self) -> dict[str, Any]:
        """`{account_id, vehicles: [{id, name, battery_net_kwh, status, last_trip, last_charging, updated_at}]}`."""
        return await self._request("GET", "/v1/integration/vehicles")

    async def stations(self) -> dict[str, Any]:
        """Charging stations the app shares: `{stations: [{id, name, found, state, live, fast, load, prices, ...}]}`."""
        return await self._request("GET", "/v1/integration/stations")

    async def report_charging(
        self,
        *,
        start: datetime,
        end: datetime,
        energy_kwh: float,
        vehicle_id: str | None = None,
        cost: float | None = None,
        currency: str | None = None,
        pv_kwh: float | None = None,
        start_soc: float | None = None,
        end_soc: float | None = None,
    ) -> dict[str, Any]:
        """Stores a wallbox session in kWhere. Returns `{id, vehicle_id, created, merged?}`."""
        body: dict[str, Any] = {"start": _iso(start), "end": _iso(end), "energy_kwh": energy_kwh}
        optional = {
            "vehicle_id": vehicle_id,
            "cost": cost,
            "currency": currency,
            "pv_kwh": pv_kwh,
            "start_soc": start_soc,
            "end_soc": end_soc,
        }
        body.update({key: value for key, value in optional.items() if value is not None})
        return await self._request("POST", "/v1/integrations/charging", body)

    def events(self) -> AsyncIterator[tuple[str, dict[str, Any]]]:
        """Server-sent events: ready, live, trip_ended, charging_saved, vehicles_changed, stations_changed."""
        return self._events()

    async def _events(self) -> AsyncIterator[tuple[str, dict[str, Any]]]:
        timeout = aiohttp.ClientTimeout(total=None, sock_read=EVENTS_READ_TIMEOUT)
        try:
            async with self._session.get(
                f"{self._url}/v1/integration/events",
                headers={**self._headers, "Accept": "text/event-stream"},
                timeout=timeout,
            ) as response:
                if response.status >= 400:
                    raise _error(response.status, await self._json(response), getattr(response, "reason", None))
                async for item in parse_sse(response.content):
                    yield item
        except (aiohttp.ClientError, TimeoutError) as err:
            raise KWhereError(str(err) or type(err).__name__) from err

    async def _request(self, method: str, path: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
        try:
            async with self._session.request(
                method,
                f"{self._url}{path}",
                headers=self._headers,
                json=body,
                timeout=aiohttp.ClientTimeout(total=30),
            ) as response:
                payload = await self._json(response)
                if response.status >= 400:
                    raise _error(response.status, payload, getattr(response, "reason", None))
        except (aiohttp.ClientError, TimeoutError) as err:
            raise KWhereError(str(err) or type(err).__name__) from err
        if not isinstance(payload, dict):
            raise KWhereError("unexpected response", response.status)
        return payload

    @staticmethod
    async def _json(response: aiohttp.ClientResponse) -> Any:
        try:
            return await response.json(content_type=None)
        except ValueError:
            return None
