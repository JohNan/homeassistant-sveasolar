"""Validation tests for manifest, hacs.json, strings.json, and translations."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass

from custom_components.sveasolar import (
    binary_sensor,
    climate,
    number,
    select,
    sensor,
    switch,
    time,
)
from custom_components.sveasolar.const import BATTERY_MODE_TO_OPTION

COMPONENT_DIR = (
    Path(__file__).resolve().parent.parent / "custom_components" / "sveasolar"
)


def _key_tree(data: Any) -> Any:
    if isinstance(data, dict):
        return {k: _key_tree(v) for k, v in data.items()}
    return type(data).__name__


def test_manifests_and_translations_valid_and_in_sync() -> None:
    manifest = json.loads((COMPONENT_DIR / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["domain"] == "sveasolar"
    assert manifest["version"] == "1.0.1"
    assert manifest["iot_class"] == "cloud_push"
    assert manifest["requirements"] == ["pysveasolar==1.0.1"]

    strings = json.loads((COMPONENT_DIR / "strings.json").read_text(encoding="utf-8"))
    en = json.loads(
        (COMPONENT_DIR / "translations" / "en.json").read_text(encoding="utf-8")
    )
    sv = json.loads(
        (COMPONENT_DIR / "translations" / "sv.json").read_text(encoding="utf-8")
    )

    assert strings == en
    assert _key_tree(strings) == _key_tree(sv)

    # hassfest requires every entity state translation key to be lowercase
    for platform, entities in strings["entity"].items():
        for entity_key, entry in entities.items():
            for state_key in entry.get("state", {}):
                assert state_key == state_key.lower(), (
                    f"{platform}.{entity_key} state key {state_key!r} must be lowercase"
                )


def test_all_platform_translation_keys_and_enum_options_present() -> None:
    strings = json.loads((COMPONENT_DIR / "strings.json").read_text(encoding="utf-8"))
    entity_strings = strings["entity"]

    sensor_descriptions: list[Any] = [
        *sensor.LOCATION_FAST_SENSORS,
        sensor.GRID_AREA_SENSOR,
        *sensor.LOCATION_SLOW_SENSORS,
        sensor._peak_fee_sensor("SEK"),
        sensor.PEAK_FEE_AVERAGE_SENSOR,
        *sensor.ECONOMY_SAVINGS_SENSORS,
        *sensor.ECONOMY_EARNINGS_SENSORS,
        *sensor.ECONOMY_TOTAL_SENSORS,
        sensor.SOLAR_PRODUCTION_TODAY_SENSOR,
        sensor.LATEST_INVOICE_COST_SENSOR,
        *sensor.SOLAR_SENSORS,
        *sensor.BATTERY_SENSORS,
        *sensor.EV_SENSORS,
        *sensor.EV_CHARGER_SENSORS,
        *sensor.HEAT_PUMP_SENSORS,
    ]
    for desc in sensor_descriptions:
        assert desc.translation_key in entity_strings["sensor"], (
            f"Missing sensor translation_key {desc.translation_key!r}"
        )
        if desc.device_class is SensorDeviceClass.ENUM:
            assert desc.options, f"ENUM sensor {desc.key} missing options"
            state_map = entity_strings["sensor"][desc.translation_key].get("state", {})
            for option in desc.options:
                assert option in state_map, (
                    f"Missing state translation for sensor.{desc.translation_key}.{option}"
                )

    for desc in (
        *binary_sensor.BATTERY_BINARY_SENSORS,
        *binary_sensor.EV_BINARY_SENSORS,
        *binary_sensor.EV_CHARGER_BINARY_SENSORS,
        *binary_sensor.HEAT_PUMP_BINARY_SENSORS,
    ):
        assert desc.translation_key in entity_strings["binary_sensor"]

    assert select.BATTERY_MODE_DESCRIPTION.translation_key in entity_strings["select"]
    mode_states = entity_strings["select"]["battery_mode"]["state"]
    for option in BATTERY_MODE_TO_OPTION.values():
        assert option in mode_states

    for desc in (
        switch.EV_CHARGING_DESCRIPTION,
        switch.EV_SMART_CHARGING_DESCRIPTION,
        switch.HEAT_PUMP_SPOT_PRICE_CONTROL_DESCRIPTION,
    ):
        assert desc.translation_key in entity_strings["switch"]

    for desc in (
        number.EV_PROTECTIVE_CHARGE_LIMIT_DESCRIPTION,
        number.HEAT_PUMP_SPOT_PRICE_FACTOR_DESCRIPTION,
    ):
        assert desc.translation_key in entity_strings["number"]

    assert (
        time.EV_SMART_CHARGING_DEADLINE_DESCRIPTION.translation_key
        in entity_strings["time"]
    )
    assert (
        climate.HEAT_PUMP_CLIMATE_DESCRIPTION.translation_key
        in entity_strings["climate"]
    )
