"""Number platform for Svea Solar."""

from __future__ import annotations

from aiohttp import ClientError
from homeassistant.components.number import (
    NumberEntity,
    NumberEntityDescription,
    NumberMode,
)
from homeassistant.const import PERCENTAGE, EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from pysveasolar import EvSmartChargingState, SveaSolarError

from . import SveaSolarConfigEntry
from .coordinator import SveaSolarFastCoordinator
from .entity import (
    SveaSolarEntity,
    ev_device_info,
    heat_pump_device_info,
    next_deadline_datetime,
)

_SMART_CHARGING_ON_STATES = frozenset(
    {
        EvSmartChargingState.ACTIVE,
        EvSmartChargingState.OVERRIDDEN,
    }
)
_DEFAULT_DAILY_DEADLINE = "07:00"

EV_PROTECTIVE_CHARGE_LIMIT_DESCRIPTION = NumberEntityDescription(
    key="ev_protective_charge_limit",
    translation_key="ev_protective_charge_limit",
    native_min_value=0,
    native_max_value=100,
    native_step=5,
    native_unit_of_measurement=PERCENTAGE,
    entity_category=EntityCategory.CONFIG,
)
HEAT_PUMP_SPOT_PRICE_FACTOR_DESCRIPTION = NumberEntityDescription(
    key="heat_pump_spot_price_factor",
    translation_key="heat_pump_spot_price_factor",
    native_min_value=1,
    native_max_value=10,
    native_step=1,
    entity_category=EntityCategory.CONFIG,
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SveaSolarConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up Svea Solar number entities."""
    coordinator = entry.runtime_data.fast_coordinator
    entities: list[NumberEntity] = []

    for ev_summary in coordinator.data.my_system.electric_vehicles:
        vehicle = coordinator.data.vehicles.get(ev_summary.id)
        if vehicle is not None and vehicle.vehicle_features.smart_charging:
            entities.append(
                SveaSolarEvProtectiveChargeLimitNumber(
                    coordinator=coordinator,
                    vehicle_id=ev_summary.id,
                    name=vehicle.name or ev_summary.name,
                )
            )

    for location in coordinator.data.my_system.locations:
        for hp_summary in location.heat_pumps:
            hp = coordinator.data.heat_pumps.get(hp_summary.id)
            name = hp.name if hp is not None and hp.name else hp_summary.name
            entities.append(
                SveaSolarHeatPumpSpotPriceFactorNumber(
                    coordinator=coordinator,
                    heat_pump_id=hp_summary.id,
                    location_id=location.id,
                    name=name,
                    manufacturer=hp.manufacturer if hp is not None else None,
                    model=hp.model if hp is not None else None,
                )
            )

    async_add_entities(entities)


class SveaSolarEvProtectiveChargeLimitNumber(
    SveaSolarEntity[SveaSolarFastCoordinator], NumberEntity
):
    """Number entity for EV smart charging protective battery limit."""

    _attr_mode = NumberMode.SLIDER

    def __init__(
        self,
        coordinator: SveaSolarFastCoordinator,
        vehicle_id: str,
        name: str,
    ) -> None:
        """Initialize the EV protective charge limit entity."""
        super().__init__(
            coordinator=coordinator,
            device_scope="ev",
            asset_id=vehicle_id,
            description=EV_PROTECTIVE_CHARGE_LIMIT_DESCRIPTION,
            device_info=ev_device_info(vehicle_id, name),
        )

    @property
    def available(self) -> bool:
        """Return if the entity is available."""
        return super().available and self._asset_id in self.coordinator.data.vehicles

    @property
    def native_value(self) -> float | None:
        """Return the current protective charge limit."""
        vehicle = self.coordinator.data.vehicles.get(self._asset_id)
        if vehicle is None or vehicle.smart_charging_status is None:
            return None
        return vehicle.smart_charging_status.protective_charge_limit

    async def async_set_native_value(self, value: float) -> None:
        """Update the protective charge limit while preserving other policy fields."""
        vehicle = self.coordinator.data.vehicles.get(self._asset_id)
        smart = vehicle.smart_charging_status if vehicle is not None else None
        smart_charging_enabled = (
            smart is not None
            and smart.smart_charging_status in _SMART_CHARGING_ON_STATES
        )
        daily_deadline = (
            smart.daily_deadline
            if smart is not None and smart.daily_deadline
            else _DEFAULT_DAILY_DEADLINE
        )
        try:
            updated = await self.coordinator.api.async_update_ev_smart_charging_policy(
                self._asset_id,
                smart_charging_enabled=smart_charging_enabled,
                protective_battery_level=value,
                daily_deadline=daily_deadline,
                daily_deadline_datetime=next_deadline_datetime(daily_deadline),
            )
        except (SveaSolarError, ClientError) as err:
            raise HomeAssistantError(
                f"Failed to set protective charge limit for EV {self._asset_id}: {err}"
            ) from err
        self.coordinator.update_vehicle(updated)


class SveaSolarHeatPumpSpotPriceFactorNumber(
    SveaSolarEntity[SveaSolarFastCoordinator], NumberEntity
):
    """Number entity for heat pump spot-price factor index."""

    _attr_mode = NumberMode.SLIDER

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
        """Initialize the heat pump spot-price factor entity."""
        super().__init__(
            coordinator=coordinator,
            device_scope="heat_pump",
            asset_id=heat_pump_id,
            description=HEAT_PUMP_SPOT_PRICE_FACTOR_DESCRIPTION,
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
    def native_value(self) -> float | None:
        """Return the current spot-price factor index."""
        hp = self.coordinator.data.heat_pumps.get(self._asset_id)
        if hp is None:
            return None
        return hp.spot_price_factor_index

    async def async_set_native_value(self, value: float) -> None:
        """Update the spot-price factor index while preserving spot-price toggle."""
        hp = self.coordinator.data.heat_pumps.get(self._asset_id)
        if hp is None:
            raise HomeAssistantError(f"Heat pump {self._asset_id} is unavailable")
        try:
            updated = await self.coordinator.api.async_set_heat_pump_control_settings(
                self._asset_id,
                control_on_spot_price=hp.control_on_spot_price,
                spot_price_factor_index=value,
            )
        except (SveaSolarError, ClientError) as err:
            raise HomeAssistantError(
                f"Failed to set spot price factor for heat pump {self._asset_id}: {err}"
            ) from err
        self.coordinator.update_heat_pump(updated)
