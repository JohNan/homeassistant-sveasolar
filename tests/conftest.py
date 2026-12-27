"""Shared pytest fixtures for Svea Solar integration tests."""

from __future__ import annotations

import time
from collections.abc import Generator
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import jwt
import pytest
from homeassistant.const import CONF_ACCESS_TOKEN, CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant
from pysveasolar import (
    AuthTokens,
    BatteryDetails,
    BatteryForecast,
    EconomySummary,
    EnergyInvoice,
    EvChargerDetails,
    HeatPumpDetails,
    HomeBadge,
    LocationInfo,
    LocationPerformanceOverview,
    LocationPowerFlow,
    LocationSpotPrice,
    MySystem,
    PeakFee,
    SolarAssetDetails,
    User,
    VehicleDetails,
)
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.sveasolar.const import (
    CONF_DEVICE_ID,
    CONF_ID_TOKEN,
    CONF_REFRESH_TOKEN,
    DOMAIN,
)

TEST_EMAIL = "anna.andersson@example.com"
TEST_PASSWORD = "CorrectHorseBatteryStaple!"
TEST_USER_ID = "usr_01J9X2K8M4N5P6Q7R8S9T0"
TEST_DEVICE_ID = "550e8400-e29b-41d4-a716-446655440000"
TEST_SECRET = "test-hmac-secret-key-at-least-32-bytes!"


def make_jwt(exp_offset: int = 3600, extra: dict[str, Any] | None = None) -> str:
    """Build a test JWT token."""
    payload: dict[str, Any] = {"exp": int(time.time()) + exp_offset}
    if extra:
        payload.update(extra)
    return jwt.encode(payload, TEST_SECRET, algorithm="HS256")


TEST_ACCESS_TOKEN = make_jwt()
TEST_REFRESH_TOKEN = "refresh_token_123"
TEST_ID_TOKEN = make_jwt(extra={"custom:user-id": TEST_USER_ID, "custom:role": "user"})


def sample_my_system() -> MySystem:
    return MySystem.from_dict(
        {
            "locations": [
                {
                    "id": "loc_01J9X",
                    "name": "Home",
                    "solar": [
                        {
                            "id": "sol_01J9X",
                            "locationId": "loc_01J9X",
                            "active": True,
                            "role": "OWNER",
                            "systemPower": "10.4 kWp",
                        }
                    ],
                    "energyContracts": [
                        {
                            "id": "ctr_01J9X",
                            "locationId": "loc_01J9X",
                            "type": "consumption",
                            "isActive": True,
                            "role": "OWNER",
                        }
                    ],
                    "battery": {
                        "id": "bat_01J9X",
                        "locationId": "loc_01J9X",
                        "name": "Homevolt",
                        "role": "OWNER",
                    },
                    "heatPumps": [
                        {
                            "id": "hp_01J9X",
                            "locationId": "loc_01J9X",
                            "name": "NIBE S1255",
                            "isConnected": True,
                            "role": "OWNER",
                        }
                    ],
                    "evChargers": [
                        {
                            "id": "evc_01J9X",
                            "name": "Home Charger",
                            "isReachable": True,
                            "role": "OWNER",
                            "locationId": "loc_01J9X",
                            "status": "CHARGING",
                            "isPluggedIn": True,
                            "isCharging": True,
                            "chargeRate": 11.0,
                            "chargeRateLimit": 11.0,
                            "pluggedInVehicleId": "veh_01J9X",
                        }
                    ],
                }
            ],
            "electricVehicles": [
                {
                    "id": "veh_01J9X",
                    "name": "Polestar 2",
                    "isConnected": True,
                    "role": "OWNER",
                }
            ],
            "evChargers": [
                {
                    "id": "evc_01J9X",
                    "name": "Home Charger",
                    "isReachable": True,
                    "role": "OWNER",
                    "locationId": None,
                }
            ],
        }
    )


def sample_locations_info() -> list[LocationInfo]:
    return [
        LocationInfo.from_dict(
            {
                "id": "loc_01J9X",
                "displayName": "Home",
                "streetAddress": "Solgatan 12",
                "city": "Stockholm",
                "country": "Sweden",
                "postalCode": "11122",
                "latitude": 59.3293,
                "longitude": 18.0686,
                "metadata": {
                    "gridAreaCode": "SE3",
                    "gridSiteIdConsumption": "735999109123456789",
                },
            }
        )
    ]


def sample_solar_asset() -> SolarAssetDetails:
    return SolarAssetDetails.from_dict(
        {
            "id": "sol_01J9X",
            "locationId": "loc_01J9X",
            "location": {"id": "loc_01J9X", "name": "Home"},
            "active": True,
            "hasStorage": True,
            "installedPeakPower": 10.4,
            "inverters": [{"brand": "SolarEdge", "description": "SE10K-RWB48"}],
            "panels": [{"count": 26, "description": "400W monocrystalline"}],
            "status": "active",
        }
    )


