"""Diagnostics leave out the key, the account and place names."""

from __future__ import annotations

from custom_components.kwhere.diagnostics import async_get_config_entry_diagnostics

from .conftest import ACCOUNT_ID, KEY, VEHICLE_ID


async def test_redacted(hass, setup) -> None:
    result = await async_get_config_entry_diagnostics(hass, setup)
    text = str(result)
    assert KEY not in text
    assert ACCOUNT_ID not in text
    assert "Home" not in text
    assert result["data"]["vehicles"][VEHICLE_ID]["status"]["soc"] == 54.3
    assert result["entry"]["data"]["api_key"] == "**REDACTED**"
