"""Sleep diary for one or more children, shared by all users of Home Assistant."""

from __future__ import annotations

from datetime import datetime
import hashlib
from pathlib import Path

from homeassistant.components import frontend, panel_custom
from homeassistant.components.http import StaticPathConfig
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.event import async_track_time_change
from homeassistant.helpers.typing import ConfigType
import voluptuous as vol

from . import reminders, websocket
from .const import (
    CONF_CHILD,
    CONF_CHILD_NAME,
    DATA_PANEL,
    DOMAIN,
    KINDS,
    NAME,
    PANEL_COMPONENT,
    PANEL_ICON,
    PANEL_URL_PATH,
    STATIC_URL,
)
from .export import ExportView
from .manager import SleepDiary, SleepDiaryConfigEntry, SleepError

PLATFORMS = [Platform.SENSOR, Platform.SWITCH]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

FRONTEND_DIR = Path(__file__).parent / "frontend"
PANEL_FILE = "sleep-diary-panel.js"

ADD_ENTRY_SCHEMA = vol.Schema(
    {
        vol.Optional(CONF_CHILD): cv.string,
        vol.Required("start"): cv.datetime,
        vol.Required("end"): cv.datetime,
        vol.Optional("kind"): vol.In(KINDS),
        vol.Optional("note", default=""): cv.string,
    }
)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Set up the parts that all children share."""
    # The diaries of the loaded children by the id of their config entry
    hass.data[DOMAIN] = {}
    digest = await hass.async_add_executor_job(
        lambda: hashlib.sha256((FRONTEND_DIR / PANEL_FILE).read_bytes()).hexdigest()[:12]
    )
    hass.data[DATA_PANEL] = {"shown": False, "url": f"{STATIC_URL}/{PANEL_FILE}?v={digest}"}

    websocket.async_register(hass)
    reminders.async_listen(hass)
    await hass.http.async_register_static_paths([StaticPathConfig(STATIC_URL, str(FRONTEND_DIR), False)])
    hass.http.register_view(ExportView())

    async def add_entry(call: ServiceCall) -> None:
        diaries: dict[str, SleepDiary] = hass.data[DOMAIN]
        data = call.data
        if (child := data.get(CONF_CHILD)) is None:
            if len(diaries) > 1:
                raise SleepError("child_missing")
            child = next(iter(diaries), "")
        if (diary := diaries.get(child)) is None:
            raise SleepError("not_loaded")
        await diary.async_add(call.context.user_id, data["start"], data["end"], data.get("kind"), data["note"])

    hass.services.async_register(DOMAIN, "add_entry", add_entry, ADD_ENTRY_SCHEMA)
    return True


async def _async_update_panel(hass: HomeAssistant) -> None:
    """Show the panel as long as one child wants it."""
    panel = hass.data[DATA_PANEL]
    wanted = any(diary.in_panel for diary in hass.data[DOMAIN].values())
    if wanted == panel["shown"]:
        return
    panel["shown"] = wanted
    if not wanted:
        frontend.async_remove_panel(hass, PANEL_URL_PATH, warn_if_unknown=False)
        return
    await panel_custom.async_register_panel(
        hass,
        webcomponent_name=PANEL_COMPONENT,
        frontend_url_path=PANEL_URL_PATH,
        module_url=panel["url"],
        sidebar_title=NAME,
        sidebar_icon=PANEL_ICON,
        require_admin=False,
        config={},
    )


async def async_setup_entry(hass: HomeAssistant, entry: SleepDiaryConfigEntry) -> bool:
    """Set up the diary of one child."""
    diary = SleepDiary(hass, entry)
    await diary.async_load()
    entry.runtime_data = diary
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    hass.data[DOMAIN][entry.entry_id] = diary
    await _async_update_panel(hass)

    async def every_minute(now: datetime) -> None:
        """Durations grow, suggestions depend on the time and a new day starts at midnight."""
        await diary.async_check_messages()
        diary.async_notify()

    entry.async_on_unload(async_track_time_change(hass, every_minute, second=0))
    entry.async_on_unload(entry.add_update_listener(_async_options_changed))
    # Panels that are already open
    diary.async_notify()
    return True


async def _async_options_changed(hass: HomeAssistant, entry: SleepDiaryConfigEntry) -> None:
    title = f"{NAME} {entry.options[CONF_CHILD_NAME]}"
    if entry.title != title:
        # Calls this listener again, which then reloads.
        hass.config_entries.async_update_entry(entry, title=title)
        return
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: SleepDiaryConfigEntry) -> bool:
    """Unload. The entries stay in the storage, also when the child is removed."""
    if unloaded := await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        hass.data[DOMAIN].pop(entry.entry_id, None)
        await _async_update_panel(hass)
        entry.runtime_data.async_notify()
    return unloaded