def sample_power_flows() -> list[LocationPowerFlow]:
    return [
        LocationPowerFlow.from_dict(
            {
                "id": "loc_01J9X",
                "name": "Home",
                "city": "Stockholm",
                "weather": {
                    "description": "clear sky",
                    "main": "Clear",
                    "icon": "01d",
                    "temperature": 18.4,
                },
                "powerFlow": {
                    "sources": [
                        {
                            "type": "Solar",
                            "value": 4.2,
                            "size": 0.7,
                            "unit": "kW",
                            "title": "Solar",
                        },
                        {
                            "type": "Grid",
                            "value": 1.8,
                            "size": 0.3,
                            "unit": "kW",
                            "title": "Grid",
                        },
                        {
                            "type": "Battery",
                            "value": 0.5,
                            "size": 0.1,
                            "unit": "kW",
                            "title": "Battery",
                        },
                    ],
                    "destinations": [
                        {
                            "type": "Home",
                            "value": 2.5,
                            "size": 0.42,
                            "unit": "kW",
                            "title": "Home",
                        },
                        {
                            "type": "Battery",
                            "value": 3.5,
                            "size": 0.58,
                            "unit": "kW",
                            "title": "Battery",
                        },
                        {
                            "type": "Grid",
                            "value": 0.0,
                            "size": 0.0,
                            "unit": "kW",
                            "title": "Grid",
                        },
                        {
                            "type": "EV",
                            "value": 0.5,
                            "size": 0.1,
                            "unit": "kW",
                            "title": "EV",
                        },
                    ],
                },
                "status": {"type": "Optimised", "name": "Optimized"},
                "websocketSupported": True,
            }
        )
    ]


def sample_battery() -> BatteryDetails:
    return BatteryDetails.from_dict(
        {
            "id": "bat_01J9X",
            "name": "Homevolt",
            "locationName": "Home",
            "locationId": "loc_01J9X",
            "status": {
                "badge": {"icon": "Optimizing", "text": "Optimizing"},
                "description": {"icon": "Charging", "text": "Charging"},
            },
            "modes": {
                "optOut": False,
                "options": [
                    {"id": "SmartMode", "active": True, "title": "Smart Mode"},
                    {
                        "id": "SelfConsumption",
                        "active": False,
                        "title": "Self Consumption",
                    },
                ],
            },
            "todaysActivity": {
                "charging": {"text": "Charged today", "value": 8.4, "unit": "kWh"},
                "discharging": {
                    "text": "Discharged today",
                    "value": 5.1,
                    "unit": "kWh",
                },
            },
            "charge": 72.0,
            "reserve": 20.0,
            "hasPeakShaving": True,
            "isEnergyOptimizationMode": True,
            "isGridServiceMode": True,
            "hasFault": False,
        }
    )


def sample_battery_forecast() -> BatteryForecast:
    return BatteryForecast.from_dict(
        {
            "timeZone": "Europe/Stockholm",
            "items": [
                {
                    "active": True,
                    "icon": "Charging",
                    "startTime": "2026-12-27T01:00:00Z",
                    "endTime": "2026-12-27T04:00:00Z",
                    "label": {"main": "Charging", "sub": "Low overnight spot price"},
                }
            ],
            "possibleActions": [],
        }
    )


def sample_vehicle() -> VehicleDetails:
    return VehicleDetails.from_dict(
        {
            "id": "veh_01J9X",
            "name": "Polestar 2",
            "vehicleStatus": {
                "maxBatteryLevel": 78.0,
                "batteryLevel": 64.0,
                "range": 295.0,
                "chargeLimit": 80.0,
                "chargingStatus": "SmartCharging",
            },
            "summary": {
                "energyInKwh": 214.6,
                "chargingTimeInHours": 22.5,
                "savings": 146.3,
            },
            "currentSession": {
                "estimates": {
                    "estimatedEnergy": 12.5,
                    "estimatedCost": 4.8,
                    "estimatedSavings": 9.2,
                },
                "schedule": {
                    "estimatedToFinishAt": "2026-12-27T05:30:00Z",
                    "startTime": "2026-12-27T01:00:00Z",
                    "endTime": "2026-12-27T05:30:00Z",
                },
                "status": "InProgress",
            },
            "vehicleFeatures": {"charging": True, "smartCharging": True},
            "smartChargingStatus": {
                "smartChargingStatus": "Active",
                "dailyDeadline": "07:00",
                "dailyDeadlineDateTime": "2026-12-27T06:00:00Z",
                "isCharging": True,
                "protectiveChargeLimit": 30.0,
                "warning": None,
            },
            "reliabilityLevel": "Good",
            "hasConnectedCharger": True,
            "intervention": None,
        }
    )


