"""The diary: keeps all entries, checks changes and tells sensors and panels about them."""

from __future__ import annotations

from bisect import insort
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from uuid import uuid4

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from . import logic, reminders, suggest
from .const import (
    CONF_BIRTH_DATE,
    CONF_CHILD_NAME,
    CONF_NAP_ALARM,
    CONF_NAP_LIMIT,
    CONF_NIGHT_END,
    CONF_NIGHT_LIMIT,
    CONF_NIGHT_START,
    CONF_NOTIFY,
    CONF_SHOW_PANEL,
    CONF_SUGGESTIONS,
    DEFAULT_NAP_LIMIT,
    DEFAULT_NIGHT_END,
    DEFAULT_NIGHT_LIMIT,
    DEFAULT_NIGHT_START,
    DOMAIN,
    KIND_NAP,
    SIGNAL_UPDATED,
    STORAGE_KEY,
    STORAGE_VERSION,
)
from .logic import Break, Sleep

MAX_LENGTH = timedelta(hours=24)
END_OF_TIME = datetime.max.replace(tzinfo=UTC)

type SleepDiaryConfigEntry = ConfigEntry[SleepDiary]


class SleepError(ServiceValidationError):
    """A change that is not possible; shown to the user in actions and in the panel."""

    def __init__(self, code: str, **placeholders: str) -> None:
        """Initialize the error."""
        super().__init__(translation_domain=DOMAIN, translation_key=code, translation_placeholders=placeholders or None)
        self.code = code


def to_minute(value: datetime) -> datetime:
    """UTC without seconds; times without zone are local times of Home Assistant."""
    return dt_util.as_utc(value).replace(second=0, microsecond=0)


def _breaks(items: list[dict[str, Any]]) -> list[Break]:
    """Breaks as sent by the panel."""
    return [Break(to_minute(i["start"]), to_minute(i["end"]) if i["end"] else None) for i in items]


