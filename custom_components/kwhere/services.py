"""Action kwhere.report_charging: stores a wallbox charging session in kWhere."""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv, device_registry as dr
from homeassistant.util import dt as dt_util
import voluptuous as vol

from .api import KWhereError, KWherePremiumError, KWhereScopeError
from .const import DOMAIN
from .coordinator import KWhereConfigEntry

SERVICE_REPORT_CHARGING = "report_charging"
ATTR_CONFIG_ENTRY_ID = "config_entry_id"
ATTR_VEHICLE = "vehicle"

REPORT_CHARGING_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_CONFIG_ENTRY_ID): cv.string,
        vol.Optional(ATTR_VEHICLE): cv.string,
        vol.Required("start"): cv.datetime,
        vol.Required("end"): cv.datetime,
        vol.Required("energy_kwh"): vol.All(vol.Coerce(float), vol.Range(min=0.01, max=300)),
        vol.Optional("cost"): vol.All(vol.Coerce(float), vol.Range(min=0, max=10000)),
        vol.Optional("currency"): vol.All(cv.string, vol.Match(r"^[A-Za-z]{3}$"), vol.Upper),
        vol.Optional("pv_kwh"): vol.All(vol.Coerce(float), vol.Range(min=0, max=300)),
        vol.Optional("start_soc"): vol.All(vol.Coerce(float), vol.Range(min=0, max=100)),
        vol.Optional("end_soc"): vol.All(vol.Coerce(float), vol.Range(min=0, max=100)),
    }
)


def _entry(hass: HomeAssistant, entry_id: str) -> KWhereConfigEntry:
    entry = hass.config_entries.async_get_entry(entry_id)
    if entry is None or entry.domain != DOMAIN:
        raise ServiceValidationError(translation_domain=DOMAIN, translation_key="entry_not_found")
    if entry.state is not ConfigEntryState.LOADED:
        raise ServiceValidationError(translation_domain=DOMAIN, translation_key="entry_not_loaded")
    return entry


def _vehicle_id(hass: HomeAssistant, entry: KWhereConfigEntry, device_id: str) -> str:
    device = dr.async_get(hass).async_get(device_id)
    if device is not None and entry.entry_id in device.config_entries:
        for domain, identifier in device.identifiers:
            if domain == DOMAIN:
                return identifier
    raise ServiceValidationError(translation_domain=DOMAIN, translation_key="vehicle_not_found")


async def _report_charging(call: ServiceCall) -> ServiceResponse:
    hass = call.hass
    entry = _entry(hass, call.data[ATTR_CONFIG_ENTRY_ID])
    vehicle_id = _vehicle_id(hass, entry, call.data[ATTR_VEHICLE]) if call.data.get(ATTR_VEHICLE) else None
    start = dt_util.as_utc(call.data["start"])
    end = dt_util.as_utc(call.data["end"])
    if end <= start:
        raise ServiceValidationError(translation_domain=DOMAIN, translation_key="end_before_start")
    try:
        result: dict[str, Any] = await entry.runtime_data.client.report_charging(
            start=start,
            end=end,
            energy_kwh=call.data["energy_kwh"],
            vehicle_id=vehicle_id,
            cost=call.data.get("cost"),
            currency=call.data.get("currency"),
            pv_kwh=call.data.get("pv_kwh"),
            start_soc=call.data.get("start_soc"),
            end_soc=call.data.get("end_soc"),
        )
    except KWhereScopeError as err:
        raise HomeAssistantError(translation_domain=DOMAIN, translation_key="missing_scope") from err
    except KWherePremiumError as err:
        raise HomeAssistantError(translation_domain=DOMAIN, translation_key="premium_required") from err
    except KWhereError as err:
        if err.status == 400 or err.status == 404:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="rejected",
                translation_placeholders={
                    "field": str(err.details.get("field") or "-"),
                    "reason": err.reason or err.code or str(err),
                },
            ) from err
        raise HomeAssistantError(
            translation_domain=DOMAIN, translation_key="cannot_connect", translation_placeholders={"error": str(err)}
        ) from err
    return {
        "id": result.get("id"),
        "vehicle_id": result.get("vehicle_id"),
        "created": bool(result.get("created")),
        "merged": bool(result.get("merged")),
    }


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    hass.services.async_register(
        DOMAIN,
        SERVICE_REPORT_CHARGING,
        _report_charging,
        schema=REPORT_CHARGING_SCHEMA,
        supports_response=SupportsResponse.OPTIONAL,
    )
