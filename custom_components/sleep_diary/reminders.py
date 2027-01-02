"""Messages to the phones: the alarm of a nap and sleeps that somebody forgot to end."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime, timedelta
import logging
from typing import TYPE_CHECKING, Any

from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.util import dt as dt_util

from .const import DOMAIN, KIND_NAP, NAME, PANEL_URL_PATH
from .logic import Sleep, minutes

if TYPE_CHECKING:
    from .manager import SleepDiary

_LOGGER = logging.getLogger(__name__)

EVENT_ACTION = "mobile_app_notification_action"
# "Shortly awake" for so long: the child probably got up.
BREAK_LIMIT = timedelta(minutes=60)
REPEAT = timedelta(minutes=60)
MAX_REMINDERS = 3
SNOOZE = 15
# No other message directly after the alarm
AFTER_ALARM = timedelta(minutes=30)

TEXTS = {
    "de": {
        "alarm_title": "{child} schläft noch",
        "alarm": "Schläft seit {start} Uhr ({duration}). Langsam wecken?",
        "sleep_title": "Schläft {child} noch?",
        "sleep": "Der Schlaf läuft seit {start} Uhr ({duration}). Stopp vergessen?",
        "break_title": "Ist {child} aufgestanden?",
        "break": "Seit {start} Uhr als „kurz wach“ erfasst.",
        "stop": "Gerade aufgewacht",
        "later": "In {snooze} Min. erinnern",
        "still": "Schläft noch",
        "edit": "Früher aufgewacht",
        "got_up": "Ist aufgestanden",
        "asleep": "Schläft wieder",
    },
    "en": {
        "alarm_title": "{child} is still asleep",
        "alarm": "Asleep since {start} ({duration}). Time to wake up gently?",
        "sleep_title": "Is {child} still asleep?",
        "sleep": "The sleep has been running since {start} ({duration}). Forgot to stop it?",
        "break_title": "Did {child} get up?",
        "break": "Recorded as shortly awake since {start}.",
        "stop": "Just woke up",
        "later": "Remind me in {snooze} min",
        "still": "Still asleep",
        "edit": "Woke up earlier",
        "got_up": "Got up",
        "asleep": "Asleep again",
    },
}
# The last button opens the panel, where the time can be entered.
BUTTONS = {
    "alarm": ("stop", "later"),
    "sleep": ("still", "stop", "edit"),
    "break": ("got_up", "asleep", "edit"),
}


def _duration(value: timedelta, german: bool) -> str:
    total = minutes(value)
    if total < 60:
        return f"{total} {'Min.' if german else 'min'}"
    return f"{total // 60}:{total % 60:02} {'Std.' if german else 'h'}"


def due(diary: SleepDiary, sleep: Sleep, now: datetime) -> str | None:
    """Which message is due now."""
    if sleep.open_break is None and sleep.alarm is not None and not sleep.alarm_done and now >= sleep.alarm_at:
        return "alarm"
    if sleep.reminders >= MAX_REMINDERS or (sleep.remind_at and now < sleep.remind_at):
        return None
    if is_forgotten(diary, sleep, now):
        return "break" if sleep.open_break else "sleep"
    return None


def is_forgotten(diary: SleepDiary, sleep: Sleep, now: datetime) -> bool:
    """Whether the sleep runs for longer than it probably should."""
    if sleep.open_break:
        return now >= sleep.open_break.start + BREAK_LIMIT
    limit = diary.nap_limit if diary.kind(sleep, now) == KIND_NAP else diary.night_limit
    return bool(limit) and now >= sleep.start + limit


async def async_send(diary: SleepDiary, sleep: Sleep, kind: str, now: datetime) -> None:
    """Send one of the messages to all phones of the child."""
    german = diary.hass.config.language.startswith("de")
    texts = TEXTS["de" if german else "en"]
    start = sleep.open_break.start if kind == "break" and sleep.open_break else sleep.start
    values = {
        "child": diary.child,
        "start": f"{dt_util.as_local(start):%H:%M}",
        "duration": _duration(now - start, german),
        "snooze": SNOOZE,
    }
    link = f"/{PANEL_URL_PATH}?child={diary.entry_id}"
    actions = [
        {"action": "URI", "title": texts[name], "uri": link}
        if name == "edit"
        else {"action": f"{DOMAIN}|{name}|{sleep.id}", "title": texts[name].format(**values)}
        for name in BUTTONS[kind]
    ]
    await _async_call(
        diary.hass,
        diary.targets,
        {
            "title": texts[f"{kind}_title"].format(**values),
            "message": texts[kind].format(**values),
            "data": {
                "tag": _tag(diary),
                "group": DOMAIN,
                "actions": actions,
                # iOS uses "url", Android "clickAction"
                "url": link,
                "clickAction": link,
                "push": {"interruption-level": "time-sensitive"},
                "channel": NAME,
                "ttl": 0,
                "priority": "high",
            },
        },
    )


async def async_clear(diary: SleepDiary) -> None:
    """Take the message back from all phones, because it is answered or outdated."""
    apps = [target for target in diary.targets if target.startswith("notify.mobile_app_")]
    await _async_call(diary.hass, apps, {"message": "clear_notification", "data": {"tag": _tag(diary)}})


def _tag(diary: SleepDiary) -> str:
    return f"{DOMAIN}_{diary.entry_id}"


async def _async_call(hass: HomeAssistant, targets: Iterable[str], data: dict[str, Any]) -> None:
    for target in targets:
        try:
            await hass.services.async_call("notify", target.removeprefix("notify."), data, blocking=True)
        except Exception as err:
            _LOGGER.warning("Could not send the message to %s: %s", target, err)


def available_targets(hass: HomeAssistant) -> list[str]:
    """Phones and other notify actions for the settings."""
    return [
        f"notify.{name}"
        for name in sorted(hass.services.async_services_for_domain("notify"))
        if name not in ("notify", "send_message", "persistent_notification")
    ]


@callback
def async_listen(hass: HomeAssistant) -> None:
    """React to the buttons of the messages."""

    async def handle(event: Event) -> None:
        domain, _, rest = str(event.data.get("action", "")).partition("|")
        name, _, sleep_id = rest.partition("|")
        if domain != DOMAIN:
            return
        for diary in list(hass.data[DOMAIN].values()):
            # An old message of a sleep that is already over does nothing.
            if diary.running and diary.running.id == sleep_id:
                await diary.async_answer(event.context.user_id, name)

    hass.bus.async_listen(EVENT_ACTION, handle)
