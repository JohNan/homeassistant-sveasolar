"""Sensor platform for Svea Solar."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    PERCENTAGE,
    EntityCategory,
    UnitOfEnergy,
    UnitOfLength,
    UnitOfPower,
    UnitOfTemperature,
    UnitOfTime,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.typing import StateType
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util
from pysveasolar import (
    BatteryForecast,
    BatteryForecastItem,
    BatteryStatusIcon,
    EvChargerStatus,
    EvChargingStatus,
    EvReliabilityLevel,
    EvSmartChargingState,
    EvSmartChargingWarning,
    GridAreaCode,
    HeatPumpStatus,
    PowerFlowNodeType,
    PowerFlowStatusType,
    SpotPrices,
    SpotPriceStatus,
)

from . import SveaSolarConfigEntry
from .coordinator import SveaSolarFastData, SveaSolarSlowData
from .entity import (
    SveaSolarEntity,
    battery_device_info,
    ev_charger_device_info,
    ev_device_info,
    heat_pump_device_info,
    location_device_info,
    solar_device_info,
    to_snake_case,
)

POWER_FLOW_STATUS_OPTIONS = [to_snake_case(m.value) for m in PowerFlowStatusType]
SPOT_PRICE_STATUS_OPTIONS = [to_snake_case(m.value) for m in SpotPriceStatus]
GRID_AREA_OPTIONS = [to_snake_case(m.value) for m in GridAreaCode]
BATTERY_STATUS_OPTIONS = [to_snake_case(m.value) for m in BatteryStatusIcon]
EV_CHARGING_STATUS_OPTIONS = [to_snake_case(m.value) for m in EvChargingStatus]
EV_SMART_CHARGING_STATE_OPTIONS = [to_snake_case(m.value) for m in EvSmartChargingState]
EV_SMART_CHARGING_WARNING_OPTIONS = [
    to_snake_case(m.value) for m in EvSmartChargingWarning
]
EV_RELIABILITY_LEVEL_OPTIONS = [to_snake_case(m.value) for m in EvReliabilityLevel]
EV_CHARGER_STATUS_OPTIONS = [to_snake_case(m.value) for m in EvChargerStatus]
HEAT_PUMP_STATUS_OPTIONS = [to_snake_case(m.value) for m in HeatPumpStatus]

_BATTERY_STATUS_OPTIONS_SET = frozenset(BATTERY_STATUS_OPTIONS)
_EV_CHARGER_STATUS_OPTIONS_SET = frozenset(EV_CHARGER_STATUS_OPTIONS)


def _format_local_iso(value: str | None) -> str | None:
    """Parse an ISO timestamp and format it in local time."""
    if not value:
        return None
    parsed = dt_util.parse_datetime(value)
    if parsed is None:
        return value
    return dt_util.as_local(parsed).isoformat()


def _parse_aware_datetime(value: str | None) -> datetime | None:
    """Parse an ISO timestamp into a timezone-aware datetime."""
    if not value:
        return None
    parsed = dt_util.parse_datetime(value)
    if parsed is None:
        return None
    if parsed.tzinfo is None:
        return dt_util.as_local(parsed)
    return parsed


def _convert_spot_price(value: float | None, unit: str) -> float | None:
    """Convert spot price from öre/kWh to SEK/kWh when applicable."""
    if value is None:
        return None
    if unit.lower().startswith("öre"):
        return round(value / 100.0, 4)
    return round(value, 4)


def _spot_price_unit(unit: str) -> str:
    """Return normalized unit matching converted spot price values."""
    if unit.lower().startswith("öre"):
        return "SEK/kWh"
    return unit


def _spot_price_attrs(spot_prices: SpotPrices) -> dict[str, Any]:
    """Build extra state attributes for the spot price sensor."""
    unit = spot_prices.unit
    today = spot_prices.today
    tomorrow = spot_prices.tomorrow

    today_raw = (
        [
            {
                "time": _format_local_iso(point.time),
                "price": _convert_spot_price(point.value, unit),
                "status": to_snake_case(point.status.value),
            }
            for point in today.data
        ]
        if today is not None
        else []
    )
    tomorrow_raw = (
        [
            {
                "time": _format_local_iso(point.time),
                "price": _convert_spot_price(point.value, unit),
                "status": to_snake_case(point.status.value),
            }
            for point in tomorrow.data
        ]
        if tomorrow is not None
        else None
    )

    return {
        "last_update": _format_local_iso(spot_prices.time),
        "unit": _spot_price_unit(unit),
        "today_average": (
            _convert_spot_price(today.average, unit) if today is not None else None
        ),
        "today_lowest_at": (
            _format_local_iso(today.lowest_at) if today is not None else None
        ),
        "today_highest_at": (
            _format_local_iso(today.highest_at) if today is not None else None
        ),
        "today_raw": today_raw,
        "tomorrow_average": (
            _convert_spot_price(tomorrow.average, unit)
            if tomorrow is not None
            else None
        ),
        "tomorrow_lowest_at": (
            _format_local_iso(tomorrow.lowest_at) if tomorrow is not None else None
        ),
        "tomorrow_highest_at": (
            _format_local_iso(tomorrow.highest_at) if tomorrow is not None else None
        ),
        "tomorrow_raw": tomorrow_raw,
        "tomorrow_valid": bool(tomorrow is not None and tomorrow.data),
    }


def _active_forecast_item(forecast: BatteryForecast) -> BatteryForecastItem | None:
    """Return the active forecast item, or the first item if none is active."""
    for item in forecast.items:
        if item.active:
            return item
    return forecast.items[0] if forecast.items else None


def _battery_soc_value(data: SveaSolarFastData, bat_id: str) -> float | None:
    """Return battery SoC, preferring live badge fill when available."""
    badge = data.badges.get(bat_id)
    if badge is not None and badge.fill is not None:
        return round(badge.fill * 100.0, 1)
    battery = data.batteries.get(bat_id)
    return battery.charge if battery is not None else None


def _battery_status_available(data: SveaSolarFastData, bat_id: str) -> bool:
    """Return True if battery status is available from badge or details."""
    badge = data.badges.get(bat_id)
    if (
        badge is not None
        and badge.status
        and to_snake_case(badge.status) in _BATTERY_STATUS_OPTIONS_SET
    ):
        return True
    return bat_id in data.batteries


def _battery_status_value(data: SveaSolarFastData, bat_id: str) -> str | None:
    """Return battery status, preferring valid badge status over badge icon."""
    badge = data.badges.get(bat_id)
    if badge is not None and badge.status:
        normalized = to_snake_case(badge.status)
        if normalized in _BATTERY_STATUS_OPTIONS_SET:
            return normalized
    battery = data.batteries.get(bat_id)
    if battery is not None and battery.status.badge is not None:
        return to_snake_case(battery.status.badge.icon.value)
    return None


def _ev_charger_status_value(data: SveaSolarFastData, charger_id: str) -> str | None:
    """Return EV charger status, preferring details over summary."""
    details = data.ev_chargers.get(charger_id)
    if details is not None:
        return to_snake_case(details.status.value)
    summary = data.ev_charger_summaries.get(charger_id)
    if summary is not None and summary.status:
        normalized = to_snake_case(summary.status)
        if normalized in _EV_CHARGER_STATUS_OPTIONS_SET:
            return normalized
    return None


def _peak_fee_attrs(data: SveaSolarSlowData, loc_id: str) -> dict[str, Any]:
    """Build extra state attributes for the peak fee sensor."""
    pf = data.peak_fees[loc_id]
    return {
        "root_month": pf.root_month,
        "grid_owner_name": pf.grid_owner_name,
        "data_up_to_utc": pf.data_up_to_utc,
        "previous_peak_fee": (
            {
                "root_month": pf.previous.root_month,
                "peak_fee": pf.previous.peak_fee,
                "currency": pf.previous.currency,
            }
            if pf.previous is not None
            else None
        ),
        "peaks": [
            {
                "start_time_utc": peak.start_time_utc,
                "kwh": peak.kwh,
                "adjusted_kwh": peak.adjusted_kwh,
                "discount_percent": peak.discount_percent,
            }
            for peak in pf.peaks
        ],
        "message": pf.message,
    }


def _solar_asset_attrs(data: SveaSolarFastData, solar_id: str) -> dict[str, Any]:
    """Build extra state attributes for installed peak power sensor."""
    asset = data.solar_assets[solar_id]
    return {
        "inverters": [
            {"brand": inv.brand, "description": inv.description}
            for inv in asset.inverters
        ],
        "panels": [
            {"count": panel.count, "description": panel.description}
            for panel in asset.panels
        ],
        "status": asset.status,
        "has_storage": asset.has_storage,
        "active": asset.active,
    }


def _battery_forecast_attrs(data: SveaSolarFastData, bat_id: str) -> dict[str, Any]:
    """Build extra state attributes for the battery forecast action sensor."""
    forecast = data.battery_forecasts[bat_id]
    active = _active_forecast_item(forecast)
    return {
        "sub": active.label.sub if active is not None else None,
        "icon": to_snake_case(active.icon.value) if active is not None else None,
        "start_time": active.start_time if active is not None else None,
        "end_time": active.end_time if active is not None else None,
        "items": [
            {
                "active": item.active,
                "icon": to_snake_case(item.icon.value),
                "start_time": item.start_time,
                "end_time": item.end_time,
                "main": item.label.main,
                "sub": item.label.sub,
            }
            for item in forecast.items
        ],
    }


def _latest_invoice_attrs(data: SveaSolarSlowData, _loc_id: str) -> dict[str, Any]:
    """Build extra state attributes for the latest invoice cost sensor."""
    invoice = data.invoices[0]
    return {
        "status": to_snake_case(invoice.status.value),
        "sent_date": invoice.sent_date,
        "due_date": invoice.due_date,
        "paid_date": invoice.paid_date,
        "url": invoice.url,
    }


def _ev_session_estimated_finish(
    data: SveaSolarFastData, ev_id: str
) -> datetime | None:
    """Return timezone-aware estimated finish datetime for active EV session."""
    session = data.vehicles[ev_id].current_session
    if session is None or session.schedule is None:
        return None
    return _parse_aware_datetime(session.schedule.estimated_to_finish_at)


def _always_available(_data: object, _asset_id: str) -> bool:
    """Default availability predicate."""
    return True


@dataclass(frozen=True, kw_only=True)
class SveaSolarSensorEntityDescription[DataT](SensorEntityDescription):
    """Describe a Svea Solar sensor entity."""

    available_fn: Callable[[DataT, str], bool] = _always_available
    value_fn: Callable[[DataT, str], StateType | datetime]
    attrs_fn: Callable[[DataT, str], Mapping[str, Any] | None] | None = None


def _has_power_flow(data: SveaSolarFastData, loc_id: str) -> bool:
    return loc_id in data.power_flows


def _has_spot_prices(data: SveaSolarSlowData, loc_id: str) -> bool:
    entry = data.spot_prices.get(loc_id)
    return entry is not None and entry.spot_prices is not None


def _has_battery(data: SveaSolarFastData, bat_id: str) -> bool:
    return bat_id in data.batteries


def _has_vehicle(data: SveaSolarFastData, ev_id: str) -> bool:
    return ev_id in data.vehicles


def _has_charger_summary(data: SveaSolarFastData, charger_id: str) -> bool:
    return charger_id in data.ev_charger_summaries


def _has_heat_pump(data: SveaSolarFastData, hp_id: str) -> bool:
    return hp_id in data.heat_pumps


LOCATION_FAST_SENSORS: tuple[
    SveaSolarSensorEntityDescription[SveaSolarFastData], ...
] = (
    SveaSolarSensorEntityDescription(
        key="power_from_solar",
        translation_key="power_from_solar",
        device_class=SensorDeviceClass.POWER,
        native_unit_of_measurement=UnitOfPower.KILO_WATT,
        state_class=SensorStateClass.MEASUREMENT,
        available_fn=_has_power_flow,
        value_fn=lambda data, loc_id: data.power_flows[loc_id].power_flow.source_value(
            PowerFlowNodeType.SOLAR
        ),
    ),
    SveaSolarSensorEntityDescription(
        key="power_from_battery",
        translation_key="power_from_battery",
        device_class=SensorDeviceClass.POWER,
        native_unit_of_measurement=UnitOfPower.KILO_WATT,
        state_class=SensorStateClass.MEASUREMENT,
        available_fn=_has_power_flow,
        value_fn=lambda data, loc_id: data.power_flows[loc_id].power_flow.source_value(
            PowerFlowNodeType.BATTERY
        ),
    ),
    SveaSolarSensorEntityDescription(
        key="power_from_grid",
        translation_key="power_from_grid",
        device_class=SensorDeviceClass.POWER,
        native_unit_of_measurement=UnitOfPower.KILO_WATT,
        state_class=SensorStateClass.MEASUREMENT,
        available_fn=_has_power_flow,
        value_fn=lambda data, loc_id: data.power_flows[loc_id].power_flow.source_value(
            PowerFlowNodeType.GRID
        ),
    ),
    SveaSolarSensorEntityDescription(
        key="power_to_home",
        translation_key="power_to_home",
        device_class=SensorDeviceClass.POWER,
        native_unit_of_measurement=UnitOfPower.KILO_WATT,
        state_class=SensorStateClass.MEASUREMENT,
        available_fn=_has_power_flow,
        value_fn=lambda data, loc_id: data.power_flows[
            loc_id
        ].power_flow.destination_value(PowerFlowNodeType.HOME),
    ),
    SveaSolarSensorEntityDescription(
        key="power_to_battery",
        translation_key="power_to_battery",
        device_class=SensorDeviceClass.POWER,
        native_unit_of_measurement=UnitOfPower.KILO_WATT,
        state_class=SensorStateClass.MEASUREMENT,
        available_fn=_has_power_flow,
        value_fn=lambda data, loc_id: data.power_flows[
            loc_id
        ].power_flow.destination_value(PowerFlowNodeType.BATTERY),
    ),
    SveaSolarSensorEntityDescription(
        key="power_to_grid",
        translation_key="power_to_grid",
        device_class=SensorDeviceClass.POWER,
        native_unit_of_measurement=UnitOfPower.KILO_WATT,
        state_class=SensorStateClass.MEASUREMENT,
        available_fn=_has_power_flow,
        value_fn=lambda data, loc_id: data.power_flows[
            loc_id
        ].power_flow.destination_value(PowerFlowNodeType.GRID),
    ),
    SveaSolarSensorEntityDescription(
        key="power_to_ev",
        translation_key="power_to_ev",
        device_class=SensorDeviceClass.POWER,
        native_unit_of_measurement=UnitOfPower.KILO_WATT,
        state_class=SensorStateClass.MEASUREMENT,
        available_fn=_has_power_flow,
        value_fn=lambda data, loc_id: data.power_flows[
            loc_id
        ].power_flow.destination_value(PowerFlowNodeType.EV),
    ),
    SveaSolarSensorEntityDescription(
        key="power_flow_status",
        translation_key="power_flow_status",
        device_class=SensorDeviceClass.ENUM,
        options=POWER_FLOW_STATUS_OPTIONS,
        available_fn=_has_power_flow,
        value_fn=lambda data, loc_id: (
            to_snake_case(status.type.value)
            if (status := data.power_flows[loc_id].status) is not None
            else None
        ),
    ),
    SveaSolarSensorEntityDescription(
        key="outside_temperature",
        translation_key="outside_temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
        available_fn=_has_power_flow,
        value_fn=lambda data, loc_id: (
            weather.temperature
            if (weather := data.power_flows[loc_id].weather) is not None
            else None
        ),
    ),
)

GRID_AREA_SENSOR = SveaSolarSensorEntityDescription[SveaSolarFastData](
    key="grid_area",
    translation_key="grid_area",
    device_class=SensorDeviceClass.ENUM,
    entity_category=EntityCategory.DIAGNOSTIC,
    options=GRID_AREA_OPTIONS,
    available_fn=lambda data, loc_id: loc_id in data.locations_info,
    value_fn=lambda data, loc_id: to_snake_case(
        data.locations_info[loc_id].metadata.grid_area_code.value
    ),
)

LOCATION_SLOW_SENSORS: tuple[
    SveaSolarSensorEntityDescription[SveaSolarSlowData], ...
] = (
    SveaSolarSensorEntityDescription(
        key="spot_price",
        translation_key="spot_price",
        native_unit_of_measurement="SEK/kWh",
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=2,
        available_fn=_has_spot_prices,
        value_fn=lambda data, loc_id: (
            _convert_spot_price(sp.value, sp.unit)
            if (sp := data.spot_prices[loc_id].spot_prices) is not None
            else None
        ),
        attrs_fn=lambda data, loc_id: (
            _spot_price_attrs(sp)
            if (sp := data.spot_prices[loc_id].spot_prices) is not None
            else None
        ),
    ),
    SveaSolarSensorEntityDescription(
        key="spot_price_status",
        translation_key="spot_price_status",
        device_class=SensorDeviceClass.ENUM,
        options=SPOT_PRICE_STATUS_OPTIONS,
        available_fn=_has_spot_prices,
        value_fn=lambda data, loc_id: (
            to_snake_case(sp.status.value)
            if (sp := data.spot_prices[loc_id].spot_prices) is not None
            else None
        ),
    ),
)

PEAK_FEE_AVERAGE_SENSOR = SveaSolarSensorEntityDescription[SveaSolarSlowData](
    key="peak_fee_average",
    translation_key="peak_fee_average",
    native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
    state_class=SensorStateClass.MEASUREMENT,
    available_fn=lambda data, loc_id: loc_id in data.peak_fees,
    value_fn=lambda data, loc_id: data.peak_fees[loc_id].average_peak_kwh,
)


def _peak_fee_sensor(
    currency: str,
) -> SveaSolarSensorEntityDescription[SveaSolarSlowData]:
    """Create a peak fee monetary sensor description with the location currency."""
    return SveaSolarSensorEntityDescription(
        key="peak_fee",
        translation_key="peak_fee",
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement=currency or "SEK",
        state_class=SensorStateClass.TOTAL,
        available_fn=lambda data, loc_id: loc_id in data.peak_fees,
        value_fn=lambda data, loc_id: data.peak_fees[loc_id].peak_fee,
        attrs_fn=_peak_fee_attrs,
    )


ECONOMY_SAVINGS_SENSORS: tuple[
    SveaSolarSensorEntityDescription[SveaSolarSlowData], ...
] = (
    SveaSolarSensorEntityDescription(
        key="economy_savings_year",
        translation_key="economy_savings_year",
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement="SEK",
        state_class=SensorStateClass.TOTAL,
        available_fn=lambda data, loc_id: (
            data.economy is not None
            and data.economy.location_savings(loc_id) is not None
        ),
        value_fn=lambda data, loc_id: (
            amt.year
            if data.economy is not None
            and (amt := data.economy.location_savings(loc_id)) is not None
            else None
        ),
    ),
    SveaSolarSensorEntityDescription(
        key="economy_savings_week",
        translation_key="economy_savings_week",
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement="SEK",
        state_class=SensorStateClass.TOTAL,
        available_fn=lambda data, loc_id: (
            data.economy is not None
            and data.economy.location_savings(loc_id) is not None
        ),
        value_fn=lambda data, loc_id: (
            amt.week
            if data.economy is not None
            and (amt := data.economy.location_savings(loc_id)) is not None
            else None
        ),
    ),
)

ECONOMY_EARNINGS_SENSORS: tuple[
    SveaSolarSensorEntityDescription[SveaSolarSlowData], ...
] = (
    SveaSolarSensorEntityDescription(
        key="economy_earnings_year",
        translation_key="economy_earnings_year",
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement="SEK",
        state_class=SensorStateClass.TOTAL,
        available_fn=lambda data, loc_id: (
            data.economy is not None
            and data.economy.location_earnings(loc_id) is not None
        ),
        value_fn=lambda data, loc_id: (
            amt.year
            if data.economy is not None
            and (amt := data.economy.location_earnings(loc_id)) is not None
            else None
        ),
    ),
    SveaSolarSensorEntityDescription(
        key="economy_earnings_week",
        translation_key="economy_earnings_week",
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement="SEK",
        state_class=SensorStateClass.TOTAL,
        available_fn=lambda data, loc_id: (
            data.economy is not None
            and data.economy.location_earnings(loc_id) is not None
        ),
        value_fn=lambda data, loc_id: (
            amt.week
            if data.economy is not None
            and (amt := data.economy.location_earnings(loc_id)) is not None
            else None
        ),
    ),
)

ECONOMY_TOTAL_SENSORS: tuple[
    SveaSolarSensorEntityDescription[SveaSolarSlowData], ...
] = (
    SveaSolarSensorEntityDescription(
        key="economy_total_year",
        translation_key="economy_total_year",
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement="SEK",
        state_class=SensorStateClass.TOTAL,
        available_fn=lambda data, loc_id: (
            data.economy is not None and data.economy.location_total(loc_id) is not None
        ),
        value_fn=lambda data, loc_id: (
            amt.year
            if data.economy is not None
            and (amt := data.economy.location_total(loc_id)) is not None
            else None
        ),
    ),
    SveaSolarSensorEntityDescription(
        key="economy_total_week",
        translation_key="economy_total_week",
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement="SEK",
        state_class=SensorStateClass.TOTAL,
        available_fn=lambda data, loc_id: (
            data.economy is not None and data.economy.location_total(loc_id) is not None
        ),
        value_fn=lambda data, loc_id: (
            amt.week
            if data.economy is not None
            and (amt := data.economy.location_total(loc_id)) is not None
            else None
        ),
    ),
)

SOLAR_PRODUCTION_TODAY_SENSOR = SveaSolarSensorEntityDescription[SveaSolarSlowData](
    key="solar_production_today",
    translation_key="solar_production_today",
    device_class=SensorDeviceClass.ENERGY,
    native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
    state_class=SensorStateClass.TOTAL_INCREASING,
    available_fn=lambda data, loc_id: (
        loc_id in data.performance_overview
        and data.performance_overview[loc_id].solar_production_today is not None
    ),
    value_fn=lambda data, loc_id: (
        data.performance_overview[loc_id].solar_production_today
    ),
)

LATEST_INVOICE_COST_SENSOR = SveaSolarSensorEntityDescription[SveaSolarSlowData](
    key="latest_invoice_cost",
    translation_key="latest_invoice_cost",
    device_class=SensorDeviceClass.MONETARY,
    native_unit_of_measurement="SEK",
    state_class=SensorStateClass.TOTAL,
    entity_category=EntityCategory.DIAGNOSTIC,
    available_fn=lambda data, _loc_id: bool(data.invoices),
    value_fn=lambda data, _loc_id: data.invoices[0].cost,
    attrs_fn=_latest_invoice_attrs,
)

SOLAR_SENSORS: tuple[SveaSolarSensorEntityDescription[SveaSolarFastData], ...] = (
    SveaSolarSensorEntityDescription(
        key="installed_peak_power",
        translation_key="installed_peak_power",
        device_class=SensorDeviceClass.POWER,
        native_unit_of_measurement=UnitOfPower.KILO_WATT,
        entity_category=EntityCategory.DIAGNOSTIC,
        available_fn=lambda data, sid: sid in data.solar_assets,
        value_fn=lambda data, sid: data.solar_assets[sid].installed_peak_power,
        attrs_fn=_solar_asset_attrs,
    ),
)

BATTERY_SENSORS: tuple[SveaSolarSensorEntityDescription[SveaSolarFastData], ...] = (
    SveaSolarSensorEntityDescription(
        key="battery_soc",
        translation_key="battery_soc",
        device_class=SensorDeviceClass.BATTERY,
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        available_fn=lambda data, bat_id: (
            bat_id in data.batteries
            or (bat_id in data.badges and data.badges[bat_id].fill is not None)
        ),
        value_fn=_battery_soc_value,
    ),
    SveaSolarSensorEntityDescription(
        key="battery_reserve",
        translation_key="battery_reserve",
        device_class=SensorDeviceClass.BATTERY,
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        available_fn=_has_battery,
        value_fn=lambda data, bat_id: data.batteries[bat_id].reserve,
    ),
    SveaSolarSensorEntityDescription(
        key="battery_status",
        translation_key="battery_status",
        device_class=SensorDeviceClass.ENUM,
        options=BATTERY_STATUS_OPTIONS,
        available_fn=_battery_status_available,
        value_fn=_battery_status_value,
    ),
    SveaSolarSensorEntityDescription(
        key="battery_charged_today",
        translation_key="battery_charged_today",
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        state_class=SensorStateClass.TOTAL_INCREASING,
        available_fn=_has_battery,
        value_fn=lambda data, bat_id: (
            charging.value
            if (charging := data.batteries[bat_id].todays_activity.charging) is not None
            else None
        ),
    ),
    SveaSolarSensorEntityDescription(
        key="battery_discharged_today",
        translation_key="battery_discharged_today",
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        state_class=SensorStateClass.TOTAL_INCREASING,
        available_fn=_has_battery,
        value_fn=lambda data, bat_id: (
            discharging.value
            if (discharging := data.batteries[bat_id].todays_activity.discharging)
            is not None
            else None
        ),
    ),
    SveaSolarSensorEntityDescription(
        key="battery_forecast_action",
        translation_key="battery_forecast_action",
        available_fn=lambda data, bat_id: bat_id in data.battery_forecasts,
        value_fn=lambda data, bat_id: (
            active.label.main
            if (active := _active_forecast_item(data.battery_forecasts[bat_id]))
            is not None
            else None
        ),
        attrs_fn=_battery_forecast_attrs,
    ),
)

EV_SENSORS: tuple[SveaSolarSensorEntityDescription[SveaSolarFastData], ...] = (
    SveaSolarSensorEntityDescription(
        key="ev_charging_status",
        translation_key="ev_charging_status",
        device_class=SensorDeviceClass.ENUM,
        options=EV_CHARGING_STATUS_OPTIONS,
        available_fn=_has_vehicle,
        value_fn=lambda data, ev_id: to_snake_case(
            data.vehicles[ev_id].vehicle_status.charging_status.value
        ),
    ),
    SveaSolarSensorEntityDescription(
        key="ev_battery_level",
        translation_key="ev_battery_level",
        device_class=SensorDeviceClass.BATTERY,
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        available_fn=_has_vehicle,
        value_fn=lambda data, ev_id: data.vehicles[ev_id].vehicle_status.battery_level,
    ),
    SveaSolarSensorEntityDescription(
        key="ev_charge_limit",
        translation_key="ev_charge_limit",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        available_fn=_has_vehicle,
        value_fn=lambda data, ev_id: data.vehicles[ev_id].vehicle_status.charge_limit,
    ),
    SveaSolarSensorEntityDescription(
        key="ev_range",
        translation_key="ev_range",
        device_class=SensorDeviceClass.DISTANCE,
        native_unit_of_measurement=UnitOfLength.KILOMETERS,
        state_class=SensorStateClass.MEASUREMENT,
        available_fn=_has_vehicle,
        value_fn=lambda data, ev_id: data.vehicles[ev_id].vehicle_status.range,
    ),
    SveaSolarSensorEntityDescription(
        key="ev_total_energy",
        translation_key="ev_total_energy",
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        state_class=SensorStateClass.TOTAL_INCREASING,
        available_fn=_has_vehicle,
        value_fn=lambda data, ev_id: (
            summary.energy_in_kwh
            if (summary := data.vehicles[ev_id].summary) is not None
            else None
        ),
    ),
    SveaSolarSensorEntityDescription(
        key="ev_total_charging_time",
        translation_key="ev_total_charging_time",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.HOURS,
        state_class=SensorStateClass.TOTAL_INCREASING,
        entity_category=EntityCategory.DIAGNOSTIC,
        available_fn=_has_vehicle,
        value_fn=lambda data, ev_id: (
            summary.charging_time_in_hours
            if (summary := data.vehicles[ev_id].summary) is not None
            else None
        ),
    ),
    SveaSolarSensorEntityDescription(
        key="ev_total_savings",
        translation_key="ev_total_savings",
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement="SEK",
        state_class=SensorStateClass.TOTAL,
        available_fn=_has_vehicle,
        value_fn=lambda data, ev_id: (
            summary.savings
            if (summary := data.vehicles[ev_id].summary) is not None
            else None
        ),
    ),
    SveaSolarSensorEntityDescription(
        key="ev_smart_charging_status",
        translation_key="ev_smart_charging_status",
        device_class=SensorDeviceClass.ENUM,
        options=EV_SMART_CHARGING_STATE_OPTIONS,
        available_fn=_has_vehicle,
        value_fn=lambda data, ev_id: (
            to_snake_case(smart.smart_charging_status.value)
            if (smart := data.vehicles[ev_id].smart_charging_status) is not None
            else None
        ),
    ),
    SveaSolarSensorEntityDescription(
        key="ev_smart_charging_warning",
        translation_key="ev_smart_charging_warning",
        device_class=SensorDeviceClass.ENUM,
        entity_category=EntityCategory.DIAGNOSTIC,
        options=EV_SMART_CHARGING_WARNING_OPTIONS,
        available_fn=_has_vehicle,
        value_fn=lambda data, ev_id: (
            to_snake_case(smart.warning.value)
            if (smart := data.vehicles[ev_id].smart_charging_status) is not None
            and smart.warning is not None
            else None
        ),
    ),
    SveaSolarSensorEntityDescription(
        key="ev_reliability_level",
        translation_key="ev_reliability_level",
        device_class=SensorDeviceClass.ENUM,
        entity_category=EntityCategory.DIAGNOSTIC,
        options=EV_RELIABILITY_LEVEL_OPTIONS,
        available_fn=_has_vehicle,
        value_fn=lambda data, ev_id: to_snake_case(
            data.vehicles[ev_id].reliability_level.value
        ),
    ),
    SveaSolarSensorEntityDescription(
        key="ev_session_estimated_energy",
        translation_key="ev_session_estimated_energy",
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        state_class=None,
        available_fn=_has_vehicle,
        value_fn=lambda data, ev_id: (
            session.estimates.estimated_energy
            if (session := data.vehicles[ev_id].current_session) is not None
            and session.estimates is not None
            else None
        ),
    ),
    SveaSolarSensorEntityDescription(
        key="ev_session_estimated_finish",
        translation_key="ev_session_estimated_finish",
        device_class=SensorDeviceClass.TIMESTAMP,
        state_class=None,
        available_fn=_has_vehicle,
        value_fn=_ev_session_estimated_finish,
    ),
)

EV_CHARGER_SENSORS: tuple[SveaSolarSensorEntityDescription[SveaSolarFastData], ...] = (
    SveaSolarSensorEntityDescription(
        key="ev_charger_status",
        translation_key="ev_charger_status",
        device_class=SensorDeviceClass.ENUM,
        options=EV_CHARGER_STATUS_OPTIONS,
        available_fn=lambda data, cid: (
            cid in data.ev_chargers or cid in data.ev_charger_summaries
        ),
        value_fn=_ev_charger_status_value,
    ),
    SveaSolarSensorEntityDescription(
        key="ev_charger_charge_rate",
        translation_key="ev_charger_charge_rate",
        device_class=SensorDeviceClass.POWER,
        native_unit_of_measurement=UnitOfPower.KILO_WATT,
        state_class=SensorStateClass.MEASUREMENT,
        available_fn=_has_charger_summary,
        value_fn=lambda data, cid: data.ev_charger_summaries[cid].charge_rate,
    ),
    SveaSolarSensorEntityDescription(
        key="ev_charger_charge_rate_limit",
        translation_key="ev_charger_charge_rate_limit",
        device_class=SensorDeviceClass.POWER,
        native_unit_of_measurement=UnitOfPower.KILO_WATT,
        entity_category=EntityCategory.DIAGNOSTIC,
        available_fn=_has_charger_summary,
        value_fn=lambda data, cid: data.ev_charger_summaries[cid].charge_rate_limit,
    ),
)

HEAT_PUMP_SENSORS: tuple[SveaSolarSensorEntityDescription[SveaSolarFastData], ...] = (
    SveaSolarSensorEntityDescription(
        key="heat_pump_status",
        translation_key="heat_pump_status",
        device_class=SensorDeviceClass.ENUM,
        options=HEAT_PUMP_STATUS_OPTIONS,
        available_fn=_has_heat_pump,
        value_fn=lambda data, hp_id: to_snake_case(data.heat_pumps[hp_id].status.value),
    ),
    SveaSolarSensorEntityDescription(
        key="heat_pump_inside_temperature",
        translation_key="heat_pump_inside_temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
        available_fn=_has_heat_pump,
        value_fn=lambda data, hp_id: data.heat_pumps[hp_id].inside_temp,
    ),
    SveaSolarSensorEntityDescription(
        key="heat_pump_outside_temperature",
        translation_key="heat_pump_outside_temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
        available_fn=_has_heat_pump,
        value_fn=lambda data, hp_id: data.heat_pumps[hp_id].outside_temp,
    ),
    SveaSolarSensorEntityDescription(
        key="heat_pump_humidity",
        translation_key="heat_pump_humidity",
        device_class=SensorDeviceClass.HUMIDITY,
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        available_fn=_has_heat_pump,
        value_fn=lambda data, hp_id: data.heat_pumps[hp_id].humidity,
    ),
)


class SveaSolarSensor[DataT](
    SveaSolarEntity[DataUpdateCoordinator[DataT]], SensorEntity
):
    """Representation of a Svea Solar sensor."""

    entity_description: SveaSolarSensorEntityDescription[DataT]

    def __init__(
        self,
        coordinator: DataUpdateCoordinator[DataT],
        device_scope: str,
        asset_id: str,
        description: SveaSolarSensorEntityDescription[DataT],
        device_info: DeviceInfo,
    ) -> None:
        """Initialize the sensor."""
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
    def native_value(self) -> StateType | datetime:
        """Return the sensor value."""
        if self.coordinator.data is None or not self.entity_description.available_fn(
            self.coordinator.data, self._asset_id
        ):
            return None
        return self.entity_description.value_fn(self.coordinator.data, self._asset_id)

    @property
    def extra_state_attributes(self) -> Mapping[str, Any] | None:
        """Return extra state attributes when defined."""
        if (
            self.coordinator.data is None
            or self.entity_description.attrs_fn is None
            or not self.entity_description.available_fn(
                self.coordinator.data, self._asset_id
            )
        ):
            return None
        return self.entity_description.attrs_fn(self.coordinator.data, self._asset_id)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SveaSolarConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up Svea Solar sensors from a config entry."""
    fast = entry.runtime_data.fast_coordinator
    slow = entry.runtime_data.slow_coordinator
    fast_data = fast.data
    slow_data = slow.data

    entities: list[SensorEntity] = []

    for index, loc in enumerate(fast_data.my_system.locations):
        loc_info = location_device_info(loc.id, loc.name)

        for desc in LOCATION_FAST_SENSORS:
            entities.append(SveaSolarSensor(fast, "location", loc.id, desc, loc_info))

        if loc.id in fast_data.locations_info:
            entities.append(
                SveaSolarSensor(fast, "location", loc.id, GRID_AREA_SENSOR, loc_info)
            )

        for slow_desc in LOCATION_SLOW_SENSORS:
            entities.append(
                SveaSolarSensor(slow, "location", loc.id, slow_desc, loc_info)
            )

        if (peak_fee := slow_data.peak_fees.get(loc.id)) is not None:
            entities.append(
                SveaSolarSensor(
                    slow,
                    "location",
                    loc.id,
                    _peak_fee_sensor(peak_fee.currency),
                    loc_info,
                )
            )
            entities.append(
                SveaSolarSensor(
                    slow, "location", loc.id, PEAK_FEE_AVERAGE_SENSOR, loc_info
                )
            )

        if slow_data.economy is not None:
            if slow_data.economy.location_savings(loc.id) is not None:
                for econ_desc in ECONOMY_SAVINGS_SENSORS:
                    entities.append(
                        SveaSolarSensor(slow, "location", loc.id, econ_desc, loc_info)
                    )
            if slow_data.economy.location_earnings(loc.id) is not None:
                for earn_desc in ECONOMY_EARNINGS_SENSORS:
                    entities.append(
                        SveaSolarSensor(slow, "location", loc.id, earn_desc, loc_info)
                    )
            if slow_data.economy.location_total(loc.id) is not None:
                for total_desc in ECONOMY_TOTAL_SENSORS:
                    entities.append(
                        SveaSolarSensor(slow, "location", loc.id, total_desc, loc_info)
                    )

        if (
            loc.id in slow_data.performance_overview
            and slow_data.performance_overview[loc.id].solar_production_today
            is not None
        ):
            entities.append(
                SveaSolarSensor(
                    slow, "location", loc.id, SOLAR_PRODUCTION_TODAY_SENSOR, loc_info
                )
            )

        if index == 0 and slow_data.invoices:
            entities.append(
                SveaSolarSensor(
                    slow, "location", loc.id, LATEST_INVOICE_COST_SENSOR, loc_info
                )
            )

        for solar in loc.solar:
            solar_details = fast_data.solar_assets.get(solar.id)
            manufacturer = (
                solar_details.inverters[0].brand
                if solar_details is not None
                and solar_details.inverters
                and solar_details.inverters[0].brand
                else None
            )
            model = (
                solar_details.inverters[0].description
                if solar_details is not None
                and solar_details.inverters
                and solar_details.inverters[0].description
                else None
            )
            solar_info = solar_device_info(
                solar.id,
                loc.id,
                f"{loc.name} Solar",
                manufacturer=manufacturer,
                model=model,
            )
            for desc in SOLAR_SENSORS:
                entities.append(
                    SveaSolarSensor(fast, "solar", solar.id, desc, solar_info)
                )

        if loc.battery is not None:
            bat = loc.battery
            bat_info = battery_device_info(bat.id, loc.id, bat.name)
            for desc in BATTERY_SENSORS:
                entities.append(
                    SveaSolarSensor(fast, "battery", bat.id, desc, bat_info)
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
            for desc in HEAT_PUMP_SENSORS:
                entities.append(
                    SveaSolarSensor(fast, "heat_pump", hp.id, desc, hp_info)
                )

    for ev in fast_data.my_system.electric_vehicles:
        ev_info = ev_device_info(ev.id, ev.name)
        for desc in EV_SENSORS:
            entities.append(SveaSolarSensor(fast, "ev", ev.id, desc, ev_info))

    for charger_id, summary in fast_data.ev_charger_summaries.items():
        charger_info = ev_charger_device_info(
            charger_id, summary.name, summary.location_id
        )
        for desc in EV_CHARGER_SENSORS:
            entities.append(
                SveaSolarSensor(fast, "ev_charger", charger_id, desc, charger_info)
            )

    async_add_entities(entities)