def sample_ev_charger() -> EvChargerDetails:
    return EvChargerDetails.from_dict(
        {
            "id": "evc_01J9X",
            "name": "Home Charger",
            "locationName": "Home",
            "locationId": "loc_01J9X",
            "status": "Charging",
            "intervention": None,
        }
    )


def sample_heat_pump() -> HeatPumpDetails:
    return HeatPumpDetails.from_dict(
        {
            "id": "hp_01J9X",
            "name": "NIBE S1255",
            "locationId": "loc_01J9X",
            "locationName": "Home",
            "status": "Optimizing",
            "controlOnSpotPrice": True,
            "spotPriceFactorIndex": 5.0,
            "insideTemp": 21.2,
            "targetInsideTemp": 21.5,
            "outsideTemp": 1.8,
            "humidity": 46.0,
            "manufacturer": "NIBE",
            "model": "S1255-12",
            "isOffline": False,
        }
    )


def sample_spot_prices() -> list[LocationSpotPrice]:
    return [
        LocationSpotPrice.from_dict(
            {
                "id": "loc_01J9X",
                "name": "Home",
                "timeZone": "Europe/Stockholm",
                "spotPrices": {
                    "status": "Low",
                    "value": 34.2,
                    "unit": "öre/kWh",
                    "time": "2026-12-26T23:00:00Z",
                    "today": {
                        "lowestAt": "2026-12-26T03:00:00Z",
                        "highestAt": "2026-12-26T17:00:00Z",
                        "average": 54.1,
                        "data": [
                            {
                                "time": "2026-12-26T23:00:00Z",
                                "value": 34.2,
                                "status": "Low",
                            }
                        ],
                    },
                    "tomorrow": {
                        "lowestAt": "2026-12-27T02:00:00Z",
                        "highestAt": "2026-12-27T17:00:00Z",
                        "average": 63.1,
                        "data": [
                            {
                                "time": "2026-12-27T02:00:00Z",
                                "value": 18.4,
                                "status": "Low",
                            }
                        ],
                    },
                },
            }
        )
    ]


def sample_peak_fee() -> PeakFee:
    return PeakFee.from_dict(
        {
            "contractId": "ctr_01J9X",
            "rootMonth": "2026-12-01T00:00:00Z",
            "peakFee": 428.5,
            "currency": "SEK",
            "averagePeakKwh": 5.3,
            "dataUpToUtc": "2026-12-26T22:00:00Z",
            "peaks": [
                {
                    "startTimeUtc": "2026-12-08T17:00:00Z",
                    "kwh": 6.4,
                    "adjustedKwh": 6.4,
                    "discountPercent": 0.0,
                }
            ],
            "previous": {
                "rootMonth": "2026-11-01T00:00:00Z",
                "peakFee": 390.0,
                "currency": "SEK",
            },
            "gridOwnerName": "Ellevio",
            "timeZone": "Europe/Stockholm",
            "message": "Based on the three highest weekday peaks.",
        }
    )


def sample_economy() -> EconomySummary:
    return EconomySummary.from_dict(
        {
            "result": {
                "referralUrl": "https://sveasolar.se/sv-se/rekommendera/secret",
                "savings": {
                    "total": {
                        "title": "Total savings",
                        "type": "SavingsTotal",
                        "locations": [
                            {"id": "loc_01J9X", "year": 6420.5, "week": 142.0}
                        ],
                    }
                },
                "earnings": {
                    "total": {
                        "title": "Total earnings",
                        "type": "EarningsTotal",
                        "locations": [
                            {"id": "loc_01J9X", "year": 4980.0, "week": 95.0}
                        ],
                    }
                },
                "total": [{"id": "loc_01J9X", "year": 11400.5, "week": 237.0}],
            }
        }
    )


def sample_performance_overview() -> list[LocationPerformanceOverview]:
    return [
        LocationPerformanceOverview.from_dict(
            {
                "locationName": "Home",
                "locationId": "loc_01J9X",
                "hasEnergyContract": True,
                "timeZone": "Europe/Stockholm",
                "performance": {
                    "periodSummary": {
                        "rows": [
                            {
                                "kind": "Production",
                                "title": "Solar production",
                                "total": {"value": 18.6, "unit": "kWh"},
                            }
                        ]
                    }
                },
            }
        )
    ]


def sample_invoices() -> list[EnergyInvoice]:
    return [
        EnergyInvoice.from_dict(
            {
                "url": "https://prod.app.sveasolar.com/invoices/inv_1.pdf",
                "cost": 1245.0,
                "sentDate": "2026-12-02T08:00:00Z",
                "dueDate": "2026-12-28T23:59:59Z",
                "paidDate": "2026-12-18T14:22:00Z",
                "status": "Paid",
            }
        )
    ]


