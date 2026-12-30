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


def test_day_splits_at_midnight() -> None:
    """Sleep across midnight counts for both days."""
    sleeps = [sleep("2026-12-28T20:00", "2026-12-29T06:30"), sleep("2026-12-29T12:30", "2026-12-29T14:00")]
    first = day_summary(sleeps, date(2026, 12, 28), NOW, NIGHT, TZ)
    second = day_summary(sleeps, date(2026, 12, 29), NOW, NIGHT, TZ)
    assert (first["night"], first["nap"], first["naps"], first["total"]) == (240, 0, 0, 240)
    assert (second["night"], second["nap"], second["naps"], second["total"]) == (390, 90, 1, 480)
    assert [(s["from"], s["to"]) for s in first["segments"]] == [(1200, 1440)]
    assert [(s["from"], s["to"]) for s in second["segments"]] == [(0, 390), (750, 840)]


def test_day_end_at_midnight() -> None:
    """A sleep that ends at midnight does not touch the next day."""
    sleeps = [sleep("2026-12-28T20:00", "2026-12-29T00:00")]
    assert day_summary(sleeps, date(2026, 12, 28), NOW, NIGHT, TZ)["night"] == 240
    assert day_summary(sleeps, date(2026, 12, 29), NOW, NIGHT, TZ)["segments"] == []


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
