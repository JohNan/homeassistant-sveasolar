"""Tests for all Svea Solar entity platforms and diagnostics."""

from __future__ import annotations

from datetime import time
from unittest.mock import MagicMock

from homeassistant.components.climate import SERVICE_SET_TEMPERATURE, HVACMode
from homeassistant.components.diagnostics import REDACTED
from homeassistant.components.number import SERVICE_SET_VALUE as NUMBER_SET_VALUE
from homeassistant.components.select import SERVICE_SELECT_OPTION
from homeassistant.components.switch import SERVICE_TURN_OFF, SERVICE_TURN_ON
from homeassistant.components.time import SERVICE_SET_VALUE as TIME_SET_VALUE
from homeassistant.const import ATTR_ENTITY_ID, ATTR_TEMPERATURE
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pysveasolar import BatteryDetails
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.sveasolar import sensor as sensor_platform
from custom_components.sveasolar.const import DOMAIN
from custom_components.sveasolar.diagnostics import async_get_config_entry_diagnostics

from .conftest import TEST_EMAIL, TEST_PASSWORD


def _entity_id_by_unique_id(hass: HomeAssistant, unique_id: str, domain: str) -> str:
    reg = er.async_get(hass)
    entity_id = reg.async_get_entity_id(domain, DOMAIN, unique_id)
    assert entity_id is not None, f"Missing entity {domain} unique_id={unique_id}"
    return entity_id


async def test_sensor_and_binary_sensor_states(
    hass: HomeAssistant, patch_api: MagicMock, mock_config_entry: MockConfigEntry
) -> None:
    assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    # Location fast & slow sensors
    spot = hass.states.get(
        _entity_id_by_unique_id(hass, "location_loc_01J9X_spot_price", "sensor")
    )
    assert spot is not None
    assert float(spot.state) == 0.342
    assert spot.attributes["tomorrow_valid"] is True

    home_load = hass.states.get(
        _entity_id_by_unique_id(hass, "location_loc_01J9X_power_to_home", "sensor")
    )
    assert home_load is not None and float(home_load.state) == 2.5

    ev_flow = hass.states.get(
        _entity_id_by_unique_id(hass, "location_loc_01J9X_power_to_ev", "sensor")
    )
    assert ev_flow is not None and float(ev_flow.state) == 0.5

    grid_area = hass.states.get(
        _entity_id_by_unique_id(hass, "location_loc_01J9X_grid_area", "sensor")
    )
    assert grid_area is not None and grid_area.state == "se3"

    peak = hass.states.get(
        _entity_id_by_unique_id(hass, "location_loc_01J9X_peak_fee", "sensor")
    )
    assert peak is not None and float(peak.state) == 428.5

    savings = hass.states.get(
        _entity_id_by_unique_id(
            hass, "location_loc_01J9X_economy_savings_year", "sensor"
        )
    )
    assert savings is not None and float(savings.state) == 6420.5

    solar_today = hass.states.get(
        _entity_id_by_unique_id(
            hass, "location_loc_01J9X_solar_production_today", "sensor"
        )
    )
    assert solar_today is not None and float(solar_today.state) == 18.6

    # Battery & EV sensors
    bat_soc = hass.states.get(
        _entity_id_by_unique_id(hass, "battery_bat_01J9X_battery_soc", "sensor")
    )
    assert bat_soc is not None and float(bat_soc.state) == 72.0

    ev_status = hass.states.get(
        _entity_id_by_unique_id(hass, "ev_veh_01J9X_ev_charging_status", "sensor")
    )
    assert ev_status is not None and ev_status.state == "smart_charging"

    # Binary sensors
    bat_fault = hass.states.get(
        _entity_id_by_unique_id(
            hass, "battery_bat_01J9X_battery_fault", "binary_sensor"
        )
    )
    assert bat_fault is not None and bat_fault.state == "off"

    hp_conn = hass.states.get(
        _entity_id_by_unique_id(
            hass, "heat_pump_hp_01J9X_heat_pump_connected", "binary_sensor"
        )
    )
    assert hp_conn is not None and hp_conn.state == "on"


