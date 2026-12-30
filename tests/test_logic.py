"""Tests of the calculations."""

from __future__ import annotations

from datetime import UTC, date, datetime, time
from zoneinfo import ZoneInfo

import pytest

from custom_components.sleep_diary.logic import (
    NightTimes,
    Sleep,
    averages,
    day_summary,
    kind_of,
    night_summary,
)

TZ = ZoneInfo("Europe/Berlin")
NIGHT = NightTimes(time(19), time(7))
NOW = datetime(2026, 12, 30, 14, tzinfo=UTC)


def sleep(start: str, end: str | None, kind: str | None = None) -> Sleep:
    """A sleep with local times."""

    def utc(value: str) -> datetime:
        return datetime.fromisoformat(value).replace(tzinfo=TZ).astimezone(UTC)

    return Sleep(start, utc(start), utc(end) if end else None, kind)


@pytest.mark.parametrize(
    ("start", "end", "kind"),
    [
        ("2026-12-29T12:30", "2026-12-29T14:00", "nap"),
        ("2026-12-28T20:00", "2026-12-29T06:30", "night"),
        ("2026-12-28T18:30", "2026-12-29T06:30", "night"),
        ("2026-12-29T18:00", "2026-12-29T19:10", "nap"),
        ("2026-12-29T03:00", "2026-12-29T04:00", "night"),
        ("2026-12-29T06:30", "2026-12-29T08:30", "nap"),
        ("2026-12-29T07:00", "2026-12-29T07:30", "nap"),
        ("2026-12-29T19:00", "2026-12-29T19:30", "night"),
    ],
)
def test_kind(start: str, end: str, kind: str) -> None:
    """The night times decide."""
    assert kind_of(sleep(start, end), NOW, NIGHT, TZ) == kind


def test_kind_special_cases() -> None:
    """A choice by hand wins, night times may lie within one day, a new sleep has a kind at once."""
    assert kind_of(sleep("2026-12-29T12:30", "2026-12-29T14:00", "night"), NOW, NIGHT, TZ) == "night"
    late = NightTimes(time(0, 30), time(9))
    assert kind_of(sleep("2026-12-29T01:00", "2026-12-29T08:00"), NOW, late, TZ) == "night"
    assert kind_of(sleep("2026-12-29T22:00", "2026-12-29T23:00"), NOW, late, TZ) == "nap"
    assert kind_of(sleep("2026-12-30T15:00", None), NOW, NIGHT, TZ) == "nap"


def test_day_begins_in_the_evening_before() -> None:
    """The night counts for the day on which it ends, also with a part before midnight."""
    sleeps = [
        sleep("2026-12-28T19:30", "2026-12-28T23:00"),
        sleep("2026-12-28T23:30", "2026-12-29T06:30"),
        sleep("2026-12-29T12:30", "2026-12-29T14:00"),
        sleep("2026-12-29T19:30", "2026-12-30T06:00"),
    ]
    before = day_summary(sleeps, date(2026, 12, 28), NOW, NIGHT, TZ)
    day = day_summary(sleeps, date(2026, 12, 29), NOW, NIGHT, TZ)
    assert (before["total"], [s["next"] for s in before["segments"]]) == (0, [True, True])
    assert (day["night"], day["nap"], day["naps"], day["total"]) == (630, 90, 1, 720)
    # Minutes after 18:00 of the evening before; the evening of the same day is marked
    assert [(s["from"], s["to"], s["next"]) for s in day["segments"]] == [
        (90, 300, False),
        (330, 750, False),
        (1110, 1200, False),
        (1530, 1800, True),
    ]


def test_night_after_midnight_and_before_the_bar() -> None:
    """Falling asleep after midnight is the same day; a night before 18:00 is cut only on the bar."""
    late = day_summary([sleep("2026-12-29T00:20", "2026-12-29T07:20")], date(2026, 12, 29), NOW, NIGHT, TZ)
    assert (late["night"], late["segments"][0]["from"]) == (420, 380)
    early = day_summary([sleep("2026-12-28T17:30", "2026-12-29T05:30")], date(2026, 12, 29), NOW, NIGHT, TZ)
    assert (early["night"], early["segments"][0]["from"]) == (720, 0)


@pytest.mark.parametrize(("day", "minutes"), [("2026-03-29", 9 * 60), ("2026-10-25", 11 * 60)])
def test_clock_change(day: str, minutes: int) -> None:
    """20:00 to 06:00 is one hour shorter in spring and one hour longer in autumn."""
    end = date.fromisoformat(day)
    start = end.replace(day=end.day - 1)
    result = night_summary([sleep(f"{start}T20:00", f"{end}T06:00")], end, NOW, NIGHT, TZ)
    assert result["minutes"] == minutes


def test_night_with_wakeups() -> None:
    """The parts of a night belong together, naps do not count."""
    sleeps = [
        sleep("2026-12-29T13:00", "2026-12-29T14:00"),
        sleep("2026-12-29T19:30", "2026-12-29T23:00"),
        sleep("2026-12-29T23:20", "2026-12-30T03:00"),
        sleep("2026-12-30T03:00", "2026-12-30T04:00"),
        sleep("2026-12-30T04:30", "2026-12-30T06:30"),
    ]
    result = night_summary(sleeps, date(2026, 12, 30), NOW, NIGHT, TZ)
    assert result["minutes"] == 210 + 220 + 60 + 120
    assert result["wakeups"] == 2
    assert night_summary(sleeps, date(2026, 12, 29), NOW, NIGHT, TZ) is None


def test_averages() -> None:
    """Today, the first day and days without entries are left out."""
    days = [
        {"date": f"2026-12-{d}", "total": t, "night": t, "nap": 0, "naps": 1}
        for d, t in ((26, 100), (27, 600), (28, 0), (29, 660), (30, 300))
    ]
    result = averages(days, date(2026, 12, 26), date(2026, 12, 30))
    assert result == {"days": 2, "total": 630, "night": 630, "nap": 0, "naps": 1}
    assert averages(days, None, date(2026, 12, 30)) == {"days": 0}
