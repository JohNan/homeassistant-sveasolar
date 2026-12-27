"""Tests for integration setup, migration, unload, and token persistence."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_ACCESS_TOKEN, CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant
from pysveasolar import AuthenticationError, SveaSolarError
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.sveasolar.const import (
    CONF_DEVICE_ID,
    CONF_ID_TOKEN,
    CONF_REFRESH_TOKEN,
    DOMAIN,
)
from custom_components.sveasolar.coordinator import HomeAssistantTokenManager

from .conftest import (
    TEST_ACCESS_TOKEN,
    TEST_EMAIL,
    TEST_ID_TOKEN,
    TEST_PASSWORD,
    TEST_USER_ID,
    make_jwt,
)


async def test_setup_and_unload_entry(
    hass: HomeAssistant, patch_api: MagicMock, mock_config_entry: MockConfigEntry
) -> None:
    assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()
    assert mock_config_entry.state is ConfigEntryState.LOADED

    assert await hass.config_entries.async_unload(mock_config_entry.entry_id)
    await hass.async_block_till_done()
    assert mock_config_entry.state is ConfigEntryState.NOT_LOADED
    patch_api.async_disconnect_websockets.assert_awaited_once()


async def test_migrate_v1_to_v2(hass: HomeAssistant, patch_api: MagicMock) -> None:
    v1_entry = MockConfigEntry(
        domain=DOMAIN,
        version=1,
        unique_id=TEST_USER_ID,
        data={
            CONF_USERNAME: TEST_EMAIL,
            CONF_PASSWORD: TEST_PASSWORD,
            CONF_ACCESS_TOKEN: "stale_access",
            CONF_REFRESH_TOKEN: "stale_refresh",
        },
    )
    v1_entry.add_to_hass(hass)

    assert await hass.config_entries.async_setup(v1_entry.entry_id)
    await hass.async_block_till_done()
    assert v1_entry.version == 2
    assert v1_entry.data.get(CONF_DEVICE_ID)
    assert v1_entry.state is ConfigEntryState.LOADED


async def test_token_update_does_not_reload_entry(
    hass: HomeAssistant, patch_api: MagicMock, mock_config_entry: MockConfigEntry
) -> None:
    assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    with patch.object(hass.config_entries, "async_reload") as reload_mock:
        tm = HomeAssistantTokenManager(hass, mock_config_entry)
        tm.update(make_jwt(), "new_refresh", TEST_ID_TOKEN)
        await hass.async_block_till_done()

    reload_mock.assert_not_called()
    assert mock_config_entry.data[CONF_REFRESH_TOKEN] == "new_refresh"
    assert mock_config_entry.data[CONF_ID_TOKEN] == TEST_ID_TOKEN


@pytest.mark.parametrize(
    ("exc", "expected_state"),
    [
        (AuthenticationError(401, "bad"), ConfigEntryState.SETUP_ERROR),
        (SveaSolarError("timeout"), ConfigEntryState.SETUP_RETRY),
    ],
)
async def test_setup_login_failures(
    hass: HomeAssistant,
    patch_api: MagicMock,
    exc: Exception,
    expected_state: ConfigEntryState,
) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN,
        version=2,
        unique_id=TEST_USER_ID,
        data={
            CONF_USERNAME: TEST_EMAIL,
            CONF_PASSWORD: TEST_PASSWORD,
            CONF_ACCESS_TOKEN: None,
            CONF_REFRESH_TOKEN: None,
            CONF_ID_TOKEN: None,
            CONF_DEVICE_ID: "dev-1",
        },
    )
    entry.add_to_hass(hass)
    patch_api.async_login.side_effect = exc

    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is expected_state
    assert TEST_ACCESS_TOKEN  # keep fixture reference explicit
