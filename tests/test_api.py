"""The client without Home Assistant entities."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone

from homeassistant.helpers.aiohttp_client import async_get_clientsession
import pytest

from custom_components.kwhere.api import (
    KWhereAuthError,
    KWhereClient,
    KWhereError,
    KWherePremiumError,
    KWhereScopeError,
    parse_sse,
)

URL = "https://api.kwhere.app"


async def _lines(*lines: str):
    for line in lines:
        yield line.encode()


async def test_parse_sse_skips_pings_and_bad_json() -> None:
    stream = _lines(
        "retry: 5000\n",
        "event: ready\n",
        "data: {}\n",
        "\n",
        ": ping\n",
        "\n",
        "event: live\n",
        'data: {"vehicle_id": "X"}\n',
        "\n",
        "event: broken\n",
        "data: {nope\n",
        "\n",
    )
    events = [item async for item in parse_sse(stream)]
    assert events == [("ready", {}), ("live", {"vehicle_id": "X"}), ("broken", {})]


@pytest.mark.parametrize(
    ("status", "body", "error"),
    [
        (401, {"error": "unauthorized", "message": "nope"}, KWhereAuthError),
        (403, {"error": "forbidden", "details": {"reason": "premium_required"}}, KWherePremiumError),
        (
            403,
            {"error": "forbidden", "details": {"reason": "missing_scope", "scope": "vehicles:read"}},
            KWhereScopeError,
        ),
        (500, None, KWhereError),
    ],
)
async def test_errors(hass, aioclient_mock, status, body, error) -> None:
    aioclient_mock.get(f"{URL}/v1/integration/vehicles", status=status, json=body)
    client = KWhereClient(async_get_clientsession(hass), "kwha_x")
    with pytest.raises(error) as caught:
        await client.vehicles()
    assert caught.value.status == status


async def test_key_header(hass, aioclient_mock) -> None:
    aioclient_mock.get(f"{URL}/v1/integration/vehicles", json={"account_id": "a", "vehicles": []})
    client = KWhereClient(async_get_clientsession(hass), "kwha_x")
    assert await client.vehicles() == {"account_id": "a", "vehicles": []}
    assert aioclient_mock.mock_calls[0][3]["X-kWhere-Key"] == "kwha_x"


async def test_report_charging_body(hass, aioclient_mock) -> None:
    aioclient_mock.post(f"{URL}/v1/integrations/charging", json={"id": "C", "vehicle_id": "V", "created": True})
    client = KWhereClient(async_get_clientsession(hass), "kwha_x")
    vienna = timezone(timedelta(hours=1))
    result = await client.report_charging(
        start=datetime(2026, 12, 12, 19, 0, 0, 123456, tzinfo=vienna),
        end=datetime(2026, 12, 12, 21, 30, tzinfo=UTC),
        energy_kwh=23.4,
        currency="EUR",
    )
    assert result["created"] is True
    body = aioclient_mock.mock_calls[0][2]
    assert body == {
        "start": "2026-12-12T18:00:00Z",
        "end": "2026-12-12T21:30:00Z",
        "energy_kwh": 23.4,
        "currency": "EUR",
    }


async def test_report_charging_needs_timezone(hass) -> None:
    client = KWhereClient(async_get_clientsession(hass), "kwha_x")
    with pytest.raises(ValueError):
        await client.report_charging(start=datetime(2026, 1, 1), end=datetime(2026, 1, 1, 1), energy_kwh=1)
