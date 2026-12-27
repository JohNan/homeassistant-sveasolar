"""Time platform for Svea Solar."""

from __future__ import annotations

from datetime import time

from aiohttp import ClientError
from homeassistant.components.time import TimeEntity, TimeEntityDescription
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from pysveasolar import EvSmartChargingState, SveaSolarError

from . import SveaSolarConfigEntry
from .coordinator import SveaSolarFastCoordinator
from .entity import (
    SveaSolarEntity,
    ev_device_info,
    next_deadline_datetime,
    parse_deadline,
)

_SMART_CHARGING_ON_STATES = frozenset(
    {
        EvSmartChargingState.ACTIVE,
        EvSmartChargingState.OVERRIDDEN,
    }
)
_DEFAULT_PROTECTIVE_CHARGE_LIMIT = 30.0

EV_SMART_CHARGING_DEADLINE_DESCRIPTION = TimeEntityDescription(
    key="ev_smart_charging_deadline",
    translation_key="ev_smart_charging_deadline",
    entity_category=EntityCategory.CONFIG,
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SveaSolarConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up Svea Solar time entities."""
    coordinator = entry.runtime_data.fast_coordinator
    entities: list[SveaSolarEvSmartChargingDeadlineTime] = []

    for ev_summary in coordinator.data.my_system.electric_vehicles:
        vehicle = coordinator.data.vehicles.get(ev_summary.id)
        if vehicle is not None and vehicle.vehicle_features.smart_charging:
            entities.append(
                SveaSolarEvSmartChargingDeadlineTime(
                    coordinator=coordinator,
                    vehicle_id=ev_summary.id,
                    name=vehicle.name or ev_summary.name,
                )
            )

    async_add_entities(entities)


class SveaSolarEvSmartChargingDeadlineTime(
    SveaSolarEntity[SveaSolarFastCoordinator], TimeEntity
):
    """Time entity for EV smart charging daily deadline."""

    def __init__(
        self,
        coordinator: SveaSolarFastCoordinator,
        vehicle_id: str,
        name: str,
    ) -> None:
        """Initialize the EV smart charging deadline entity."""
        super().__init__(
            coordinator=coordinator,
            device_scope="ev",
            asset_id=vehicle_id,
            description=EV_SMART_CHARGING_DEADLINE_DESCRIPTION,
            device_info=ev_device_info(vehicle_id, name),
        )

    @property
    def available(self) -> bool:
        """Return if the entity is available."""
        return super().available and self._asset_id in self.coordinator.data.vehicles

    @property
    def native_value(self) -> time | None:
        """Return the configured daily deadline time."""
        vehicle = self.coordinator.data.vehicles.get(self._asset_id)
        if vehicle is None or vehicle.smart_charging_status is None:
            return None
        return parse_deadline(vehicle.smart_charging_status.daily_deadline)

    async def async_set_value(self, value: time) -> None:
        """Update the daily deadline time while preserving other policy fields."""
        vehicle = self.coordinator.data.vehicles.get(self._asset_id)
        smart = vehicle.smart_charging_status if vehicle is not None else None
        smart_charging_enabled = (
            smart is not None
            and smart.smart_charging_status in _SMART_CHARGING_ON_STATES
        )
        protective_limit = (
            smart.protective_charge_limit
            if smart is not None and smart.protective_charge_limit is not None
            else _DEFAULT_PROTECTIVE_CHARGE_LIMIT
        )
        daily_deadline = f"{value.hour:02d}:{value.minute:02d}"
        daily_deadline_datetime = next_deadline_datetime(value)
        try:
            updated = await self.coordinator.api.async_update_ev_smart_charging_policy(
                self._asset_id,
                smart_charging_enabled=smart_charging_enabled,
                protective_battery_level=protective_limit,
                daily_deadline=daily_deadline,
                daily_deadline_datetime=daily_deadline_datetime,
            )
        except (SveaSolarError, ClientError) as err:
            raise HomeAssistantError(
                f"Failed to set smart charging deadline for EV {self._asset_id}: {err}"
            ) from err
        self.coordinator.update_vehicle(updated)