class SleepDiary:
    """All sleeps of the child, shared by every user."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        """Initialize the diary."""
        self.hass = hass
        self.child: str = entry.options[CONF_CHILD_NAME]
        self.night = logic.NightTimes(
            time.fromisoformat(entry.options.get(CONF_NIGHT_START, DEFAULT_NIGHT_START)),
            time.fromisoformat(entry.options.get(CONF_NIGHT_END, DEFAULT_NIGHT_END)),
        )
        birth = entry.options.get(CONF_BIRTH_DATE)
        self.birth = date.fromisoformat(birth) if birth else None
        self.suggestions: bool = entry.options.get(CONF_SUGGESTIONS, True)
        self.targets: list[str] = entry.options.get(CONF_NOTIFY, [])
        self.nap_alarm = int(entry.options.get(CONF_NAP_ALARM, 0))
        self.nap_limit = timedelta(hours=entry.options.get(CONF_NAP_LIMIT, DEFAULT_NAP_LIMIT))
        self.night_limit = timedelta(hours=entry.options.get(CONF_NIGHT_LIMIT, DEFAULT_NIGHT_LIMIT))
        # Id of the sleep with a message on the phones
        self._messaged: str | None = None
        self.entry_id = entry.entry_id
        self.in_panel: bool = entry.options.get(CONF_SHOW_PANEL, True)
        # The id is made of the first name of the child. So the entries are found again if the
        # child was removed and is added again, and renaming keeps them as well.
        self._store: Store[dict[str, Any]] = Store(hass, STORAGE_VERSION, f"{STORAGE_KEY}.{entry.unique_id}")
        # Always sorted by start and free of overlaps, so only the last one can be running.
        self.sleeps: list[Sleep] = []
        self.revision = 0
        self._names: dict[str, str] = {}

    async def async_load(self) -> None:
        """Load the entries."""
        data = await self._store.async_load() or {"entries": []}
        self.sleeps = sorted((Sleep.from_dict(item) for item in data["entries"]), key=lambda s: s.start)
        if (running := self.running) and (running.alarm_done or running.reminders):
            self._messaged = running.id
        await self._async_load_names()

    async def _async_load_names(self) -> None:
        self._names = {user.id: user.name or "" for user in await self.hass.auth.async_get_users()}

    async def _async_changed(self) -> None:
        self.revision += 1
        await self._store.async_save({"entries": [sleep.as_dict() for sleep in self.sleeps]})
        await self._async_load_names()
        self.async_notify()
        if self._messaged and (self.running is None or self.running.id != self._messaged):
            self._async_clear_message()

    @callback
    def _async_clear_message(self) -> None:
        self._messaged = None
        self.hass.async_create_task(reminders.async_clear(self))

    @callback
    def async_notify(self) -> None:
        """Tell sensors and open panels to update."""
        async_dispatcher_send(self.hass, SIGNAL_UPDATED, self.entry_id)

    # ---------------------------------------------------------------- changes

    @property
    def running(self) -> Sleep | None:
        """The current sleep."""
        return self.sleeps[-1] if self.sleeps and self.sleeps[-1].end is None else None

    def _get(self, sleep_id: str) -> Sleep:
        for sleep in self.sleeps:
            if sleep.id == sleep_id:
                return sleep
        raise SleepError("not_found")

    def _check(self, start: datetime, end: datetime | None, ignore: Sleep | None = None) -> None:
        now = dt_util.utcnow()
        if start > now or (end and end > now):
            raise SleepError("in_future")
        if end and end <= start:
            raise SleepError("end_before_start")
        if end and end - start > MAX_LENGTH:
            raise SleepError("too_long")
        for other in self.sleeps:
            if other is not ignore and start < (other.end or END_OF_TIME) and other.start < (end or END_OF_TIME):
                first = dt_util.as_local(other.start)
                last = dt_util.as_local(other.end).strftime("%H:%M") if other.end else "…"
                raise SleepError("overlap", other=f"{first:%d.%m. %H:%M} – {last}")

    def _check_breaks(self, breaks: list[Break], start: datetime, end: datetime | None) -> list[Break]:
        """Sorted breaks without those that lasted no minute."""
        now = dt_util.utcnow()
        result = sorted((b for b in breaks if b.end != b.start), key=lambda b: b.start)
        previous = start
        for item in result:
            if item.end is None and (end is not None or item is not result[-1]):
                raise SleepError("break_without_end")
            if (item.end or item.start) > now:
                raise SleepError("in_future")
            if item.end and item.end < item.start:
                raise SleepError("break_end_before_start")
            if item.start < previous or (end and (item.end or item.start) > end):
                raise SleepError("break_outside")
            previous = item.end or item.start
        return result

    async def async_start(self, user_id: str | None, when: datetime | None = None) -> None:
        """The child fell asleep, now or a moment ago."""
        if self.running:
            raise SleepError("already_running")
        start = to_minute(when or dt_util.utcnow())
        self._check(start, None)
        sleep = Sleep(uuid4().hex, start, started_by=user_id)
        self._set_usual_alarm(sleep)
        insort(self.sleeps, sleep, key=lambda s: s.start)
        await self._async_changed()

    async def async_stop(self, user_id: str | None, when: datetime | None = None) -> bool:
        """The child woke up. Returns False if the sleep was dropped because it lasted no minute."""
        if (sleep := self.running) is None:
            raise SleepError("not_running")
        end = to_minute(when or dt_util.utcnow())
        if sleep.open_break:
            # Did not fall asleep again: the sleep ended when the child woke up.
            end = min(end, sleep.open_break.start)
        # Woke up during or before a recorded break, for example with "10 minutes ago"
        end = min([end, *(b.start for b in sleep.breaks if b.end and b.end >= end)])
        if end <= sleep.start:
            if when is not None:
                raise SleepError("end_before_start")
            self.sleeps.remove(sleep)
            await self._async_changed()
            return False
        sleep.breaks = [b for b in sleep.breaks if b.end and b.end < end]
        # No check of the length: waking up can always be recorded, wrong times can be corrected.
        sleep.end, sleep.ended_by = end, user_id
        await self._async_changed()
        return True

    async def async_break(self, user_id: str | None, awake: bool) -> None:
        """The child is shortly awake, or has fallen asleep again. Nothing happens if it already is."""
        if (sleep := self.running) is None:
            raise SleepError("not_running")
        if awake == bool(sleep.open_break):
            return
        now = to_minute(dt_util.utcnow())
        if awake:
            sleep.breaks.append(Break(now))
        elif (item := sleep.open_break) and now > item.start:
            item.end = now
        else:
            sleep.breaks.pop()
        sleep.edited_by = user_id
        await self._async_changed()

    # -------------------------------------------------------- alarm and messages

    def kind(self, sleep: Sleep, now: datetime) -> str:
        """Night sleep or nap."""
        return logic.kind_of(sleep, now, self.night, dt_util.get_default_time_zone())

    def _set_usual_alarm(self, sleep: Sleep) -> None:
        """The alarm of the settings, for naps only."""
        now = dt_util.utcnow()
        if self.nap_alarm and self.targets and self.kind(sleep, now) == KIND_NAP:
            sleep.alarm = self.nap_alarm
            sleep.alarm_done = sleep.alarm_at <= now

    async def async_set_alarm(self, value: int | None) -> None:
        """Send a message so many minutes after falling asleep, None for no alarm."""
        if (sleep := self.running) is None:
            raise SleepError("not_running")
        if value is not None and sleep.start + timedelta(minutes=value) <= dt_util.utcnow():
            raise SleepError("alarm_in_past")
        sleep.alarm, sleep.alarm_done = value, False
        if self._messaged:
            self._async_clear_message()
        await self._async_changed()

    async def async_check_messages(self) -> None:
        """Called every minute: send what is due. Without phones nothing is marked as sent."""
        now = dt_util.utcnow()
        if (sleep := self.running) is None or not self.targets or (kind := reminders.due(self, sleep, now)) is None:
            return
        # Saved before sending, so a restart in between does not repeat the message.
        if kind == "alarm":
            sleep.alarm_done = True
            sleep.remind_at = max(sleep.remind_at or now, now + reminders.AFTER_ALARM)
        else:
            sleep.reminders += 1
            sleep.remind_at = to_minute(now) + reminders.REPEAT
        self._messaged = sleep.id
        await self._async_changed()
        await reminders.async_send(self, sleep, kind, now)

    async def async_answer(self, user_id: str | None, name: str) -> None:
        """A button of a message was tapped."""
        if (sleep := self.running) is None:
            return
        now = dt_util.utcnow()
        if name in ("stop", "got_up"):
            await self.async_stop(user_id)
        elif name == "asleep":
            sleep.reminders, sleep.remind_at = 0, None
            self._async_clear_message()
            await self.async_break(user_id, False)
        elif name == "later":
            await self.async_set_alarm(logic.minutes(now - sleep.start) + reminders.SNOOZE)
        elif name == "still":
            sleep.reminders, sleep.remind_at = 0, to_minute(now) + reminders.REPEAT
            self._async_clear_message()
            await self._async_changed()

    async def async_add(
        self,
        user_id: str | None,
        start: datetime,
        end: datetime | None,
        kind: str | None = None,
        note: str = "",
        breaks: list[dict[str, Any]] | None = None,
    ) -> str:
        """Add a sleep by hand."""
        start, end = to_minute(start), to_minute(end) if end else None
        self._check(start, end)
        checked = self._check_breaks(_breaks(breaks or []), start, end)
        sleep = Sleep(
            uuid4().hex, start, end, kind, note.strip(), True, user_id, user_id if end else None, breaks=checked
        )
        if end is None:
            self._set_usual_alarm(sleep)
        insort(self.sleeps, sleep, key=lambda s: s.start)
        await self._async_changed()
        return sleep.id

    async def async_update(self, user_id: str | None, sleep_id: str, changes: dict[str, Any]) -> None:
        """Change some of start, end, kind, note and breaks."""
        sleep = self._get(sleep_id)
        start = to_minute(changes["start"]) if "start" in changes else sleep.start
        end = sleep.end
        if "end" in changes:
            end = to_minute(changes["end"]) if changes["end"] else None
        if (start, end) != (sleep.start, sleep.end):
            self._check(start, end, ignore=sleep)
        sleep.breaks = self._check_breaks(
            _breaks(changes["breaks"]) if "breaks" in changes else sleep.breaks, start, end
        )
        if end != sleep.end:
            sleep.ended_by = user_id if end else None
            sleep.reminders, sleep.remind_at = 0, None
        sleep.start, sleep.end, sleep.edited_by = start, end, user_id
        sleep.kind = changes.get("kind", sleep.kind)
        sleep.note = changes.get("note", sleep.note).strip()
        self.sleeps.sort(key=lambda s: s.start)
        await self._async_changed()

    async def async_delete(self, sleep_id: str) -> None:
        """Delete a sleep."""
        self.sleeps.remove(self._get(sleep_id))
        await self._async_changed()

    # ---------------------------------------------------------------- figures

    def _public(self, sleep: Sleep, now: datetime) -> dict[str, Any]:
        """An entry for the panel, with names instead of user ids."""
        return {
            "id": sleep.id,
            "start": sleep.start.isoformat(),
            "end": sleep.end.isoformat() if sleep.end else None,
            "minutes": logic.minutes(sleep.asleep(now)),
            "breaks": [
                {"start": b.start.isoformat(), "end": b.end.isoformat() if b.end else None} for b in sleep.breaks
            ],
            "alarm": sleep.alarm_at.isoformat() if sleep.alarm is not None else None,
            "alarm_done": sleep.alarm_done,
            "kind": sleep.kind,
            "is_night": self.kind(sleep, now) == "night",
            "note": sleep.note,
            "manual": sleep.manual,
            **{key: self._names.get(getattr(sleep, key) or "", "") for key in ("started_by", "ended_by", "edited_by")},
        }

    def _between(self, first: date, last: date, now: datetime) -> list[Sleep]:
        """Sleeps that touch the local days first to last."""
        tz = dt_util.get_default_time_zone()
        lower, upper = logic.local_midnight(first, tz), logic.local_midnight(last + logic.DAY, tz)
        return [s for s in self.sleeps if s.start < upper and (s.end or now) >= lower]

    def overview(self) -> dict[str, Any]:
        """State and figures of today, for sensors and the start page of the panel."""
        now, tz = dt_util.utcnow(), dt_util.get_default_time_zone()
        today = dt_util.now().date()
        recent = self._between(today - logic.DAY, today, now)
        running = self.running
        since = running.start if running else self.sleeps[-1].end if self.sleeps else None
        return {
            "id": self.entry_id,
            "child": self.child,
            "revision": self.revision,
            "running": self._public(running, now) if running else None,
            "since": since.isoformat() if since else None,
            "notify": bool(self.targets),
            "forgotten": running is not None and reminders.is_forgotten(self, running, now),
            "today": logic.day_summary(recent, today, now, self.night, tz),
            "next": suggest.next_sleep(self.sleeps, now, self.night, tz, self.birth) if self.suggestions else None,
            "nap_until": until.isoformat()
            if self.suggestions and (until := suggest.nap_until(self.sleeps, now, self.night, tz, self.birth))
            else None,
            "last_night": logic.night_summary(recent, today, now, self.night, tz),
            "entries": [self._public(s, now) for s in reversed(recent) if self._day_of(s, now) >= today or not s.end],
        }

    def _day_of(self, sleep: Sleep, now: datetime) -> date:
        return logic.day_of(sleep, now, self.night, dt_util.get_default_time_zone())

    def entries(self, first: date, last: date) -> list[dict[str, Any]]:
        """Entries that count for the days first to last, latest first."""
        now = dt_util.utcnow()
        return [self._public(s, now) for s in reversed(self.sleeps) if first <= self._day_of(s, now) <= last]

    def days(self, first: date, last: date) -> dict[str, Any]:
        """Figures and entries per day; a night belongs to the day on which it ends."""
        now, tz = dt_util.utcnow(), dt_util.get_default_time_zone()
        today = dt_util.now().date()
        sleeps = self._between(first - logic.DAY, last + logic.DAY, now)

        def figures(day: date) -> dict[str, Any]:
            return {
                **logic.day_summary(sleeps, day, now, self.night, tz),
                "entries": [self._public(s, now) for s in reversed(sleeps) if self._day_of(s, now) == day],
            }

        result = [figures(first + timedelta(days=i)) for i in range((last - first).days + 1)]
        # This evening the night of tomorrow has already begun.
        tonight = figures(today + logic.DAY) if last == today else None
        return {
            "days": result,
            "tonight": tonight if tonight and tonight["entries"] else None,
            "first_day": self._day_of(self.sleeps[0], now).isoformat() if self.sleeps else None,
            "averages": logic.averages(
                result, self.sleeps[0].start.astimezone(tz).date() if self.sleeps else None, today
            ),
        }
