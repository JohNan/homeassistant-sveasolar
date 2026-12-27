"""The Svea Solar integration."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from uuid import uuid4

from aiohttp import ClientError
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    CONF_ACCESS_TOKEN,
    CONF_PASSWORD,
    CONF_USERNAME,
)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from pysveasolar import (
    AuthenticationError,
    ClientConfig,
    SveaSolarAPI,
    SveaSolarError,
)

from .const import (
    CONF_DEVICE_ID,
    CONF_ID_TOKEN,
    CONF_REFRESH_TOKEN,
    PLATFORMS,
)
from .coordinator import (
    HomeAssistantTokenManager,
    SveaSolarFastCoordinator,
    SveaSolarSlowCoordinator,
)

_LOGGER = logging.getLogger(__name__)


@dataclass
class SveaSolarRuntimeData:
    """Runtime data stored on the Svea Solar config entry."""

    api: SveaSolarAPI
    fast_coordinator: SveaSolarFastCoordinator
    slow_coordinator: SveaSolarSlowCoordinator


type SveaSolarConfigEntry = ConfigEntry[SveaSolarRuntimeData]


def _build_client_config(hass: HomeAssistant) -> ClientConfig:
    locale = (hass.config.language or "en").replace("_", "-")
    if "-" not in locale:
        locale = f"{locale}-SE" if locale.lower() == "sv" else f"{locale}-US"
    return ClientConfig(
        timezone=hass.config.time_zone or "Europe/Stockholm",
        locale=locale,
    )


async def async_migrate_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Migrate legacy v1 config entries to v2."""
    _LOGGER.debug("Migrating Svea Solar config entry from version %s", entry.version)
    if entry.version == 1:
        new_data = dict(entry.data)
        new_data.pop(CONF_ACCESS_TOKEN, None)
        new_data.pop(CONF_REFRESH_TOKEN, None)
        new_data.setdefault(CONF_DEVICE_ID, str(uuid4()))
        hass.config_entries.async_update_entry(entry, data=new_data, version=2)
        _LOGGER.info("Migrated Svea Solar config entry %s to version 2", entry.entry_id)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: SveaSolarConfigEntry) -> bool:
    """Set up Svea Solar from a config entry."""
    username = entry.data.get(CONF_USERNAME)
    password = entry.data.get(CONF_PASSWORD)
    if not username or not password:
        raise ConfigEntryAuthFailed("Missing Svea Solar credentials")

    token_manager = HomeAssistantTokenManager(hass, entry)
    api = SveaSolarAPI(
        session=async_get_clientsession(hass),
        token_manager=token_manager,
        config=_build_client_config(hass),
    )

    if not token_manager.is_token_valid():
        if token_manager.refresh_token:
            try:
                await api.async_refresh_token()
            except AuthenticationError:
                _LOGGER.debug("Stored refresh token rejected; falling back to login")
            except (SveaSolarError, ClientError, TimeoutError) as err:
                raise ConfigEntryNotReady(
                    f"Unable to reach Svea Solar API: {err}"
                ) from err

        if not token_manager.is_token_valid():
            try:
                await api.async_login(username, password)
            except AuthenticationError as err:
                raise ConfigEntryAuthFailed("Invalid Svea Solar credentials") from err
            except (SveaSolarError, ClientError, TimeoutError) as err:
                raise ConfigEntryNotReady(
                    f"Unable to sign in to Svea Solar API: {err}"
                ) from err

    fast_coordinator = SveaSolarFastCoordinator(hass, entry, api)
    slow_coordinator = SveaSolarSlowCoordinator(hass, entry, api, fast_coordinator)

    await fast_coordinator.async_config_entry_first_refresh()
    await slow_coordinator.async_config_entry_first_refresh()

    entry.runtime_data = SveaSolarRuntimeData(
        api=api,
        fast_coordinator=fast_coordinator,
        slow_coordinator=slow_coordinator,
    )

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    fast_coordinator.start_websockets()
    return True


async def async_unload_entry(hass: HomeAssistant, entry: SveaSolarConfigEntry) -> bool:
    """Unload a Svea Solar config entry."""
    await entry.runtime_data.fast_coordinator.async_stop_websockets()
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


__all__ = [
    "CONF_ID_TOKEN",
    "SveaSolarConfigEntry",
    "SveaSolarRuntimeData",
    "async_migrate_entry",
    "async_setup_entry",
    "async_unload_entry",
]
