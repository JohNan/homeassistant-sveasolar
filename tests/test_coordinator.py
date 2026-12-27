"""Tests for Svea Solar fast/slow coordinators and WebSocket updates."""

from __future__ import annotations

from unittest.mock import MagicMock

from homeassistant.core import HomeAssistant
from pysveasolar import (
    BadRequestError,
    NotFoundError,
    WebSocketEventType,
    WebSocketMessage,
)
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.sveasolar.coordinator import (
    SveaSolarFastCoordinator,
    SveaSolarSlowCoordinator,
)

from .conftest import sample_badges, sample_power_flows, sample_vehicle


async def test_slow_coordinator_ignores_optional_feature_errors(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, mock_api: MagicMock
) -> None:
    fast = SveaSolarFastCoordinator(hass, mock_config_entry, mock_api)
    await fast.async_refresh()

    mock_api.async_get_peak_fee.side_effect = NotFoundError(
        404, "Not found", "peak_tariff_not_found"
    )
    mock_api.async_get_economy.side_effect = BadRequestError(
        400, "Bad request", "no_economy_assets_found"
    )
    mock_api.async_get_energy_invoices.side_effect = NotFoundError(404, "Not found")

    slow = SveaSolarSlowCoordinator(hass, mock_config_entry, mock_api, fast)
    await slow.async_refresh()

    assert slow.last_update_success is True
    assert slow.data.peak_fees == {}
    assert slow.data.economy is None
    assert slow.data.invoices == []
    assert "loc_01J9X" in slow.data.spot_prices


async def test_fast_coordinator_deduplicates_chargers_and_handles_ws(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, mock_api: MagicMock
) -> None:
    fast = SveaSolarFastCoordinator(hass, mock_config_entry, mock_api)
    await fast.async_refresh()

    assert list(fast.data.ev_charger_summaries.keys()) == ["evc_01J9X"]
    assert fast.data.ev_charger_summaries["evc_01J9X"].location_id == "loc_01J9X"
    assert fast.data.ev_charger_summaries["evc_01J9X"].charge_rate == 11.0

    fast._handle_badges_message(
        WebSocketMessage(
            id="1",
            type=WebSocketEventType.BADGES_UPDATED,
            data=sample_badges(),
            time="2026-12-27T00:00:00Z",
            data_content_type="application/json",
            source="home",
        )
    )
    assert fast.data.badges["bat_01J9X"].fill == 0.78

    flow = sample_power_flows()[0]
    fast._handle_power_flow_message(
        WebSocketMessage(
            id="2",
            type=WebSocketEventType.LIVE_DATA,
            data=flow,
            time="2026-12-27T00:00:00Z",
            data_content_type="application/json",
            source="live-data",
        )
    )
    assert fast.data.power_flows["loc_01J9X"].id == "loc_01J9X"

    vehicle = sample_vehicle()
    fast._handle_ev_message(
        WebSocketMessage(
            id="3",
            type=WebSocketEventType.VEHICLE_DETAILS_UPDATED,
            data=vehicle,
            time="2026-12-27T00:00:00Z",
            data_content_type="application/json",
            source="ev",
        )
    )
    assert fast.data.vehicles["veh_01J9X"].id == "veh_01J9X"