async def test_control_platforms_and_climate(
    hass: HomeAssistant, patch_api: MagicMock, mock_config_entry: MockConfigEntry
) -> None:
    assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    # Battery mode select
    mode_eid = _entity_id_by_unique_id(hass, "battery_bat_01J9X_battery_mode", "select")
    await hass.services.async_call(
        "select",
        SERVICE_SELECT_OPTION,
        {ATTR_ENTITY_ID: mode_eid, "option": "self_consumption"},
        blocking=True,
    )
    patch_api.async_set_battery_mode.assert_awaited_once_with(
        "bat_01J9X", "SelfConsumption"
    )

    # EV charging switch
    ev_charge_eid = _entity_id_by_unique_id(hass, "ev_veh_01J9X_ev_charging", "switch")
    await hass.services.async_call(
        "switch", SERVICE_TURN_OFF, {ATTR_ENTITY_ID: ev_charge_eid}, blocking=True
    )
    patch_api.async_stop_ev_charging.assert_awaited_once_with("veh_01J9X")
    await hass.services.async_call(
        "switch", SERVICE_TURN_ON, {ATTR_ENTITY_ID: ev_charge_eid}, blocking=True
    )
    patch_api.async_start_ev_charging.assert_awaited_once_with("veh_01J9X")

    # EV protective charge limit number
    limit_eid = _entity_id_by_unique_id(
        hass, "ev_veh_01J9X_ev_protective_charge_limit", "number"
    )
    await hass.services.async_call(
        "number",
        NUMBER_SET_VALUE,
        {ATTR_ENTITY_ID: limit_eid, "value": 45},
        blocking=True,
    )
    patch_api.async_update_ev_smart_charging_policy.assert_awaited()

    # EV smart charging deadline time
    deadline_eid = _entity_id_by_unique_id(
        hass, "ev_veh_01J9X_ev_smart_charging_deadline", "time"
    )
    await hass.services.async_call(
        "time",
        TIME_SET_VALUE,
        {ATTR_ENTITY_ID: deadline_eid, "time": time(6, 30)},
        blocking=True,
    )
    assert (
        patch_api.async_update_ev_smart_charging_policy.call_args.kwargs[
            "daily_deadline"
        ]
        == "06:30"
    )

    # Heat pump climate
    climate_eid = _entity_id_by_unique_id(
        hass, "heat_pump_hp_01J9X_heat_pump_climate", "climate"
    )
    climate_state = hass.states.get(climate_eid)
    assert climate_state is not None and climate_state.state == HVACMode.HEAT
    await hass.services.async_call(
        "climate",
        SERVICE_SET_TEMPERATURE,
        {ATTR_ENTITY_ID: climate_eid, ATTR_TEMPERATURE: 22.0},
        blocking=True,
    )
    patch_api.async_set_heat_pump_target_temperature.assert_awaited_once_with(
        "hp_01J9X", 22.0
    )

    # Heat pump spot price switch + factor number
    hp_switch_eid = _entity_id_by_unique_id(
        hass, "heat_pump_hp_01J9X_heat_pump_spot_price_control", "switch"
    )
    await hass.services.async_call(
        "switch", SERVICE_TURN_OFF, {ATTR_ENTITY_ID: hp_switch_eid}, blocking=True
    )
    patch_api.async_set_heat_pump_control_settings.assert_awaited_with(
        "hp_01J9X", control_on_spot_price=False, spot_price_factor_index=5.0
    )

    hp_num_eid = _entity_id_by_unique_id(
        hass, "heat_pump_hp_01J9X_heat_pump_spot_price_factor", "number"
    )
    await hass.services.async_call(
        "number",
        NUMBER_SET_VALUE,
        {ATTR_ENTITY_ID: hp_num_eid, "value": 8},
        blocking=True,
    )
    patch_api.async_set_heat_pump_control_settings.assert_awaited_with(
        "hp_01J9X", control_on_spot_price=True, spot_price_factor_index=8.0
    )


async def test_diagnostics_redacts_secrets(
    hass: HomeAssistant, patch_api: MagicMock, mock_config_entry: MockConfigEntry
) -> None:
    assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    result = await async_get_config_entry_diagnostics(hass, mock_config_entry)
    raw = str(result)
    assert TEST_PASSWORD not in raw
    assert TEST_EMAIL not in raw
    assert "Solgatan 12" not in raw
    assert "735999109123456789" not in raw
    assert result["entry"]["data"]["password"] == REDACTED
    assert result["entry"]["data"]["username"] == REDACTED


async def test_battery_live_payload_and_disabled_energy_sensors(
    hass: HomeAssistant, patch_api: MagicMock, mock_config_entry: MockConfigEntry
) -> None:
    patch_api.async_get_battery.return_value = BatteryDetails.from_dict(
        {
            "id": "bat_01J9X",
            "name": "Homevolt",
            "locationName": "Home",
            "modes": {
                "optOut": False,
                "options": [
                    {"id": "SelfConsumption", "active": False, "services": []},
                    {
                        "id": "SmartMode",
                        "active": True,
                        "services": [
                            {
                                "id": "EnergyOptimization",
                                "name": "Energioptimering",
                                "status": "Aktiverat",
                            },
                            {
                                "id": "GridServices",
                                "name": "Nättjänster (VPP)",
                                "status": "Aktiverat",
                            },
                        ],
                    },
                ],
            },
            "todaysActivity": {
                "charging": {"text": "Laddat", "value": 2670.97, "unit": "kWh"},
                "discharging": {"text": "Urladdat", "value": 2528.6, "unit": "kWh"},
            },
            "charge": 0.042,
            "reserve": 0.3,
        }
    )

    assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    eop = hass.states.get(
        _entity_id_by_unique_id(
            hass, "battery_bat_01J9X_battery_energy_optimization", "binary_sensor"
        )
    )
    assert eop is not None and eop.state == "on"

    grid_svc = hass.states.get(
        _entity_id_by_unique_id(
            hass, "battery_bat_01J9X_battery_grid_services", "binary_sensor"
        )
    )
    assert grid_svc is not None and grid_svc.state == "on"

    soc = hass.states.get(
        _entity_id_by_unique_id(hass, "battery_bat_01J9X_battery_soc", "sensor")
    )
    assert soc is not None and float(soc.state) == 4.2

    reserve = hass.states.get(
        _entity_id_by_unique_id(hass, "battery_bat_01J9X_battery_reserve", "sensor")
    )
    assert reserve is not None and float(reserve.state) == 30.0

    reg = er.async_get(hass)
    for key in ("battery_charged_today", "battery_discharged_today"):
        entry_id = _entity_id_by_unique_id(hass, f"battery_bat_01J9X_{key}", "sensor")
        reg_entry = reg.async_get(entry_id)
        assert reg_entry is not None
        assert reg_entry.disabled_by == er.RegistryEntryDisabler.INTEGRATION

        desc = next(d for d in sensor_platform.BATTERY_SENSORS if d.key == key)
        assert desc.state_class is None