def sample_badges() -> list[HomeBadge]:
    return [
        HomeBadge.from_dict(
            {
                "id": "bat_01J9X",
                "title": "Homevolt",
                "type": "Battery",
                "fill": 0.78,
                "props": {"status": "Discharging"},
            }
        )
    ]


@pytest.fixture
def mock_config_entry(hass: HomeAssistant) -> MockConfigEntry:
    """Create and register a v2 mock config entry."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        version=2,
        unique_id=TEST_USER_ID,
        title=f"Svea Solar ({TEST_EMAIL})",
        data={
            CONF_USERNAME: TEST_EMAIL,
            CONF_PASSWORD: TEST_PASSWORD,
            CONF_ACCESS_TOKEN: TEST_ACCESS_TOKEN,
            CONF_REFRESH_TOKEN: TEST_REFRESH_TOKEN,
            CONF_ID_TOKEN: TEST_ID_TOKEN,
            CONF_DEVICE_ID: TEST_DEVICE_ID,
        },
    )
    entry.add_to_hass(hass)
    return entry


@pytest.fixture
def mock_api() -> MagicMock:
    """Return a mocked SveaSolarAPI populated with API_REFERENCE.md fixtures."""
    api = MagicMock()
    api.async_login = AsyncMock(
        return_value=AuthTokens(
            access_token=TEST_ACCESS_TOKEN,
            refresh_token=TEST_REFRESH_TOKEN,
            id_token=TEST_ID_TOKEN,
        )
    )
    api.async_refresh_token = AsyncMock(
        return_value=AuthTokens(
            access_token=TEST_ACCESS_TOKEN,
            refresh_token=TEST_REFRESH_TOKEN,
            id_token=TEST_ID_TOKEN,
        )
    )
    api.async_get_user = AsyncMock(
        return_value=User.from_dict(
            {
                "id": TEST_USER_ID,
                "email": TEST_EMAIL,
                "firstName": "Anna",
                "lastName": "Andersson",
            }
        )
    )
    api.async_get_my_system = AsyncMock(return_value=sample_my_system())
    api.async_get_locations = AsyncMock(return_value=sample_locations_info())
    api.async_get_solar_asset = AsyncMock(return_value=sample_solar_asset())
    api.async_get_live_power_flow = AsyncMock(return_value=sample_power_flows())
    api.async_get_battery = AsyncMock(return_value=sample_battery())
    api.async_get_battery_forecast = AsyncMock(return_value=sample_battery_forecast())
    api.async_set_battery_mode = AsyncMock(return_value=None)
    api.async_get_ev_details = AsyncMock(return_value=sample_vehicle())
    api.async_start_ev_charging = AsyncMock(return_value=sample_vehicle())
    api.async_stop_ev_charging = AsyncMock(return_value=sample_vehicle())
    api.async_update_ev_smart_charging_policy = AsyncMock(return_value=sample_vehicle())
    api.async_get_ev_charger_details = AsyncMock(return_value=sample_ev_charger())
    api.async_get_heat_pump = AsyncMock(return_value=sample_heat_pump())
    api.async_set_heat_pump_target_temperature = AsyncMock(
        return_value=sample_heat_pump()
    )
    api.async_set_heat_pump_control_settings = AsyncMock(
        return_value=sample_heat_pump()
    )
    api.async_get_spot_prices = AsyncMock(return_value=sample_spot_prices())
    api.async_get_peak_fee = AsyncMock(return_value=sample_peak_fee())
    api.async_get_economy = AsyncMock(return_value=sample_economy())
    api.async_get_performance_overview = AsyncMock(
        return_value=sample_performance_overview()
    )
    api.async_get_energy_invoices = AsyncMock(return_value=sample_invoices())
    api.async_disconnect_websockets = AsyncMock(return_value=None)
    api.async_listen_home_badges = AsyncMock(return_value=None)
    api.async_listen_live_power_flow = AsyncMock(return_value=None)
    api.async_listen_ev_details = AsyncMock(return_value=None)
    return api


@pytest.fixture
def patch_api(mock_api: MagicMock) -> Generator[MagicMock]:
    """Patch SveaSolarAPI in both __init__ and config_flow."""
    with (
        patch("custom_components.sveasolar.SveaSolarAPI", return_value=mock_api),
        patch(
            "custom_components.sveasolar.config_flow.SveaSolarAPI",
            return_value=mock_api,
        ),
        patch(
            "custom_components.sveasolar.coordinator.SveaSolarFastCoordinator.start_websockets",
            return_value=None,
        ),
    ):
        yield mock_api


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: Any) -> None:
    """Enable loading custom integrations in all tests."""


@pytest.fixture(autouse=True)
def mock_bluetooth_adapters() -> Generator[None]:
    """Override plugin fixture incompatible with habluetooth>=10 (unused by Svea Solar)."""
    yield
