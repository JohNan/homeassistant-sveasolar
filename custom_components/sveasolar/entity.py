"""Base entity and device hierarchy helpers for Svea Solar."""

from __future__ import annotations

import re
from datetime import datetime, time, timedelta
from typing import Any

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import EntityDescription
from homeassistant.helpers.update_coordinator import (
    CoordinatorEntity,
    DataUpdateCoordinator,
)
from homeassistant.util import dt as dt_util

from .const import DOMAIN

_CAMEL_RE_1 = re.compile(r"(.)([A-Z][a-z]+)")
_CAMEL_RE_2 = re.compile(r"([a-z0-9])([A-Z])")

CONFIGURATION_URL = "https://app.sveasolar.com"


def to_snake_case(value: str) -> str:
    """Convert PascalCase/camelCase/UPPER_CASE API enum strings to snake_case."""
    if not value:
        return "unknown"
    if "_" in value:
        return value.lower()
    step1 = _CAMEL_RE_1.sub(r"\1_\2", value)
    return _CAMEL_RE_2.sub(r"\1_\2", step1).lower()


def parse_deadline(deadline: str | None) -> time | None:
    """Parse an HH:MM deadline string into a datetime.time."""
    if not deadline:
        return None
    parts = deadline.split(":")
    if len(parts) != 2:
        return None
    try:
        return time(hour=int(parts[0]), minute=int(parts[1]))
    except ValueError:
        return None


def next_deadline_datetime(deadline: str | time) -> str | None:
    """Compute the next UTC ISO-8601 datetime for a local HH:MM deadline."""
    parsed = parse_deadline(deadline) if isinstance(deadline, str) else deadline
    if parsed is None:
        return None
    tz = dt_util.get_default_time_zone()
    now_local = dt_util.now(tz)
    candidate = datetime.combine(now_local.date(), parsed, tzinfo=tz)
    if candidate <= now_local:
        candidate = datetime.combine(
            now_local.date() + timedelta(days=1), parsed, tzinfo=tz
        )
    return dt_util.as_utc(candidate).strftime("%Y-%m-%dT%H:%M:%SZ")


def location_device_info(location_id: str, name: str) -> DeviceInfo:
    """Build DeviceInfo for a Svea Solar location."""
    return DeviceInfo(
        identifiers={(DOMAIN, f"location_{location_id}")},
        name=name,
        manufacturer="Svea Solar",
        model="Location",
        configuration_url=CONFIGURATION_URL,
    )


def solar_device_info(
    solar_id: str,
    location_id: str,
    name: str,
    *,
    manufacturer: str | None = None,
    model: str | None = None,
) -> DeviceInfo:
    """Build DeviceInfo for a solar asset linked to its location."""
    return DeviceInfo(
        identifiers={(DOMAIN, f"solar_{solar_id}")},
        name=name,
        manufacturer=manufacturer or "Svea Solar",
        model=model or "Solar Installation",
        via_device=(DOMAIN, f"location_{location_id}"),  # type: ignore[typeddict-unknown-key]
        configuration_url=CONFIGURATION_URL,
    )


def battery_device_info(
    battery_id: str,
    location_id: str,
    name: str,
) -> DeviceInfo:
    """Build DeviceInfo for a battery linked to its location."""
    return DeviceInfo(
        identifiers={(DOMAIN, f"battery_{battery_id}")},
        name=name,
        manufacturer="Svea Solar",
        model="Battery",
        via_device=(DOMAIN, f"location_{location_id}"),  # type: ignore[typeddict-unknown-key]
        configuration_url=CONFIGURATION_URL,
    )


def ev_device_info(vehicle_id: str, name: str) -> DeviceInfo:
    """Build DeviceInfo for an electric vehicle."""
    return DeviceInfo(
        identifiers={(DOMAIN, f"ev_{vehicle_id}")},
        name=name,
        manufacturer="Svea Solar",
        model="Electric Vehicle",
        configuration_url=CONFIGURATION_URL,
    )


def ev_charger_device_info(
    charger_id: str,
    name: str,
    location_id: str | None = None,
) -> DeviceInfo:
    """Build DeviceInfo for an EV charger, optionally linked to a location."""
    info = DeviceInfo(
        identifiers={(DOMAIN, f"ev_charger_{charger_id}")},
        name=name,
        manufacturer="Svea Solar",
        model="EV Charger",
        configuration_url=CONFIGURATION_URL,
    )
    if location_id:
        info["via_device"] = (DOMAIN, f"location_{location_id}")  # type: ignore[typeddict-unknown-key]
    return info


def heat_pump_device_info(
    heat_pump_id: str,
    location_id: str,
    name: str,
    *,
    manufacturer: str | None = None,
    model: str | None = None,
) -> DeviceInfo:
    """Build DeviceInfo for a heat pump linked to its location."""
    return DeviceInfo(
        identifiers={(DOMAIN, f"heat_pump_{heat_pump_id}")},
        name=name,
        manufacturer=manufacturer or "Svea Solar",
        model=model or "Heat Pump",
        via_device=(DOMAIN, f"location_{location_id}"),  # type: ignore[typeddict-unknown-key]
        configuration_url=CONFIGURATION_URL,
    )


class SveaSolarEntity[CoordinatorT: DataUpdateCoordinator[Any]](
    CoordinatorEntity[CoordinatorT]
):
    """Base entity for all Svea Solar platforms."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: CoordinatorT,
        device_scope: str,
        asset_id: str,
        description: EntityDescription,
        device_info: DeviceInfo,
    ) -> None:
        """Initialize the base entity."""
        super().__init__(coordinator)
        self._asset_id = asset_id
        self.entity_description = description
        self._attr_unique_id = f"{device_scope}_{asset_id}_{description.key}"
        self._attr_device_info = device_info
