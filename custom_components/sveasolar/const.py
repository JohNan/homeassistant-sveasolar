"""Constants for the Svea Solar integration."""

from datetime import timedelta

from homeassistant.const import Platform

DOMAIN = "sveasolar"
CONFIG_FLOW_TITLE = "Svea Solar"

CONF_REFRESH_TOKEN = "refresh_token"
CONF_ID_TOKEN = "id_token"
CONF_DEVICE_ID = "device_id"

FAST_POLL_INTERVAL = timedelta(seconds=60)
SLOW_POLL_INTERVAL = timedelta(minutes=15)

WS_RECONNECT_INITIAL_DELAY = 2.0
WS_RECONNECT_MAX_DELAY = 60.0

BATTERY_MODE_TO_OPTION: dict[str, str] = {
    "SmartMode": "smart_mode",
    "SelfConsumption": "self_consumption",
}
OPTION_TO_BATTERY_MODE: dict[str, str] = {
    v: k for k, v in BATTERY_MODE_TO_OPTION.items()
}

PLATFORMS: list[Platform] = [
    Platform.BINARY_SENSOR,
    Platform.CLIMATE,
    Platform.NUMBER,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.SWITCH,
    Platform.TIME,
]
