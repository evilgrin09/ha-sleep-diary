"""Constants of the sleep diary."""

DOMAIN = "sleep_diary"
NAME = "Schlaftagebuch"

CONF_CHILD = "child"
DATA_PANEL = f"{DOMAIN}_panel"

CONF_CHILD_NAME = "child_name"
CONF_NIGHT_START = "night_start"
CONF_NIGHT_END = "night_end"
CONF_SHOW_PANEL = "show_panel"
CONF_BIRTH_DATE = "birth_date"
CONF_SUGGESTIONS = "suggestions"
CONF_NOTIFY = "notify_targets"
CONF_NAP_ALARM = "nap_alarm"
CONF_NAP_LIMIT = "nap_limit"
CONF_NIGHT_LIMIT = "night_limit"

DEFAULT_NIGHT_START = "19:00:00"
DEFAULT_NIGHT_END = "07:00:00"
# Hours after which a sleep without an end was probably forgotten
DEFAULT_NAP_LIMIT = 3
DEFAULT_NIGHT_LIMIT = 13

KIND_NIGHT = "night"
KIND_NAP = "nap"
KINDS = [KIND_NIGHT, KIND_NAP]

STORAGE_KEY = f"{DOMAIN}.entries"
STORAGE_VERSION = 1

SIGNAL_UPDATED = f"{DOMAIN}_updated"

PANEL_COMPONENT = "sleep-diary-panel"
PANEL_ICON = "mdi:sleep"
PANEL_URL_PATH = "schlaftagebuch"
STATIC_URL = f"/{DOMAIN}_static"
