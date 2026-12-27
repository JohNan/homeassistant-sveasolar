"""Config flow for Svea Solar integration."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any
from uuid import uuid4

import voluptuous as vol
from aiohttp import ClientError
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_ACCESS_TOKEN, CONF_PASSWORD, CONF_USERNAME
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from pysveasolar import (
    AuthenticationError,
    ClientConfig,
    InMemoryTokenManager,
    SveaSolarAPI,
    SveaSolarError,
)

from .const import (
    CONF_DEVICE_ID,
    CONF_ID_TOKEN,
    CONF_REFRESH_TOKEN,
    DOMAIN,
)

_LOGGER = logging.getLogger(__name__)


def _client_config_for_hass(
    language: str | None, time_zone: str | None
) -> ClientConfig:
    locale = (language or "en").replace("_", "-")
    if "-" not in locale:
        locale = f"{locale}-SE" if locale.lower() == "sv" else f"{locale}-US"
    return ClientConfig(
        timezone=time_zone or "Europe/Stockholm",
        locale=locale,
    )


class SveaSolarConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Svea Solar."""

    VERSION = 2

    async def _async_validate_credentials(
        self, email: str, password: str, *, device_id: str
    ) -> tuple[str, dict[str, Any]]:
        """Validate credentials and return (user_id, entry_data)."""
        token_manager = InMemoryTokenManager(device_id=device_id)
        api = SveaSolarAPI(
            session=async_get_clientsession(self.hass),
            token_manager=token_manager,
            config=_client_config_for_hass(
                self.hass.config.language, self.hass.config.time_zone
            ),
        )
        tokens = await api.async_login(email, password)
        user_id = token_manager.user_id
        if not user_id:
            user = await api.async_get_user()
            user_id = user.id
        if not user_id:
            user_id = email.lower()

        data: dict[str, Any] = {
            CONF_USERNAME: email,
            CONF_PASSWORD: password,
            CONF_ACCESS_TOKEN: tokens.access_token,
            CONF_REFRESH_TOKEN: tokens.refresh_token,
            CONF_ID_TOKEN: tokens.id_token,
            CONF_DEVICE_ID: device_id,
        }
        return user_id, data

    def _map_exception(self, err: Exception) -> str:
        if isinstance(err, AuthenticationError):
            return "invalid_auth"
        if isinstance(err, (SveaSolarError, ClientError, TimeoutError)):
            return "cannot_connect"
        _LOGGER.exception("Unexpected error during Svea Solar authentication")
        return "unknown"

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle the initial step."""
        errors: dict[str, str] = {}
        if user_input is not None:
            email = user_input[CONF_USERNAME].strip()
            password = user_input[CONF_PASSWORD]
            device_id = str(uuid4())
            try:
                user_id, data = await self._async_validate_credentials(
                    email, password, device_id=device_id
                )
            except Exception as err:  # noqa: BLE001
                errors["base"] = self._map_exception(err)
            else:
                await self.async_set_unique_id(user_id)
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title=f"Svea Solar ({email})",
                    data=data,
                )

        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_USERNAME): str,
                    vol.Required(CONF_PASSWORD): str,
                }
            ),
            errors=errors,
        )

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """Handle re-authentication when credentials expire."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Confirm re-authentication credentials."""
        reauth_entry = self._get_reauth_entry()
        errors: dict[str, str] = {}
        default_email = reauth_entry.data.get(CONF_USERNAME, "")

        if user_input is not None:
            email = user_input[CONF_USERNAME].strip()
            password = user_input[CONF_PASSWORD]
            device_id = reauth_entry.data.get(CONF_DEVICE_ID) or str(uuid4())
            try:
                user_id, data = await self._async_validate_credentials(
                    email, password, device_id=device_id
                )
            except Exception as err:  # noqa: BLE001
                errors["base"] = self._map_exception(err)
            else:
                await self.async_set_unique_id(user_id)
                self._abort_if_unique_id_mismatch()
                return self.async_update_reload_and_abort(
                    reauth_entry,
                    title=f"Svea Solar ({email})",
                    data=data,
                )

        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_USERNAME, default=default_email): str,
                    vol.Required(CONF_PASSWORD): str,
                }
            ),
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle reconfiguration of credentials."""
        reconfigure_entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        default_email = reconfigure_entry.data.get(CONF_USERNAME, "")

        if user_input is not None:
            email = user_input[CONF_USERNAME].strip()
            password = user_input[CONF_PASSWORD]
            device_id = reconfigure_entry.data.get(CONF_DEVICE_ID) or str(uuid4())
            try:
                user_id, data = await self._async_validate_credentials(
                    email, password, device_id=device_id
                )
            except Exception as err:  # noqa: BLE001
                errors["base"] = self._map_exception(err)
            else:
                await self.async_set_unique_id(user_id)
                self._abort_if_unique_id_mismatch()
                return self.async_update_reload_and_abort(
                    reconfigure_entry,
                    title=f"Svea Solar ({email})",
                    data=data,
                )

        return self.async_show_form(
            step_id="reconfigure",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_USERNAME, default=default_email): str,
                    vol.Required(CONF_PASSWORD): str,
                }
            ),
            errors=errors,
        )
