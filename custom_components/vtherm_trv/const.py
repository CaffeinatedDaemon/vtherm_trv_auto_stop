"""Constants of the VTherm TRV Guard integration."""

from __future__ import annotations

from homeassistant.const import Platform

DOMAIN = "vtherm_trv"
VTHERM_DOMAIN = "versatile_thermostat"

PLATFORMS: list[Platform] = [
    Platform.SWITCH,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.NUMBER,
    Platform.BUTTON,
    Platform.BINARY_SENSOR,
]

CONF_THERMOSTATS = "thermostats"
CONF_STOP_MARGIN = "stop_margin"
CONF_RESTART_GAP = "restart_gap"
CONF_PARK_TEMPERATURE = "park_temperature"
CONF_Z2M_FILTER = "z2m_vote_filter"
CONF_Z2M_BASE_TOPIC = "z2m_base_topic"
DEFAULT_Z2M_BASE_TOPIC = "zigbee2mqtt"

DEFAULT_STOP_MARGIN = 0.0
DEFAULT_RESTART_GAP = 0.3
# Used only when neither the option nor the TRV's own min_temp is available.
FALLBACK_PARK_TEMPERATURE = 5.0

STORAGE_KEY = f"{DOMAIN}.owned"
DATA_STORE = "store"
DATA_OWNED = "owned"
DATA_Z2M = "z2m_applied"
DATA_STATIC = "static_registered"
DATA_UI_PLUGIN = "ui_plugin_registered"
STORAGE_VERSION = 1

# A TRV setpoint is re-parked at most this often, so a TRV that refuses or
# rounds the value cannot cause a command storm.
PARK_RESEND_MIN_SEC = 60
# Periodic re-evaluation: keeps the score and the switch delay moving when the
# room temperature is stable, and catches anything missed (restart, refused call).
REEVALUATE_INTERVAL_SEC = 60
# Delay before retrying a failed hold or release.
RETRY_DELAY_SEC = 60

# Dashboard UI plugin: served from the integration, declared only when the
# Versatile Thermostat dashboard is installed.
DASHBOARD_DOMAIN = "vtherm_dashboard"
DASHBOARD_VERSION = ">=0.1.0-0,<1.0"
UI_PLUGIN_ID = DOMAIN
STATIC_URL = f"/{DOMAIN}_static"

SIGNAL_GUARD_UPDATED = f"{DOMAIN}_updated_{{}}"

# Attributes published by Versatile Thermostat on its climate entity
ATTR_REQUESTED_STATE = "requested_state"
ATTR_SPECIFIC_STATES = "specific_states"
ATTR_INHIBITION = "inhibition"
ATTR_OVER_CLIMATE = "vtherm_over_climate"
ATTR_UNDERLYING_ENTITIES = "underlying_entities"
ATTR_IS_OVER_CLIMATE = "is_over_climate"
