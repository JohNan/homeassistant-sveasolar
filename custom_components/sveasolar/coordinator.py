"""DataUpdateCoordinators and token manager for Svea Solar."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field, replace
from typing import Any
from uuid import uuid4

from aiohttp import ClientError
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    CONF_ACCESS_TOKEN,
    CONF_PASSWORD,
    CONF_USERNAME,
    EVENT_HOMEASSISTANT_STOP,
)
from homeassistant.core import Event, HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util
from pysveasolar import (
    AuthenticationError,
    BadRequestError,
    BatteryDetails,
    BatteryForecast,
    EconomySummary,
    EnergyInvoice,
    EvChargerDetails,
    EvChargerSummary,
    HeatPumpDetails,
    HomeBadge,
    LocationInfo,
    LocationPerformanceOverview,
    LocationPowerFlow,
    LocationSpotPrice,
    MySystem,
    NotFoundError,
    PeakFee,
    SolarAssetDetails,
    SveaSolarAPI,
    SveaSolarError,
    TokenManager,
    VehicleDetails,
    WebsocketError,
    WebsocketTimeoutError,
)

from .const import (
    CONF_DEVICE_ID,
    CONF_ID_TOKEN,
    CONF_REFRESH_TOKEN,
    DOMAIN,
    FAST_POLL_INTERVAL,
    SLOW_POLL_INTERVAL,
    WS_RECONNECT_INITIAL_DELAY,
    WS_RECONNECT_MAX_DELAY,
)

_LOGGER = logging.getLogger(__name__)


class HomeAssistantTokenManager(TokenManager):
    """TokenManager persisting JWT tokens and device_id inside ConfigEntry.data."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        """Initialize from config entry data."""
        self._hass = hass
        self._entry = entry
        device_id = entry.data.get(CONF_DEVICE_ID) or str(uuid4())
        super().__init__(
            access_token=entry.data.get(CONF_ACCESS_TOKEN),
            refresh_token=entry.data.get(CONF_REFRESH_TOKEN),
            id_token=entry.data.get(CONF_ID_TOKEN),
            device_id=device_id,
        )

    def update(
        self,
        access_token: str | None,
        refresh_token: str | None,
        id_token: str | None = None,
    ) -> None:
        """Update tokens in memory and persist them without triggering a reload."""
        super().update(access_token, refresh_token, id_token)
        new_data = dict(self._entry.data)
        new_data[CONF_ACCESS_TOKEN] = self.access_token
        new_data[CONF_REFRESH_TOKEN] = self.refresh_token
        new_data[CONF_ID_TOKEN] = self.id_token
        new_data[CONF_DEVICE_ID] = self.device_id
        self._hass.config_entries.async_update_entry(self._entry, data=new_data)


@dataclass
class SveaSolarFastData:
    """Fast-poll and WebSocket-pushed state snapshot."""

    my_system: MySystem = field(default_factory=MySystem)
    locations_info: dict[str, LocationInfo] = field(default_factory=dict)
    solar_assets: dict[str, SolarAssetDetails] = field(default_factory=dict)
    power_flows: dict[str, LocationPowerFlow] = field(default_factory=dict)
    batteries: dict[str, BatteryDetails] = field(default_factory=dict)
    battery_forecasts: dict[str, BatteryForecast] = field(default_factory=dict)
    vehicles: dict[str, VehicleDetails] = field(default_factory=dict)
    ev_chargers: dict[str, EvChargerDetails] = field(default_factory=dict)
    ev_charger_summaries: dict[str, EvChargerSummary] = field(default_factory=dict)
    heat_pumps: dict[str, HeatPumpDetails] = field(default_factory=dict)
    badges: dict[str, HomeBadge] = field(default_factory=dict)


@dataclass
class SveaSolarSlowData:
    """Slow-poll financial, pricing, and overview state snapshot."""

    spot_prices: dict[str, LocationSpotPrice] = field(default_factory=dict)
    peak_fees: dict[str, PeakFee] = field(default_factory=dict)
    economy: EconomySummary | None = None
    performance_overview: dict[str, LocationPerformanceOverview] = field(
        default_factory=dict
    )
    invoices: list[EnergyInvoice] = field(default_factory=list)


def _deduplicate_ev_chargers(my_system: MySystem) -> dict[str, EvChargerSummary]:
    """Deduplicate EV chargers across location-scoped and top-level lists."""
    chargers: dict[str, EvChargerSummary] = {}
    for charger in my_system.ev_chargers:
        chargers[charger.id] = charger
    for location in my_system.locations:
        for charger in location.ev_chargers:
            chargers[charger.id] = charger
    return chargers


class SveaSolarFastCoordinator(DataUpdateCoordinator[SveaSolarFastData]):
    """Coordinator for fast polling and live WebSocket push updates."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        api: SveaSolarAPI,
    ) -> None:
        """Initialize the fast coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN}_fast",
            update_interval=FAST_POLL_INTERVAL,
        )
        self.api = api
        self._entry = entry
        self._ws_tasks: dict[str, asyncio.Task[None]] = {}
        self._ws_started = False
        self._stopping = False
        self.data = SveaSolarFastData()

    async def _async_setup(self) -> None:
        """Fetch initial system inventory and static metadata."""
        my_system = await self.async_call_with_relogin(self.api.async_get_my_system)
        locations_info: dict[str, LocationInfo] = {}
        solar_assets: dict[str, SolarAssetDetails] = {}

        try:
            locs = await self.api.async_get_locations()
            locations_info = {loc.id: loc for loc in locs}
        except AuthenticationError:
            raise
        except (SveaSolarError, ClientError, TimeoutError) as err:
            _LOGGER.warning("Could not fetch location metadata: %s", err)

        solar_ids = [
            solar.id for location in my_system.locations for solar in location.solar
        ]
        if solar_ids:
            results = await asyncio.gather(
                *(self.api.async_get_solar_asset(sid) for sid in solar_ids),
                return_exceptions=True,
            )
            for sid, result in zip(solar_ids, results, strict=True):
                if isinstance(result, SolarAssetDetails):
                    solar_assets[sid] = result
                elif isinstance(result, AuthenticationError):
                    raise result
                elif isinstance(result, BaseException):
                    _LOGGER.warning("Could not fetch solar asset %s: %s", sid, result)

        self.data = SveaSolarFastData(
            my_system=my_system,
            locations_info=locations_info,
            solar_assets=solar_assets,
            ev_charger_summaries=_deduplicate_ev_chargers(my_system),
        )

    async def _async_update_data(self) -> SveaSolarFastData:
        """Poll system inventory, live power flows, and all asset details."""
        try:
            return await self.async_call_with_relogin(self._async_fetch_all)
        except AuthenticationError as err:
            raise ConfigEntryAuthFailed(
                "Svea Solar authentication failed; please re-authenticate"
            ) from err
        except (SveaSolarError, ClientError, TimeoutError) as err:
            raise UpdateFailed(
                f"Error communicating with Svea Solar API: {err}"
            ) from err

    async def _async_fetch_all(self) -> SveaSolarFastData:
        current = self.data
        my_system = await self.api.async_get_my_system()
        ev_charger_summaries = _deduplicate_ev_chargers(my_system)

        battery_ids = [
            loc.battery.id for loc in my_system.locations if loc.battery is not None
        ]
        ev_ids = [ev.id for ev in my_system.electric_vehicles]
        charger_ids = list(ev_charger_summaries.keys())
        heat_pump_ids = [hp.id for loc in my_system.locations for hp in loc.heat_pumps]

        power_flows = dict(current.power_flows)
        try:
            flows = await self.api.async_get_live_power_flow()
            power_flows = {flow.id: flow for flow in flows}
        except AuthenticationError:
            raise
        except (SveaSolarError, ClientError, TimeoutError) as err:
            _LOGGER.warning("Could not fetch live power flow: %s", err)

        batteries = await self._gather_into_dict(
            battery_ids,
            self.api.async_get_battery,
            current.batteries,
            "battery",
        )
        battery_forecasts = await self._gather_into_dict(
            battery_ids,
            self.api.async_get_battery_forecast,
            current.battery_forecasts,
            "battery forecast",
        )
        vehicles = await self._gather_into_dict(
            ev_ids,
            self.api.async_get_ev_details,
            current.vehicles,
            "electric vehicle",
        )
        ev_chargers = await self._gather_into_dict(
            charger_ids,
            self.api.async_get_ev_charger_details,
            current.ev_chargers,
            "EV charger",
        )
        heat_pumps = await self._gather_into_dict(
            heat_pump_ids,
            self.api.async_get_heat_pump,
            current.heat_pumps,
            "heat pump",
        )

        return replace(
            current,
            my_system=my_system,
            power_flows=power_flows,
            batteries=batteries,
            battery_forecasts=battery_forecasts,
            vehicles=vehicles,
            ev_chargers=ev_chargers,
            ev_charger_summaries=ev_charger_summaries,
            heat_pumps=heat_pumps,
        )

    async def _gather_into_dict[T](
        self,
        ids: list[str],
        fetcher: Callable[[str], Awaitable[T]],
        previous: dict[str, T],
        label: str,
    ) -> dict[str, T]:
        if not ids:
            return {}
        results = await asyncio.gather(
            *(fetcher(item_id) for item_id in ids),
            return_exceptions=True,
        )
        updated: dict[str, T] = {}
        for item_id, result in zip(ids, results, strict=True):
            if isinstance(result, asyncio.CancelledError):
                raise result
            if isinstance(result, AuthenticationError):
                raise result
            if isinstance(result, BaseException):
                _LOGGER.warning("Failed to fetch %s %s: %s", label, item_id, result)
                if item_id in previous:
                    updated[item_id] = previous[item_id]
                continue
            updated[item_id] = result
        return updated

    async def async_call_with_relogin[T](self, func: Callable[[], Awaitable[T]]) -> T:
        """Execute an API call, retrying once after email/password re-login on 401."""
        try:
            return await func()
        except AuthenticationError:
            username = self._entry.data.get(CONF_USERNAME)
            password = self._entry.data.get(CONF_PASSWORD)
            if not username or not password:
                raise
            _LOGGER.info("Token refresh unauthorized; attempting credential re-login")
            await self.api.async_login(username, password)
            return await func()

    # ------------------------------------------------------------------
    # Immediate mutation cache helpers
    # ------------------------------------------------------------------

    def update_vehicle(self, vehicle: VehicleDetails) -> None:
        """Update cached EV details immediately after a control action."""
        vehicles = dict(self.data.vehicles)
        vehicles[vehicle.id] = vehicle
        self.async_set_updated_data(replace(self.data, vehicles=vehicles))

    def update_heat_pump(self, heat_pump: HeatPumpDetails) -> None:
        """Update cached heat pump details immediately after a control action."""
        heat_pumps = dict(self.data.heat_pumps)
        heat_pumps[heat_pump.id] = heat_pump
        self.async_set_updated_data(replace(self.data, heat_pumps=heat_pumps))

    async def async_refresh_battery(self, battery_id: str) -> None:
        """Refresh a single battery immediately after mode update."""
        battery = await self.async_call_with_relogin(
            lambda: self.api.async_get_battery(battery_id)
        )
        batteries = dict(self.data.batteries)
        batteries[battery.id] = battery
        self.async_set_updated_data(replace(self.data, batteries=batteries))

    # ------------------------------------------------------------------
    # WebSocket management
    # ------------------------------------------------------------------

    def start_websockets(self) -> None:
        """Start background WebSocket listener tasks."""
        if self._ws_started:
            return
        self._ws_started = True
        self._stopping = False

        self._ws_tasks["home_badges"] = self._entry.async_create_background_task(
            self.hass,
            self._async_ws_loop(
                "home_badges",
                lambda on_connected: self.api.async_listen_home_badges(
                    self._handle_badges_message,
                    connected_callback=on_connected,
                ),
            ),
            name=f"{DOMAIN}_ws_home_badges",
        )

        if any(flow.websocket_supported for flow in self.data.power_flows.values()):
            self._ws_tasks["power_flow"] = self._entry.async_create_background_task(
                self.hass,
                self._async_ws_loop(
                    "power_flow",
                    lambda on_connected: self.api.async_listen_live_power_flow(
                        self._handle_power_flow_message,
                        connected_callback=on_connected,
                    ),
                ),
                name=f"{DOMAIN}_ws_power_flow",
            )

        def _make_ev_connector(
            ev_id: str,
        ) -> Callable[[Callable[[], None]], Awaitable[None]]:
            async def _connect(on_connected: Callable[[], None]) -> None:
                await self.api.async_listen_ev_details(
                    ev_id,
                    self._handle_ev_message,
                    connected_callback=on_connected,
                )

            return _connect

        for ev in self.data.my_system.electric_vehicles:
            task_key = f"ev_{ev.id}"
            self._ws_tasks[task_key] = self._entry.async_create_background_task(
                self.hass,
                self._async_ws_loop(task_key, _make_ev_connector(ev.id)),
                name=f"{DOMAIN}_ws_{task_key}",
            )

        async def _stop_on_shutdown(_: Event) -> None:
            await self.async_stop_websockets()

        self._entry.async_on_unload(
            self.hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, _stop_on_shutdown)
        )
        self._entry.async_on_unload(self.async_stop_websockets)

    async def async_stop_websockets(self) -> None:
        """Cancel all WebSocket listener tasks and close active sockets."""
        self._stopping = True
        tasks = list(self._ws_tasks.values())
        self._ws_tasks.clear()
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        await self.api.async_disconnect_websockets()
        self._ws_started = False

    async def _async_ws_loop(
        self,
        name: str,
        connector: Callable[[Callable[[], None]], Awaitable[None]],
    ) -> None:
        delay = WS_RECONNECT_INITIAL_DELAY
        relogin_attempted = False

        def _on_connected() -> None:
            nonlocal delay, relogin_attempted
            delay = WS_RECONNECT_INITIAL_DELAY
            relogin_attempted = False
            _LOGGER.debug("Svea Solar WebSocket %s connected", name)

        while not self._stopping:
            try:
                await connector(_on_connected)
                if not self._stopping:
                    await asyncio.sleep(WS_RECONNECT_INITIAL_DELAY)
            except asyncio.CancelledError:
                _LOGGER.debug("Svea Solar WebSocket %s cancelled", name)
                raise
            except WebsocketTimeoutError:
                _LOGGER.debug("Svea Solar WebSocket %s timed out; reconnecting", name)
                continue
            except AuthenticationError as err:
                if not relogin_attempted:
                    relogin_attempted = True
                    username = self._entry.data.get(CONF_USERNAME)
                    password = self._entry.data.get(CONF_PASSWORD)
                    if username and password:
                        try:
                            _LOGGER.warning(
                                "WebSocket %s auth failed; attempting re-login", name
                            )
                            await self.api.async_login(username, password)
                            continue
                        except (AuthenticationError, ClientError, TimeoutError):
                            pass
                _LOGGER.error(
                    "WebSocket %s authentication failed; starting reauth: %s",
                    name,
                    err,
                )
                self._entry.async_start_reauth(self.hass)
                return
            except (WebsocketError, ClientError, TimeoutError, OSError) as err:
                _LOGGER.warning(
                    "WebSocket %s error: %s; retrying in %.0fs", name, err, delay
                )
                await asyncio.sleep(delay)
                delay = min(delay * 2, WS_RECONNECT_MAX_DELAY)
            except Exception:  # noqa: BLE001
                _LOGGER.exception(
                    "Unexpected WebSocket %s error; retrying in %.0fs", name, delay
                )
                await asyncio.sleep(delay)
                delay = min(delay * 2, WS_RECONNECT_MAX_DELAY)

    def _handle_badges_message(self, msg: Any) -> None:
        badges = dict(self.data.badges)
        for badge in msg.data:
            badges[badge.id] = badge
        self.async_set_updated_data(replace(self.data, badges=badges))

    def _handle_power_flow_message(self, msg: Any) -> None:
        flow: LocationPowerFlow = msg.data
        power_flows = dict(self.data.power_flows)
        power_flows[flow.id] = flow
        self.async_set_updated_data(replace(self.data, power_flows=power_flows))

    def _handle_ev_message(self, msg: Any) -> None:
        vehicle: VehicleDetails = msg.data
        vehicles = dict(self.data.vehicles)
        vehicles[vehicle.id] = vehicle
        self.async_set_updated_data(replace(self.data, vehicles=vehicles))


class SveaSolarSlowCoordinator(DataUpdateCoordinator[SveaSolarSlowData]):
    """Coordinator for spot prices, peak fees, economy, and overview."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        api: SveaSolarAPI,
        fast_coordinator: SveaSolarFastCoordinator,
    ) -> None:
        """Initialize the slow coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN}_slow",
            update_interval=SLOW_POLL_INTERVAL,
        )
        self.api = api
        self._fast_coordinator = fast_coordinator
        self.data = SveaSolarSlowData()

    async def _async_update_data(self) -> SveaSolarSlowData:
        """Fetch pricing, peak fee, economy, performance, and invoice data."""
        try:
            return await self._fast_coordinator.async_call_with_relogin(
                self._async_fetch_slow_data
            )
        except AuthenticationError as err:
            raise ConfigEntryAuthFailed("Svea Solar authentication failed") from err

    async def _async_fetch_slow_data(self) -> SveaSolarSlowData:
        spot_prices: dict[str, LocationSpotPrice] = dict(self.data.spot_prices)
        peak_fees: dict[str, PeakFee] = dict(self.data.peak_fees)
        economy: EconomySummary | None = self.data.economy
        performance_overview: dict[str, LocationPerformanceOverview] = dict(
            self.data.performance_overview
        )
        invoices: list[EnergyInvoice] = list(self.data.invoices)

        try:
            prices = await self.api.async_get_spot_prices()
            spot_prices = {item.id: item for item in prices}
        except AuthenticationError:
            raise
        except (SveaSolarError, ClientError, TimeoutError) as err:
            _LOGGER.warning("Could not fetch spot prices: %s", err)

        month_str = dt_util.now().date().replace(day=1).isoformat()
        for loc in self._fast_coordinator.data.my_system.locations:
            try:
                peak_fees[loc.id] = await self.api.async_get_peak_fee(loc.id, month_str)
            except NotFoundError:
                peak_fees.pop(loc.id, None)
            except AuthenticationError:
                raise
            except (SveaSolarError, ClientError, TimeoutError) as err:
                _LOGGER.debug(
                    "Could not fetch peak fee for location %s: %s", loc.id, err
                )

        try:
            economy = await self.api.async_get_economy()
        except (BadRequestError, NotFoundError):
            economy = None
        except AuthenticationError:
            raise
        except (SveaSolarError, ClientError, TimeoutError) as err:
            _LOGGER.warning("Could not fetch economy summary: %s", err)

        try:
            overviews = await self.api.async_get_performance_overview()
            performance_overview = {item.location_id: item for item in overviews}
        except NotFoundError:
            performance_overview = {}
        except AuthenticationError:
            raise
        except (SveaSolarError, ClientError, TimeoutError) as err:
            _LOGGER.warning("Could not fetch performance overview: %s", err)

        try:
            invoices = await self.api.async_get_energy_invoices()
        except NotFoundError:
            invoices = []
        except AuthenticationError:
            raise
        except (SveaSolarError, ClientError, TimeoutError) as err:
            _LOGGER.warning("Could not fetch energy invoices: %s", err)

        return SveaSolarSlowData(
            spot_prices=spot_prices,
            peak_fees=peak_fees,
            economy=economy,
            performance_overview=performance_overview,
            invoices=invoices,
        )
