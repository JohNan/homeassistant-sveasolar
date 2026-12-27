# Home Assistant Integration for Svea Solar

[![GitHub Release][releases-shield]][releases]
[![License][license-shield]](LICENSE)

[![hacs][hacsbadge]][hacs]
[![Project Maintenance][maintenance-shield]][user_profile]
[![BuyMeCoffee][buymecoffeebadge]][buymecoffee]

A custom component for [Home Assistant](https://www.home-assistant.io) that integrates your Svea Solar locations, solar systems, batteries, electric vehicles, EV chargers, and heat pumps using `pysveasolar==1.0.0` (REST + real-time WebSocket updates).

## Breaking Changes in v1.0.0

- **Minimum Home Assistant version**: Requires Home Assistant `>= 2025.3.0`.
- **Client library**: Upgraded to `pysveasolar==1.0.0` with typed models and cloud push WebSocket updates.
- **Clean `has_entity_name` entity IDs & translations**: All entities use `_attr_has_entity_name = True` with translation keys in `strings.json`, `en.json`, and `sv.json` — entity names and generated entity IDs no longer repeat the device name. Update dashboards, automations, and Recorder/Energy references accordingly.
- **New typed platforms**: Controls and binary states moved to dedicated platforms (`binary_sensor`, `select`, `switch`, `number`, `time`, `climate`) alongside `sensor`.
- **Config flow v2**: Supports re-authentication (`reauth_confirm`) and reconfiguration (`reconfigure`).

## Installation

### Install with HACS (recommended)

Search for **Svea Solar** in [HACS][hacs] and install it directly. HACS tracks updates and lets you upgrade to the latest version.

### Manual Installation

1. Open your Home Assistant configuration directory (where `configuration.yaml` is located).
2. Create a `custom_components` directory if it does not already exist.
3. Create `custom_components/sveasolar/`.
4. Copy all files from `custom_components/sveasolar/` in this repository into that folder.
5. Restart Home Assistant.
6. Go to **Settings** → **Devices & services** → **Add integration** and search for **Svea Solar**.

## Device Hierarchy

Entities are organized into six device types:

- **Location** — Live power flow, weather, spot prices, peak fees, economy summary, daily solar production, grid area, and latest invoice cost.
- **Solar** — Solar installation details (child of Location).
- **Battery** — Battery state of charge, reserve, status, daily energy, forecast, flags, and operating mode control (child of Location).
- **EV** — Electric vehicle charging status, battery level, range, smart charging status/controls, session estimates, and totals.
- **EV Charger** — Wallbox status, charge rate/limit, and connectivity/intervention flags (child of Location when linked).
- **Heat Pump** — Heat pump status, temperatures, humidity, connectivity, spot price control, and thermostat control (child of Location).

## Exposed Entities

All entities use `has_entity_name = True`, so Home Assistant displays each entity name under its device name (e.g., `<Battery> State of charge`).

### `sensor`

| Device | Key | Name | Type / Values |
| --- | --- | --- | --- |
| Location | `power_from_solar` | Power from solar | Numeric (power) |
| Location | `power_from_battery` | Power from battery | Numeric (power) |
| Location | `power_from_grid` | Power from grid | Numeric (power) |
| Location | `power_to_home` | Power to home | Numeric (power) |
| Location | `power_to_battery` | Power to battery | Numeric (power) |
| Location | `power_to_grid` | Power to grid | Numeric (power) |
| Location | `power_to_ev` | Power to EV | Numeric (power) |
| Location | `power_flow_status` | Power flow status | Enum: `optimised`, `green_grid`, `self_sufficient`, `grid_assisted`, `unknown` |
| Location | `outside_temperature` | Outside temperature | Numeric (temperature) |
| Location | `spot_price` | Spot price | Numeric (price) |
| Location | `spot_price_status` | Spot price status | Enum: `unknown`, `high`, `moderate`, `low` |
| Location | `peak_fee` | Peak fee | Numeric (monetary) |
| Location | `peak_fee_average` | Peak fee average | Numeric |
| Location | `economy_savings_year` | Savings this year | Numeric (monetary) |
| Location | `economy_savings_week` | Savings this week | Numeric (monetary) |
| Location | `economy_earnings_year` | Earnings this year | Numeric (monetary) |
| Location | `economy_earnings_week` | Earnings this week | Numeric (monetary) |
| Location | `economy_total_year` | Total benefit this year | Numeric (monetary) |
| Location | `economy_total_week` | Total benefit this week | Numeric (monetary) |
| Location | `solar_production_today` | Solar production today | Numeric (energy) |
| Location | `grid_area` | Grid area | Enum: `se1`, `se2`, `se3`, `se4`, `unknown` |
| Location | `latest_invoice_cost` | Latest invoice cost | Numeric (monetary) |
| Solar | `installed_peak_power` | Installed peak power | Numeric (power) |
| Battery | `battery_soc` | State of charge | Numeric (percentage) |
| Battery | `battery_reserve` | Reserve | Numeric (percentage) |
| Battery | `battery_status` | Status | Enum: `onboarding`, `optimizing`, `balancing`, `alert`, `fully_charged`, `peak_shaving`, `standby`, `charging`, `discharging`, `offline`, `testing`, `idle`, `unknown` |
| Battery | `battery_charged_today` | Charged today | Numeric (energy) |
| Battery | `battery_discharged_today` | Discharged today | Numeric (energy) |
| Battery | `battery_forecast_action` | Forecast action | Text |
| EV | `ev_charging_status` | Charging status | Enum: `unknown`, `no_connection`, `not_plugged_in`, `fully_charged`, `creating_plan`, `charging`, `smart_charging`, `protective_charging`, `adapting_to_plan`, `stopping_charge`, `starting_charge`, `scheduled`, `charging_paused`, `awaiting_spot_prices`, `no_power`, `fault` |
| EV | `ev_battery_level` | Battery level | Numeric (percentage) |
| EV | `ev_charge_limit` | Charge limit | Numeric (percentage) |
| EV | `ev_range` | Range | Numeric (distance) |
| EV | `ev_total_energy` | Total energy | Numeric (energy) |
| EV | `ev_total_charging_time` | Total charging time | Numeric (duration) |
| EV | `ev_total_savings` | Total savings | Numeric (monetary) |
| EV | `ev_smart_charging_status` | Smart charging status | Enum: `unknown`, `active`, `inactive`, `overridden` |
| EV | `ev_smart_charging_warning` | Smart charging warning | Enum: `unknown`, `smart_charging_not_supported`, `smart_charging_not_enabled`, `not_at_a_smart_charging_location` |
| EV | `ev_reliability_level` | Reliability level | Enum: `poor`, `reduced`, `good`, `unknown` |
| EV | `ev_session_estimated_energy` | Session estimated energy | Numeric (energy) |
| EV | `ev_session_estimated_finish` | Session estimated finish | Timestamp |
| EV Charger | `ev_charger_status` | Status | Enum: `unplugged`, `idle`, `charging`, `fault`, `unknown` |
| EV Charger | `ev_charger_charge_rate` | Charge rate | Numeric |
| EV Charger | `ev_charger_charge_rate_limit` | Charge rate limit | Numeric |
| Heat Pump | `heat_pump_status` | Status | Enum: `connected`, `optimizing`, `offline`, `unknown` |
| Heat Pump | `heat_pump_inside_temperature` | Inside temperature | Numeric (temperature) |
| Heat Pump | `heat_pump_outside_temperature` | Outside temperature | Numeric (temperature) |
| Heat Pump | `heat_pump_humidity` | Humidity | Numeric (percentage) |

### `binary_sensor`

| Device | Key | Name |
| --- | --- | --- |
| Battery | `battery_fault` | Fault |
| Battery | `battery_peak_shaving` | Peak shaving |
| Battery | `battery_energy_optimization` | Energy optimization |
| Battery | `battery_grid_services` | Grid services |
| EV | `ev_smart_charging_active` | Smart charging active |
| EV | `ev_connected` | Connected |
| EV | `ev_connected_charger` | Connected to charger |
| EV | `ev_intervention_required` | Intervention required |
| EV Charger | `ev_charger_plugged_in` | Plugged in |
| EV Charger | `ev_charger_charging` | Charging |
| EV Charger | `ev_charger_reachable` | Reachable |
| EV Charger | `ev_charger_intervention_required` | Intervention required |
| Heat Pump | `heat_pump_connected` | Connected |

### `select`

| Device | Key | Name | Options |
| --- | --- | --- | --- |
| Battery | `battery_mode` | Mode | `smart_mode`, `self_consumption` |

### `switch`

| Device | Key | Name |
| --- | --- | --- |
| EV | `ev_charging` | Charging |
| EV | `ev_smart_charging` | Smart charging |
| Heat Pump | `heat_pump_spot_price_control` | Spot price control |

### `number`

| Device | Key | Name |
| --- | --- | --- |
| EV | `ev_protective_charge_limit` | Protective charge limit |
| Heat Pump | `heat_pump_spot_price_factor` | Spot price factor |

### `time`

| Device | Key | Name |
| --- | --- | --- |
| EV | `ev_smart_charging_deadline` | Smart charging deadline |

### `climate`

| Device | Key | Name |
| --- | --- | --- |
| Heat Pump | `heat_pump_climate` | Thermostat |

### Diagnostics

Diagnostics export is supported via **Settings** → **Devices & services** → **Svea Solar** → **Download diagnostics** with sensitive credentials and personal identifiers redacted.

## Development & Testing

```bash
# Install runtime and development dependencies
uv sync --dev

# Run lint, formatting, type checks, and tests
mise run check
```

Individual commands executed in CI:

```bash
uv run ruff check .
uv run ruff format --check .
uv run mypy custom_components tests
uv run pytest
```

Contributions are welcome!

---

**Disclaimer**: This integration is not affiliated with the company Svea Solar.

[buymecoffee]: https://www.buymeacoffee.com/JohNan
[buymecoffeebadge]: https://img.shields.io/badge/buy%20me%20a%20coffee-donate-yellow.svg?style=for-the-badge
[commits-shield]: https://img.shields.io/github/commit-activity/y/JohNan/homeassistant-sveasolar.svg?style=for-the-badge
[commits]: https://github.com/JohNan/homeassistant-sveasolar/commits/main
[hacs]: https://hacs.xyz
[hacsbadge]: https://img.shields.io/badge/HACS-Default-orange.svg?style=for-the-badge
[license-shield]: https://img.shields.io/github/license/JohNan/homeassistant-sveasolar.svg?style=for-the-badge
[maintenance-shield]: https://img.shields.io/badge/maintainer-%40JohNan-blue.svg?style=for-the-badge
[releases-shield]: https://img.shields.io/github/release/JohNan/homeassistant-sveasolar.svg?style=for-the-badge
[releases]: https://github.com/JohNan/homeassistant-sveasolar/releases
[user_profile]: https://github.com/JohNan
