"""Switch platform for Svea Solar."""

from __future__ import annotations

from typing import Any

from aiohttp import ClientError
from homeassistant.components.switch import SwitchEntity, SwitchEntityDescription
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from pysveasolar import EvChargingStatus, EvSmartChargingState, SveaSolarError

from . import SveaSolarConfigEntry
from .coordinator import SveaSolarFastCoordinator
from .entity import (
    SveaSolarEntity,
    ev_device_info,
    heat_pump_device_info,
    next_deadline_datetime,
)

_ACTIVE_CHARGING_STATUSES = frozenset(
    {
        EvChargingStatus.CHARGING,
        EvChargingStatus.SMART_CHARGING,
        EvChargingStatus.PROTECTIVE_CHARGING,
        EvChargingStatus.STARTING_CHARGE,
    }
)
_SMART_CHARGING_ON_STATES = frozenset(
    {
        EvSmartChargingState.ACTIVE,
        EvSmartChargingState.OVERRIDDEN,
    }
)

_DEFAULT_PROTECTIVE_CHARGE_LIMIT = 30.0
_DEFAULT_DAILY_DEADLINE = "07:00"
_DEFAULT_SPOT_PRICE_FACTOR_INDEX = 5.0

EV_CHARGING_DESCRIPTION = SwitchEntityDescription(
    key="ev_charging",
    translation_key="ev_charging",
)
EV_SMART_CHARGING_DESCRIPTION = SwitchEntityDescription(
    key="ev_smart_charging",
    translation_key="ev_smart_charging",
)
HEAT_PUMP_SPOT_PRICE_CONTROL_DESCRIPTION = SwitchEntityDescription(
    key="heat_pump_spot_price_control",
    translation_key="heat_pump_spot_price_control",
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SveaSolarConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up Svea Solar switch entities."""
    coordinator = entry.runtime_data.fast_coordinator
    entities: list[SwitchEntity] = []

    for ev_summary in coordinator.data.my_system.electric_vehicles:
        vehicle = coordinator.data.vehicles.get(ev_summary.id)
        if vehicle is None:
            continue
        name = vehicle.name or ev_summary.name
        if vehicle.vehicle_features.charging:
            entities.append(SveaSolarEvChargingSwitch(coordinator, ev_summary.id, name))
        if vehicle.vehicle_features.smart_charging:
            entities.append(
                SveaSolarEvSmartChargingSwitch(coordinator, ev_summary.id, name)
            )

    for location in coordinator.data.my_system.locations:
        for hp_summary in location.heat_pumps:
            hp = coordinator.data.heat_pumps.get(hp_summary.id)
            name = hp.name if hp is not None and hp.name else hp_summary.name
            entities.append(
                SveaSolarHeatPumpSpotPriceSwitch(
                    coordinator=coordinator,
                    heat_pump_id=hp_summary.id,
                    location_id=location.id,
                    name=name,
                    manufacturer=hp.manufacturer if hp is not None else None,
                    model=hp.model if hp is not None else None,
                )
            )

    async_add_entities(entities)


class SveaSolarEvChargingSwitch(
    SveaSolarEntity[SveaSolarFastCoordinator], SwitchEntity
):
    """Switch to start or stop electric vehicle charging."""

    def __init__(
        self,
        coordinator: SveaSolarFastCoordinator,
        vehicle_id: str,
        name: str,
    ) -> None:
        """Initialize the EV charging switch."""
        super().__init__(
            coordinator=coordinator,
            device_scope="ev",
            asset_id=vehicle_id,
            description=EV_CHARGING_DESCRIPTION,
            device_info=ev_device_info(vehicle_id, name),
        )

    @property
    def available(self) -> bool:
        """Return if the entity is available."""
        return super().available and self._asset_id in self.coordinator.data.vehicles

    @property
    def is_on(self) -> bool | None:
        """Return true if the EV is currently charging or starting charge."""
        vehicle = self.coordinator.data.vehicles.get(self._asset_id)
        if vehicle is None:
            return None
        return vehicle.vehicle_status.charging_status in _ACTIVE_CHARGING_STATUSES

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Start EV charging."""
        try:
            updated = await self.coordinator.api.async_start_ev_charging(self._asset_id)
        except (SveaSolarError, ClientError) as err:
            raise HomeAssistantError(
                f"Failed to start charging for EV {self._asset_id}: {err}"
            ) from err
        self.coordinator.update_vehicle(updated)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Stop EV charging."""
        try:
            updated = await self.coordinator.api.async_stop_ev_charging(self._asset_id)
        except (SveaSolarError, ClientError) as err:
            raise HomeAssistantError(
                f"Failed to stop charging for EV {self._asset_id}: {err}"
            ) from err
        self.coordinator.update_vehicle(updated)


class SveaSolarEvSmartChargingSwitch(
    SveaSolarEntity[SveaSolarFastCoordinator], SwitchEntity
):
    """Switch to enable or disable EV smart charging."""

    def __init__(
        self,
        coordinator: SveaSolarFastCoordinator,
        vehicle_id: str,
        name: str,
    ) -> None:
        """Initialize the EV smart charging switch."""
        super().__init__(
            coordinator=coordinator,
            device_scope="ev",
            asset_id=vehicle_id,
            description=EV_SMART_CHARGING_DESCRIPTION,
            device_info=ev_device_info(vehicle_id, name),
        )

    @property
    def available(self) -> bool:
        """Return if the entity is available."""
        return super().available and self._asset_id in self.coordinator.data.vehicles

    @property
    def is_on(self) -> bool | None:
        """Return true if smart charging is active or overridden."""
        vehicle = self.coordinator.data.vehicles.get(self._asset_id)
        if vehicle is None or vehicle.smart_charging_status is None:
            return None
        return (
            vehicle.smart_charging_status.smart_charging_status
            in _SMART_CHARGING_ON_STATES
        )

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Enable EV smart charging."""
        await self._async_set_smart_charging(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Disable EV smart charging."""
        await self._async_set_smart_charging(False)

    async def _async_set_smart_charging(self, enabled: bool) -> None:
        vehicle = self.coordinator.data.vehicles.get(self._asset_id)
        smart = vehicle.smart_charging_status if vehicle is not None else None
        protective_limit = (
            smart.protective_charge_limit
            if smart is not None and smart.protective_charge_limit is not None
            else _DEFAULT_PROTECTIVE_CHARGE_LIMIT
        )
        daily_deadline = (
            smart.daily_deadline
            if smart is not None and smart.daily_deadline
            else _DEFAULT_DAILY_DEADLINE
        )
        try:
            updated = await self.coordinator.api.async_update_ev_smart_charging_policy(
                self._asset_id,
                smart_charging_enabled=enabled,
                protective_battery_level=protective_limit,
                daily_deadline=daily_deadline,
                daily_deadline_datetime=next_deadline_datetime(daily_deadline),
            )
        except (SveaSolarError, ClientError) as err:
            raise HomeAssistantError(
                f"Failed to update smart charging for EV {self._asset_id}: {err}"
            ) from err
        self.coordinator.update_vehicle(updated)


class SveaSolarHeatPumpSpotPriceSwitch(
    SveaSolarEntity[SveaSolarFastCoordinator], SwitchEntity
):
    """Switch to enable or disable spot-price control on a heat pump."""

    def __init__(
        self,
        coordinator: SveaSolarFastCoordinator,
        heat_pump_id: str,
        location_id: str,
        name: str,
        *,
        manufacturer: str | None = None,
        model: str | None = None,
    ) -> None:
        """Initialize the heat pump spot-price control switch."""
        super().__init__(
            coordinator=coordinator,
            device_scope="heat_pump",
            asset_id=heat_pump_id,
            description=HEAT_PUMP_SPOT_PRICE_CONTROL_DESCRIPTION,
            device_info=heat_pump_device_info(
                heat_pump_id,
                location_id,
                name,
                manufacturer=manufacturer,
                model=model,
            ),
        )

    @property
    def available(self) -> bool:
        """Return if the entity is available."""
        return super().available and self._asset_id in self.coordinator.data.heat_pumps

    @property
    def is_on(self) -> bool | None:
        """Return true if spot-price control is enabled."""
        hp = self.coordinator.data.heat_pumps.get(self._asset_id)
        if hp is None:
            return None
        return hp.control_on_spot_price

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Enable heat pump spot-price control."""
        await self._async_set_spot_price_control(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Disable heat pump spot-price control."""
        await self._async_set_spot_price_control(False)

    async def _async_set_spot_price_control(self, enabled: bool) -> None:
        hp = self.coordinator.data.heat_pumps.get(self._asset_id)
        factor_index = (
            hp.spot_price_factor_index
            if hp is not None and hp.spot_price_factor_index is not None
            else _DEFAULT_SPOT_PRICE_FACTOR_INDEX
        )
        try:
            updated = await self.coordinator.api.async_set_heat_pump_control_settings(
                self._asset_id,
                control_on_spot_price=enabled,
                spot_price_factor_index=factor_index,
            )
        except (SveaSolarError, ClientError) as err:
            raise HomeAssistantError(
                f"Failed to update spot price control for heat pump {self._asset_id}: {err}"
            ) from err
        self.coordinator.update_heat_pump(updated)
