"""Climate platform for Svea Solar."""

from __future__ import annotations

from typing import Any

from aiohttp import ClientError
from homeassistant.components.climate import (
    ClimateEntity,
    ClimateEntityDescription,
    ClimateEntityFeature,
    HVACMode,
)
from homeassistant.const import ATTR_TEMPERATURE, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from pysveasolar import SveaSolarError

from . import SveaSolarConfigEntry
from .coordinator import SveaSolarFastCoordinator
from .entity import SveaSolarEntity, heat_pump_device_info

HEAT_PUMP_CLIMATE_DESCRIPTION = ClimateEntityDescription(
    key="heat_pump_climate",
    translation_key="heat_pump_climate",
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SveaSolarConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up Svea Solar climate entities."""
    coordinator = entry.runtime_data.fast_coordinator
    entities: list[SveaSolarHeatPumpClimate] = []

    for location in coordinator.data.my_system.locations:
        for hp_summary in location.heat_pumps:
            hp = coordinator.data.heat_pumps.get(hp_summary.id)
            name = hp.name if hp is not None and hp.name else hp_summary.name
            entities.append(
                SveaSolarHeatPumpClimate(
                    coordinator=coordinator,
                    heat_pump_id=hp_summary.id,
                    location_id=location.id,
                    name=name,
                    manufacturer=hp.manufacturer if hp is not None else None,
                    model=hp.model if hp is not None else None,
                )
            )

    async_add_entities(entities)


class SveaSolarHeatPumpClimate(
    SveaSolarEntity[SveaSolarFastCoordinator], ClimateEntity
):
    """Climate entity representing a Svea Solar heat pump."""

    _attr_supported_features = ClimateEntityFeature.TARGET_TEMPERATURE
    _attr_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_min_temp = 10.0
    _attr_max_temp = 30.0
    _attr_target_temperature_step = 0.5
    _attr_hvac_modes = [HVACMode.HEAT]
    _attr_hvac_mode = HVACMode.HEAT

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
        """Initialize the heat pump climate entity."""
        super().__init__(
            coordinator=coordinator,
            device_scope="heat_pump",
            asset_id=heat_pump_id,
            description=HEAT_PUMP_CLIMATE_DESCRIPTION,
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
    def current_temperature(self) -> float | None:
        """Return the current indoor temperature."""
        hp = self.coordinator.data.heat_pumps.get(self._asset_id)
        return hp.inside_temp if hp is not None else None

    @property
    def target_temperature(self) -> float | None:
        """Return the target indoor temperature."""
        hp = self.coordinator.data.heat_pumps.get(self._asset_id)
        return hp.target_inside_temp if hp is not None else None

    @property
    def current_humidity(self) -> float | None:
        """Return the current indoor humidity."""
        hp = self.coordinator.data.heat_pumps.get(self._asset_id)
        return hp.humidity if hp is not None else None

    async def async_set_temperature(self, **kwargs: Any) -> None:
        """Set a new target indoor temperature."""
        temperature = kwargs.get(ATTR_TEMPERATURE)
        if temperature is None:
            return
        try:
            updated = await self.coordinator.api.async_set_heat_pump_target_temperature(
                self._asset_id,
                float(temperature),
            )
        except (SveaSolarError, ClientError) as err:
            raise HomeAssistantError(
                f"Failed to set target temperature for heat pump {self._asset_id}: {err}"
            ) from err
        self.coordinator.update_heat_pump(updated)
