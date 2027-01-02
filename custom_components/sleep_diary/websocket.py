"""WebSocket API of the panel, open to every user of Home Assistant."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import timedelta
from functools import wraps
from typing import Any

from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.util import dt as dt_util
import voluptuous as vol

from .const import DOMAIN, KINDS, SIGNAL_UPDATED
from .manager import SleepDiary, SleepError

MAX_DAYS = 100

_MINUTES_AGO = {vol.Optional("minutes_ago"): vol.All(int, vol.Range(min=0, max=720))}
_KIND = vol.Any(None, vol.In(KINDS))
_NOTE = vol.All(cv.string, vol.Length(max=500))
_END = vol.Any(None, cv.datetime)
_BREAKS = vol.All([{vol.Required("start"): cv.datetime, vol.Required("end"): _END}], vol.Length(max=50))

type Handler = Callable[[SleepDiary, dict[str, Any], str], Awaitable[Any]]


def _command(name: str, schema: dict[Any, Any]) -> Callable[[Handler], Any]:
    """Make a websocket command of a handler that gets the diary, the message and the user id."""

    def decorator(func: Handler) -> Any:
        @wraps(func)
        async def wrapper(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
            try:
                if (diary := hass.data[DOMAIN].get(msg["child"])) is None:
                    raise SleepError("not_loaded")
                result = await func(diary, msg, connection.user.id)
            except SleepError as err:
                connection.send_error(
                    msg["id"],
                    err.code,
                    str(err),
                    translation_key=err.translation_key,
                    translation_domain=err.translation_domain,
                    translation_placeholders=err.translation_placeholders,
                )
                return
            connection.send_result(msg["id"], result)

        return websocket_api.websocket_command(
            {vol.Required("type"): f"{DOMAIN}/{name}", vol.Required("child"): str, **schema}
        )(websocket_api.async_response(wrapper))

    return decorator


def _when(msg: dict[str, Any]) -> Any:
    ago = msg.get("minutes_ago")
    return dt_util.utcnow() - timedelta(minutes=ago) if ago else None


@_command("start", _MINUTES_AGO)
async def ws_start(diary: SleepDiary, msg: dict[str, Any], user_id: str) -> None:
    """Start the sleep."""
    await diary.async_start(user_id, _when(msg))


@_command("stop", _MINUTES_AGO)
async def ws_stop(diary: SleepDiary, msg: dict[str, Any], user_id: str) -> dict[str, bool]:
    """Stop the sleep."""
    return {"saved": await diary.async_stop(user_id, _when(msg))}


@_command("alarm", {vol.Required("minutes"): vol.Any(None, vol.All(int, vol.Range(min=1, max=1440)))})
async def ws_alarm(diary: SleepDiary, msg: dict[str, Any], user_id: str) -> None:
    """Message after so many minutes of sleep, or none."""
    await diary.async_set_alarm(msg["minutes"])


@_command("break", {vol.Required("awake"): bool})
async def ws_break(diary: SleepDiary, msg: dict[str, Any], user_id: str) -> None:
    """Shortly awake during the sleep, or asleep again."""
    await diary.async_break(user_id, msg["awake"])


@_command(
    "add",
    {
        vol.Required("start"): cv.datetime,
        vol.Required("end"): _END,
        vol.Optional("kind", default=None): _KIND,
        vol.Optional("note", default=""): _NOTE,
        vol.Optional("breaks", default=[]): _BREAKS,
    },
)
async def ws_add(diary: SleepDiary, msg: dict[str, Any], user_id: str) -> dict[str, str]:
    """Add a sleep by hand; without end the child is still asleep."""
    return {"id": await diary.async_add(user_id, msg["start"], msg["end"], msg["kind"], msg["note"], msg["breaks"])}


@_command(
    "update",
    {
        vol.Required("entry_id"): cv.string,
        vol.Optional("start"): cv.datetime,
        vol.Optional("end"): _END,
        vol.Optional("kind"): _KIND,
        vol.Optional("note"): _NOTE,
        vol.Optional("breaks"): _BREAKS,
    },
)
async def ws_update(diary: SleepDiary, msg: dict[str, Any], user_id: str) -> None:
    """Change a sleep; only the given fields."""
    changes = {key: msg[key] for key in ("start", "end", "kind", "note", "breaks") if key in msg}
    await diary.async_update(user_id, msg["entry_id"], changes)


@_command("delete", {vol.Required("entry_id"): cv.string})
async def ws_delete(diary: SleepDiary, msg: dict[str, Any], user_id: str) -> None:
    """Delete a sleep."""
    await diary.async_delete(msg["entry_id"])


@_command(
    "days",
    {
        vol.Required("count"): vol.All(int, vol.Range(min=1, max=MAX_DAYS)),
        # Days before today that are left out
        vol.Optional("skip", default=0): vol.All(int, vol.Range(min=0, max=36500)),
    },
)
async def ws_days(diary: SleepDiary, msg: dict[str, Any], user_id: str) -> dict[str, Any]:
    """Figures and entries per day."""
    last = dt_util.now().date() - timedelta(days=msg["skip"])
    return diary.days(last - timedelta(days=msg["count"] - 1), last)


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/subscribe"})
@callback
def ws_subscribe(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Send all children now and after every change, so all open panels stay the same."""

    @callback
    def send(_entry_id: str | None = None) -> None:
        diaries: dict[str, SleepDiary] = hass.data[DOMAIN]
        connection.send_event(
            msg["id"],
            {
                "children": [
                    diaries[entry.entry_id].overview()
                    for entry in hass.config_entries.async_entries(DOMAIN)
                    if entry.entry_id in diaries and diaries[entry.entry_id].in_panel
                ]
            },
        )

    connection.subscriptions[msg["id"]] = async_dispatcher_connect(hass, SIGNAL_UPDATED, send)
    connection.send_result(msg["id"])
    send()


@callback
def async_register(hass: HomeAssistant) -> None:
    """Register all commands."""
    for command in (ws_start, ws_stop, ws_alarm, ws_break, ws_add, ws_update, ws_delete, ws_days, ws_subscribe):
        websocket_api.async_register_command(hass, command)
