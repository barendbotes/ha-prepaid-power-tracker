"""Constants for the Prepaid Power Tracker integration."""

from __future__ import annotations

DOMAIN = "prepaid_power_tracker"
VERSION = "1.1.1"

STORAGE_KEY = f"{DOMAIN}.storage"
STORAGE_VERSION = 1

FRONTEND_URL_BASE = f"/{DOMAIN}"
CARD_FILENAME = "prepaid-power-tracker-card.js"
CARD_URL = f"{FRONTEND_URL_BASE}/{CARD_FILENAME}"

# Config keys
CONF_HOUSEHOLD_1_NAME = "household_1_name"
CONF_HOUSEHOLD_1_POWER_ENTITY = "household_1_power_entity"
CONF_HOUSEHOLD_1_INITIAL_UNITS = "household_1_initial_units"
CONF_HOUSEHOLD_1_USER_ID = "household_1_user_id"

CONF_HOUSEHOLD_2_NAME = "household_2_name"
CONF_HOUSEHOLD_2_POWER_ENTITY = "household_2_power_entity"
CONF_HOUSEHOLD_2_INITIAL_UNITS = "household_2_initial_units"
CONF_HOUSEHOLD_2_USER_ID = "household_2_user_id"

CONF_CURRENCY = "currency"
CONF_LOW_BALANCE_THRESHOLD = "low_balance_threshold"

# Defaults
DEFAULT_HOUSEHOLD_1_NAME = "Household 1"
DEFAULT_HOUSEHOLD_2_NAME = "Household 2"
DEFAULT_CURRENCY = "R"
DEFAULT_LOW_BALANCE_THRESHOLD = 50.0

# Household internal IDs
HOUSEHOLD_1_ID = "household_1"
HOUSEHOLD_2_ID = "household_2"
HOUSEHOLD_IDS = (HOUSEHOLD_1_ID, HOUSEHOLD_2_ID)

# Voucher statuses
STATUS_PENDING = "pending"
STATUS_LOADED = "loaded"
VOUCHER_STATUSES = (STATUS_PENDING, STATUS_LOADED)

# Services
SERVICE_RECORD_PURCHASE = "record_purchase"
SERVICE_MARK_VOUCHER_LOADED = "mark_voucher_loaded"
SERVICE_DELETE_PURCHASE = "delete_purchase"
SERVICE_CALIBRATE_METER = "calibrate_meter"
SERVICE_SET_BALANCE = "set_balance"

# Events
EVENT_VOUCHER_PENDING = f"{DOMAIN}_voucher_pending"
EVENT_VOUCHER_LOADED = f"{DOMAIN}_voucher_loaded"

# Service fields
ATTR_HOUSEHOLD = "household"
ATTR_UNITS = "units"
ATTR_COST = "cost"
ATTR_NOTE = "note"
ATTR_TOKEN = "token"
ATTR_STATUS = "status"
ATTR_PURCHASE_ID = "purchase_id"
ATTR_ACTUAL_METER_UNITS = "actual_meter_units"
ATTR_SPLIT_MODE = "split_mode"

SPLIT_MODE_PROPORTIONAL = "proportional"
SPLIT_MODE_EQUAL = "equal"

# Integration safety caps
MAX_INTEGRATION_GAP_SECONDS = 300  # 5m cap (heartbeat is 60s) to prevent phantom blackout spikes
MAX_LEDGER_ENTRIES = 200
HEARTBEAT_INTERVAL_SECONDS = 60
