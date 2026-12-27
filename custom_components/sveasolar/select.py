"""Select platform for Svea Solar."""

from __future__ import annotations

from aiohttp import ClientError
from homeassistant.components.select import SelectEntity, SelectEntityDescription
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from pysveasolar import SveaSolarError

from . import SveaSolarConfigEntry
from .const import BATTERY_MODE_TO_OPTION, OPTION_TO_BATTERY_MODE
from .coordinator import SveaSolarFastCoordinator
from .entity import SveaSolarEntity, battery_device_info

BATTERY_MODE_DESCRIPTION = SelectEntityDescription(
    key="battery_mode",
    translation_key="battery_mode",
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SveaSolarConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up Svea Solar select entities."""
    coordinator = entry.runtime_data.fast_coordinator
    entities: list[SveaSolarBatteryModeSelect] = []

    for location in coordinator.data.my_system.locations:
        if location.battery is None:
            continue
        battery_id = location.battery.id
        battery = coordinator.data.batteries.get(battery_id)
        name = (
            battery.name
            if battery is not None and battery.name
            else location.battery.name
        )
        entities.append(
            SveaSolarBatteryModeSelect(
                coordinator=coordinator,
                battery_id=battery_id,
                location_id=location.id,
                name=name,
            )
        )

    async_add_entities(entities)


class SveaSolarBatteryModeSelect(
    SveaSolarEntity[SveaSolarFastCoordinator], SelectEntity
):
    """Select entity to control Svea Solar battery operating mode."""

    _attr_options = list(BATTERY_MODE_TO_OPTION.values())

    def __init__(
        self,
        coordinator: SveaSolarFastCoordinator,
        battery_id: str,
        location_id: str,
        name: str,
    ) -> None:
        """Initialize the battery mode select entity."""
        super().__init__(
            coordinator=coordinator,
            device_scope="battery",
            asset_id=battery_id,
            description=BATTERY_MODE_DESCRIPTION,
            device_info=battery_device_info(battery_id, location_id, name),
        )

    @property
    def available(self) -> bool:
        """Return if the entity is available."""
        return super().available and self._asset_id in self.coordinator.data.batteries

    @property
    def current_option(self) -> str | None:
        """Return the active battery mode option."""
        battery = self.coordinator.data.batteries.get(self._asset_id)
        if battery is None:
            return None
        return BATTERY_MODE_TO_OPTION.get(battery.modes.active_mode.value)

    async def async_select_option(self, option: str) -> None:
        """Set the battery operating mode."""
        mode = OPTION_TO_BATTERY_MODE.get(option)
        if mode is None:
            raise HomeAssistantError(f"Invalid battery mode option: {option}")
        try:
            await self.coordinator.api.async_set_battery_mode(self._asset_id, mode)
            await self.coordinator.async_refresh_battery(self._asset_id)
        except (SveaSolarError, ClientError) as err:
            raise HomeAssistantError(
                f"Failed to set battery mode to {option}: {err}"
            ) from err
