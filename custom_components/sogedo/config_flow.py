"""Assistant de configuration SOGEDO."""

from __future__ import annotations

from collections.abc import Mapping
import logging
from typing import Any

import aiohttp
import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import SogedoAuthError, SogedoClient, SogedoError
from .const import (
    CONF_ADDRESS,
    CONF_CONTACT_ID,
    CONF_SERIAL,
    CONF_SUBSCRIPTION_ID,
    DOMAIN,
)

_LOGGER = logging.getLogger(__name__)

USER_SCHEMA = vol.Schema(
    {vol.Required(CONF_EMAIL): str, vol.Required(CONF_PASSWORD): str}
)


def _address(sub: dict[str, Any]) -> str:
    if sub.get("address"):
        return " ".join(str(sub["address"]).split())
    parts = [
        sub.get("numVoieConcession"),
        sub.get("typeVoieConcession"),
        sub.get("libelleVoieConcession"),
        sub.get("zipCode"),
        sub.get("city"),
    ]
    return " ".join(str(p) for p in parts if p)


class SogedoConfigFlow(ConfigFlow, domain=DOMAIN):
    """Connexion au compte puis choix du contrat."""

    VERSION = 1

    def __init__(self) -> None:
        self._credentials: dict[str, str] = {}
        self._contact_id: str | None = None
        self._subscriptions: dict[str, dict[str, Any]] = {}

    async def _async_connect(self, email: str, password: str) -> SogedoClient:
        client = SogedoClient(async_get_clientsession(self.hass), email, password)
        await client.async_login()
        return client

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            email = user_input[CONF_EMAIL].strip()
            try:
                client = await self._async_connect(email, user_input[CONF_PASSWORD])
                self._contact_id = await client.async_get_contact_id()
                subs = await client.async_get_subscriptions(self._contact_id)
            except SogedoAuthError as err:
                _LOGGER.debug("Connexion SOGEDO refusée : %s", err)
                errors["base"] = "invalid_auth"
            except (SogedoError, aiohttp.ClientError, TimeoutError):
                _LOGGER.exception("Erreur de connexion à SOGEDO")
                errors["base"] = "cannot_connect"
            else:
                configured = self._async_current_ids()
                self._subscriptions = {
                    s["id"]: s
                    for s in subs
                    if str(s.get("statusCode", "")).lower() != "résilié"
                    and s["id"] not in configured
                }
                self._credentials = {CONF_EMAIL: email, CONF_PASSWORD: user_input[CONF_PASSWORD]}
                if not self._subscriptions:
                    return self.async_abort(reason="no_subscription")
                if len(self._subscriptions) == 1:
                    return await self._async_create(next(iter(self._subscriptions)))
                return await self.async_step_subscription()
        return self.async_show_form(step_id="user", data_schema=USER_SCHEMA, errors=errors)

    async def async_step_subscription(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            return await self._async_create(user_input[CONF_SUBSCRIPTION_ID])
        choices = {
            sub_id: f"{_address(s)} – compteur {s.get('serialNumberCompteur', '?')}"
            for sub_id, s in self._subscriptions.items()
        }
        return self.async_show_form(
            step_id="subscription",
            data_schema=vol.Schema({vol.Required(CONF_SUBSCRIPTION_ID): vol.In(choices)}),
        )

    async def _async_create(self, sub_id: str) -> ConfigFlowResult:
        sub = self._subscriptions[sub_id]
        await self.async_set_unique_id(sub_id)
        self._abort_if_unique_id_configured()
        serial = str(sub.get("serialNumberCompteur") or sub_id[:8])
        return self.async_create_entry(
            title=f"Eau – {_address(sub) or serial}",
            data={
                **self._credentials,
                CONF_CONTACT_ID: self._contact_id,
                CONF_SUBSCRIPTION_ID: sub_id,
                CONF_SERIAL: serial,
                CONF_ADDRESS: _address(sub),
            },
        )

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        entry = self._get_reauth_entry()
        if user_input is not None:
            try:
                await self._async_connect(entry.data[CONF_EMAIL], user_input[CONF_PASSWORD])
            except SogedoAuthError:
                errors["base"] = "invalid_auth"
            except (SogedoError, aiohttp.ClientError, TimeoutError):
                errors["base"] = "cannot_connect"
            else:
                return self.async_update_reload_and_abort(
                    entry, data_updates={CONF_PASSWORD: user_input[CONF_PASSWORD]}
                )
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema({vol.Required(CONF_PASSWORD): str}),
            description_placeholders={"email": entry.data[CONF_EMAIL]},
            errors=errors,
        )
