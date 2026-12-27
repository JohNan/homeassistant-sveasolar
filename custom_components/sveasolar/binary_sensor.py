"""Binary sensor platform for Svea Solar."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import SveaSolarConfigEntry
from .coordinator import SveaSolarFastCoordinator, SveaSolarFastData
from .entity import (
    SveaSolarEntity,
    battery_device_info,
    ev_charger_device_info,
    ev_device_info,
    heat_pump_device_info,
)


def _always_available(_data: object, _asset_id: str) -> bool:
    """Default availability predicate."""
    return True


@dataclass(frozen=True, kw_only=True)
class SveaSolarBinarySensorEntityDescription(BinarySensorEntityDescription):
    """Describe a Svea Solar binary sensor entity."""

    available_fn: Callable[[SveaSolarFastData, str], bool] = _always_available
    value_fn: Callable[[SveaSolarFastData, str], bool | None]


def _has_battery(data: SveaSolarFastData, bat_id: str) -> bool:
    return bat_id in data.batteries


def _has_vehicle(data: SveaSolarFastData, ev_id: str) -> bool:
    return ev_id in data.vehicles


def _has_vehicle_summary(data: SveaSolarFastData, ev_id: str) -> bool:
    return any(ev.id == ev_id for ev in data.my_system.electric_vehicles)


def _has_charger_summary(data: SveaSolarFastData, charger_id: str) -> bool:
    return charger_id in data.ev_charger_summaries


def _has_charger_details(data: SveaSolarFastData, charger_id: str) -> bool:
    return charger_id in data.ev_chargers


def _has_heat_pump(data: SveaSolarFastData, hp_id: str) -> bool:
    return hp_id in data.heat_pumps


BATTERY_BINARY_SENSORS: tuple[SveaSolarBinarySensorEntityDescription, ...] = (
    SveaSolarBinarySensorEntityDescription(
        key="battery_fault",
        translation_key="battery_fault",
        device_class=BinarySensorDeviceClass.PROBLEM,
        available_fn=_has_battery,
        value_fn=lambda data, bat_id: data.batteries[bat_id].has_fault,
    ),
    SveaSolarBinarySensorEntityDescription(
        key="battery_peak_shaving",
        translation_key="battery_peak_shaving",
        entity_category=EntityCategory.DIAGNOSTIC,
        available_fn=_has_battery,
        value_fn=lambda data, bat_id: data.batteries[bat_id].has_peak_shaving,
    ),
    SveaSolarBinarySensorEntityDescription(
        key="battery_energy_optimization",
        translation_key="battery_energy_optimization",
        available_fn=_has_battery,
        value_fn=lambda data, bat_id: (
            data.batteries[bat_id].is_energy_optimization_mode
        ),
    ),
    SveaSolarBinarySensorEntityDescription(
        key="battery_grid_services",
        translation_key="battery_grid_services",
        available_fn=_has_battery,
        value_fn=lambda data, bat_id: data.batteries[bat_id].is_grid_service_mode,
    ),
)

EV_BINARY_SENSORS: tuple[SveaSolarBinarySensorEntityDescription, ...] = (
    SveaSolarBinarySensorEntityDescription(
        key="ev_smart_charging_active",
        translation_key="ev_smart_charging_active",
        device_class=BinarySensorDeviceClass.BATTERY_CHARGING,
        available_fn=lambda data, ev_id: (
            ev_id in data.vehicles
            and data.vehicles[ev_id].smart_charging_status is not None
        ),
        value_fn=lambda data, ev_id: (
            status.is_charging
            if (status := data.vehicles[ev_id].smart_charging_status) is not None
            else None
        ),
    ),
    SveaSolarBinarySensorEntityDescription(
        key="ev_connected",
        translation_key="ev_connected",
        device_class=BinarySensorDeviceClass.CONNECTIVITY,
        entity_category=EntityCategory.DIAGNOSTIC,
        available_fn=_has_vehicle_summary,
        value_fn=lambda data, ev_id: next(
            (
                ev.is_connected
                for ev in data.my_system.electric_vehicles
                if ev.id == ev_id
            ),
            None,
        ),
    ),
    SveaSolarBinarySensorEntityDescription(
        key="ev_connected_charger",
        translation_key="ev_connected_charger",
        device_class=BinarySensorDeviceClass.PLUG,
        entity_category=EntityCategory.DIAGNOSTIC,
        available_fn=_has_vehicle,
        value_fn=lambda data, ev_id: data.vehicles[ev_id].has_connected_charger,
    ),
    SveaSolarBinarySensorEntityDescription(
        key="ev_intervention_required",
        translation_key="ev_intervention_required",
        device_class=BinarySensorDeviceClass.PROBLEM,
        available_fn=_has_vehicle,
        value_fn=lambda data, ev_id: data.vehicles[ev_id].intervention is not None,
    ),
)

EV_CHARGER_BINARY_SENSORS: tuple[SveaSolarBinarySensorEntityDescription, ...] = (
    SveaSolarBinarySensorEntityDescription(
        key="ev_charger_plugged_in",
        translation_key="ev_charger_plugged_in",
        device_class=BinarySensorDeviceClass.PLUG,
        available_fn=_has_charger_summary,
        value_fn=lambda data, cid: data.ev_charger_summaries[cid].is_plugged_in,
    ),
    SveaSolarBinarySensorEntityDescription(
        key="ev_charger_charging",
        translation_key="ev_charger_charging",
        device_class=BinarySensorDeviceClass.BATTERY_CHARGING,
        available_fn=_has_charger_summary,
        value_fn=lambda data, cid: data.ev_charger_summaries[cid].is_charging,
    ),
    SveaSolarBinarySensorEntityDescription(
        key="ev_charger_reachable",
        translation_key="ev_charger_reachable",
        device_class=BinarySensorDeviceClass.CONNECTIVITY,
        entity_category=EntityCategory.DIAGNOSTIC,
        available_fn=_has_charger_summary,
        value_fn=lambda data, cid: data.ev_charger_summaries[cid].is_reachable,
    ),
    SveaSolarBinarySensorEntityDescription(
        key="ev_charger_intervention_required",
        translation_key="ev_charger_intervention_required",
        device_class=BinarySensorDeviceClass.PROBLEM,
        available_fn=_has_charger_details,
        value_fn=lambda data, cid: data.ev_chargers[cid].intervention is not None,
    ),
)

HEAT_PUMP_BINARY_SENSORS: tuple[SveaSolarBinarySensorEntityDescription, ...] = (
    SveaSolarBinarySensorEntityDescription(
        key="heat_pump_connected",
        translation_key="heat_pump_connected",
        device_class=BinarySensorDeviceClass.CONNECTIVITY,
        entity_category=EntityCategory.DIAGNOSTIC,
        available_fn=_has_heat_pump,
        value_fn=lambda data, hp_id: not data.heat_pumps[hp_id].is_offline,
    ),
)


class SveaSolarBinarySensor(
    SveaSolarEntity[SveaSolarFastCoordinator], BinarySensorEntity
):
    """Representation of a Svea Solar binary sensor."""

    entity_description: SveaSolarBinarySensorEntityDescription

    def __init__(
        self,
        coordinator: SveaSolarFastCoordinator,
        device_scope: str,
        asset_id: str,
        description: SveaSolarBinarySensorEntityDescription,
        device_info: DeviceInfo,
    ) -> None:
        """Initialize the binary sensor."""
        super().__init__(coordinator, device_scope, asset_id, description, device_info)

    @property
    def available(self) -> bool:
        """Return True if the coordinator and underlying asset are available."""
        if not super().available or self.coordinator.data is None:
            return False
        return self.entity_description.available_fn(
            self.coordinator.data, self._asset_id
        )

    @property
    def is_on(self) -> bool | None:
        """Return True if the binary sensor is on."""
        if self.coordinator.data is None or not self.entity_description.available_fn(
            self.coordinator.data, self._asset_id
        ):
            return None
        return self.entity_description.value_fn(self.coordinator.data, self._asset_id)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SveaSolarConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up Svea Solar binary sensors from a config entry."""
    fast = entry.runtime_data.fast_coordinator
    fast_data = fast.data

    entities: list[BinarySensorEntity] = []

    for loc in fast_data.my_system.locations:
        if loc.battery is not None:
            bat = loc.battery
            bat_info = battery_device_info(bat.id, loc.id, bat.name)
            for desc in BATTERY_BINARY_SENSORS:
                entities.append(
                    SveaSolarBinarySensor(fast, "battery", bat.id, desc, bat_info)
                )

        for hp in loc.heat_pumps:
            hp_details = fast_data.heat_pumps.get(hp.id)
            hp_info = heat_pump_device_info(
                hp.id,
                loc.id,
                hp.name,
                manufacturer=hp_details.manufacturer if hp_details else None,
                model=hp_details.model if hp_details else None,
            )
            for desc in HEAT_PUMP_BINARY_SENSORS:
                entities.append(
                    SveaSolarBinarySensor(fast, "heat_pump", hp.id, desc, hp_info)
                )

    for ev in fast_data.my_system.electric_vehicles:
        ev_info = ev_device_info(ev.id, ev.name)
        for desc in EV_BINARY_SENSORS:
            entities.append(SveaSolarBinarySensor(fast, "ev", ev.id, desc, ev_info))

    for charger_id, summary in fast_data.ev_charger_summaries.items():
        charger_info = ev_charger_device_info(
            charger_id, summary.name, summary.location_id
        )
        for desc in EV_CHARGER_BINARY_SENSORS:
            entities.append(
                SveaSolarBinarySensor(
                    fast, "ev_charger", charger_id, desc, charger_info
                )
            )

    async_add_entities(entities)
