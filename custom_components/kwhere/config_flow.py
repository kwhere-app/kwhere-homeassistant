"""Set up kWhere with the key from the app (Profile → Home Assistant)."""

from __future__ import annotations

from collections.abc import Mapping
import logging
from typing import Any

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult, OptionsFlowWithReload
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    EntitySelector,
    EntitySelectorConfig,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)
import voluptuous as vol

from .api import KWhereAuthError, KWhereClient, KWhereError, KWherePremiumError, KWhereScopeError
from .const import CONF_API_KEY, CONF_URL, DEFAULT_URL, DOMAIN, HELP_URL, OPT_HIDDEN, OPT_METERS
from .coordinator import KWhereConfigEntry

_LOGGER = logging.getLogger(__name__)

KEY_SCHEMA = vol.Schema({vol.Required(CONF_API_KEY): TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))})


class KWhereConfigFlow(ConfigFlow, domain=DOMAIN):
    """Asks for the key and checks it against the server."""

    VERSION = 1

    async def _check(self, key: str, url: str) -> tuple[str | None, dict[str, str]]:
        client = KWhereClient(async_get_clientsession(self.hass), key, url)
        try:
            payload = await client.vehicles()
        except KWhereAuthError:
            return None, {"base": "invalid_auth"}
        except KWhereScopeError:
            return None, {"base": "missing_scope"}
        except KWherePremiumError:
            return None, {"base": "premium_required"}
        except KWhereError:
            return None, {"base": "cannot_connect"}
        except Exception:
            _LOGGER.exception("Unexpected error while checking the kWhere key")
            return None, {"base": "unknown"}
        account = payload.get("account_id")
        if not isinstance(account, str) or not account:
            return None, {"base": "unknown"}
        return account, {}

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            key = user_input[CONF_API_KEY].strip()
            account, errors = await self._check(key, DEFAULT_URL)
            if account:
                await self.async_set_unique_id(account)
                self._abort_if_unique_id_configured()
                return self.async_create_entry(title="kWhere", data={CONF_API_KEY: key})
        return self.async_show_form(
            step_id="user",
            data_schema=KEY_SCHEMA,
            errors=errors,
            description_placeholders={"help_url": HELP_URL},
        )

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self._replace_key("reauth_confirm", self._get_reauth_entry(), user_input)

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self._replace_key("reconfigure", self._get_reconfigure_entry(), user_input)

    async def _replace_key(
        self, step_id: str, entry: KWhereConfigEntry, user_input: dict[str, Any] | None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            key = user_input[CONF_API_KEY].strip()
            account, errors = await self._check(key, entry.data.get(CONF_URL, DEFAULT_URL))
            if account:
                await self.async_set_unique_id(account)
                self._abort_if_unique_id_mismatch(reason="wrong_account")
                return self.async_update_reload_and_abort(entry, data_updates={CONF_API_KEY: key})
        return self.async_show_form(
            step_id=step_id,
            data_schema=KEY_SCHEMA,
            errors=errors,
            description_placeholders={"help_url": HELP_URL},
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: KWhereConfigEntry) -> KWhereOptionsFlow:
        return KWhereOptionsFlow()


class KWhereOptionsFlow(OptionsFlowWithReload):
    """Which vehicles to show, then an optional wallbox meter per vehicle."""

    def __init__(self) -> None:
        self._shown: list[str] = []
        self._pending: list[str] = []
        self._current: str | None = None
        self._meters: dict[str, str] = {}

    def _vehicles(self) -> dict[str, dict[str, Any]]:
        return (self.config_entry.runtime_data.data or {}).get("vehicles", {})

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        vehicles = self._vehicles()
        hidden = set(self.config_entry.options.get(OPT_HIDDEN, []))
        if user_input is not None:
            self._shown = [vid for vid in user_input.get("vehicles", []) if vid in vehicles]
            self._pending = list(self._shown)
            return await self.async_step_meter()
        options = [
            SelectOptionDict(value=vid, label=str(vehicle.get("name") or vid)) for vid, vehicle in vehicles.items()
        ]
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Optional("vehicles", default=[vid for vid in vehicles if vid not in hidden]): SelectSelector(
                        SelectSelectorConfig(options=options, multiple=True)
                    )
                }
            ),
        )

    async def async_step_meter(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None and self._current and user_input.get("meter"):
            self._meters[self._current] = user_input["meter"]
        if not self._pending:
            vehicles = self._vehicles()
            hidden = sorted(set(self.config_entry.options.get(OPT_HIDDEN, [])) - set(vehicles))
            hidden += [vid for vid in vehicles if vid not in self._shown]
            return self.async_create_entry(data={OPT_HIDDEN: hidden, OPT_METERS: self._meters})
        self._current = self._pending.pop(0)
        current = self.config_entry.options.get(OPT_METERS, {}).get(self._current)
        name = str((self._vehicles().get(self._current) or {}).get("name") or self._current)
        return self.async_show_form(
            step_id="meter",
            data_schema=self.add_suggested_values_to_schema(
                vol.Schema(
                    {
                        vol.Optional("meter"): EntitySelector(
                            EntitySelectorConfig(domain="sensor", device_class="energy")
                        )
                    }
                ),
                {"meter": current} if current else {},
            ),
            description_placeholders={"vehicle": name},
        )
