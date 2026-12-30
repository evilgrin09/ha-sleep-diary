"""Tests of the suggested next sleep."""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from custom_components.sleep_diary.logic import NightTimes, Sleep
from custom_components.sleep_diary.suggest import age_guide, age_months, nap_until, next_sleep

TZ = ZoneInfo("Europe/Berlin")
NIGHT = NightTimes(time(19), time(7))
TODAY = date(2026, 12, 30)


def at(day: date, clock: str) -> datetime:
    """Local time in UTC."""
    return datetime.combine(day, time.fromisoformat(clock), TZ).astimezone(UTC)


def sleep(day: date, start: str, end: str) -> Sleep:
    """A sleep; ends on the next day if the end is earlier."""
    first, last = at(day, start), at(day, end)
    return Sleep(f"{day}{start}", first, last if last > first else at(day + timedelta(days=1), end))


def diary(days: int, *naps: tuple[str, str], bed: str = "19:30", wake: str = "06:30") -> list[Sleep]:
    """Same days in a row, ending with the night before today."""
    result = [sleep(TODAY - timedelta(days=days + 1), bed, wake)]
    for ago in range(days, 0, -1):
        day = TODAY - timedelta(days=ago)
        result += [sleep(day, *nap) for nap in naps]
        result.append(sleep(day, bed, wake))
    return result


def suggest(sleeps: list[Sleep], clock: str, birth: date | None = None) -> dict[str, Any] | None:
    """Suggestion today, with local times."""
    result = next_sleep(sleeps, at(TODAY, clock), NIGHT, TZ, birth)
    if result and result["kind"]:
        for key in ("from", "at", "to"):
            result[key] = f"{datetime.fromisoformat(result[key]).astimezone(TZ):%H:%M}"
    return result


NAPS = (("09:30", "10:30"), ("13:30", "15:00"))


def test_learned_day() -> None:
    """First nap, second nap, night: each with its own time awake."""
    sleeps = diary(10, *NAPS)
    first = suggest(sleeps, "07:30")
    assert (first["kind"], first["at"], first["basis"], first["days"]) == ("nap", "09:30", "learned", 10)
    # Woke up later from the first nap: the second one moves along
    sleeps.append(sleep(TODAY, "09:40", "11:00"))
    assert (suggest(sleeps, "11:10")["kind"], suggest(sleeps, "11:10")["at"]) == ("nap", "14:00")
    sleeps.append(sleep(TODAY, "14:00", "15:20"))
    night = suggest(sleeps, "15:30")
    # 20 minutes later than usual, so far assumed to move the evening by half
    assert (night["kind"], night["at"], night["evening"]["shift"]) == ("night", "19:40", 10)


def test_spread_and_outliers() -> None:
    """The middle of the days counts, one odd day does not move it."""
    sleeps = [sleep(TODAY - timedelta(days=8), "19:30", "06:30")]
    for ago, start in zip(
        range(7, 0, -1), ("09:00", "09:20", "09:30", "09:30", "09:40", "10:00", "12:30"), strict=True
    ):
        day = TODAY - timedelta(days=ago)
        sleeps += [sleep(day, start, "13:30"), sleep(day, "19:30", "06:30")]
    result = suggest(sleeps, "07:30")
    assert (result["from"], result["at"], result["to"]) == ("09:25", "09:30", "09:50")


def test_late_nap_becomes_night() -> None:
    """No nap shortly before bedtime."""
    sleeps = [*diary(10, *NAPS), sleep(TODAY, "13:00", "16:00")]
    assert suggest(sleeps, "16:10")["kind"] == "night"


def test_not_enough_days() -> None:
    """Without age only the progress, with age the guide."""
    sleeps = diary(3, *NAPS)
    assert suggest(sleeps, "07:30") == {"kind": None, "days": 3, "needed": 5}
    birth = date(2026, 6, 15)
    nap = suggest(sleeps, "07:30", birth)
    assert (nap["kind"], nap["basis"], nap["from"], nap["at"], nap["to"]) == ("nap", "age", "08:30", "09:00", "09:30")
    sleeps.append(sleep(TODAY, "14:00", "16:00"))
    night = suggest(sleeps, "16:30", birth)
    assert (night["kind"], night["basis"], night["at"]) == ("night", "age", "18:30")
    # Learned values win over the age
    assert suggest(diary(5, *NAPS), "07:30", birth)["basis"] == "learned"


def test_incomplete_days_do_not_count() -> None:
    """A day without its night is left out."""
    sleeps = [s for s in diary(6, *NAPS) if s.start != at(TODAY - timedelta(days=3), "19:30")]
    assert suggest(sleeps, "07:30") == {"kind": None, "days": 4, "needed": 5}


def test_no_suggestion() -> None:
    """Asleep, at night, without entries or with something forgotten."""
    sleeps = diary(10, *NAPS)
    assert suggest([], "10:00") is None
    assert suggest(sleeps, "06:45") is None
    assert suggest(sleeps, "23:00") is None
    assert suggest([*sleeps, Sleep("x", at(TODAY, "09:30"))], "10:00") is None
    # Fell asleep in the evening and woke up again
    assert suggest([*sleeps, sleep(TODAY, "19:30", "20:00")], "20:10") is None


def test_bedtime_after_midnight_and_clock_change() -> None:
    """Bedtimes around midnight have a sensible middle, wall time counts on the day of the clock change."""
    result = suggest(
        [*diary(6, ("13:00", "14:00"), bed="23:55", wake="08:00"), sleep(TODAY, "13:00", "14:00")], "15:00"
    )
    assert result["at"] == "23:55"
    change = date(2026, 3, 29)
    sleeps = []
    for ago in range(8, 0, -1):
        day = change - timedelta(days=ago)
        sleeps += [sleep(day, "19:30", "06:30")]
    found = next_sleep(sleeps, at(change, "08:00"), NIGHT, TZ)
    assert datetime.fromisoformat(found["at"]).astimezone(TZ).hour == 19


@pytest.mark.parametrize(
    ("birth", "months", "guide"),
    [
        (date(2026, 12, 10), 0, (60, 60, 120)),
        (date(2026, 9, 30), 3, (60, 60, 120)),
        (date(2026, 7, 31), 4, (90, 120, 150)),
        (date(2026, 1, 1), 11, (240, 300, 360)),
        (date(2025, 11, 30), 13, (240, 300, 360)),
        (date(2025, 10, 30), 14, None),
    ],
)
def test_age(birth: date, months: int, guide: tuple[int, int, int] | None) -> None:
    """Guide by completed months, none for older children."""
    assert age_months(birth, TODAY) == months
    assert age_guide(birth, TODAY) == guide


def evenings(factor: float, days: int = 12, odd: bool = False) -> list[Sleep]:
    """A child with one nap, whose bedtime moves by the factor times the end of the nap."""
    sleeps = [sleep(TODAY - timedelta(days=days + 1), "19:30", "06:30")]
    for ago in range(days, 0, -1):
        day = TODAY - timedelta(days=ago)
        moved = (-40, -20, 0, 20, 40, 0)[ago % 6]
        clock = f"{datetime(2026, 1, 1, 14, 0) + timedelta(minutes=moved):%H:%M}"
        bed = f"{datetime(2026, 1, 1, 19, 30) + timedelta(minutes=moved * factor):%H:%M}"
        sleeps += [sleep(day, "12:00", clock), sleep(day, "22:50" if odd and ago == 4 else bed, "06:30")]
    return sleeps


@pytest.mark.parametrize(
    ("factor", "earliest", "latest"), [(0, "19:30", "19:40"), (0.5, "19:50", "19:50"), (1, "20:00", "20:10")]
)
def test_evening_learns_from_the_nap(factor: float, earliest: str, latest: str) -> None:
    """The same late nap moves the evening of one child, but not that of another."""
    late = [*evenings(factor), sleep(TODAY, "12:00", "14:40")]
    result = suggest(late, "14:41")
    evening = f"{datetime.fromisoformat(result['evening']['at']).astimezone(TZ):%H:%M}"
    assert result["kind"] == "night"
    assert result["at"] == evening
    assert earliest <= evening <= latest
    assert suggest([*evenings(factor), sleep(TODAY, "12:00", "14:00")], "14:01")["evening"]["shift"] == 0


def test_evening_earlier_and_limits() -> None:
    """A nap that ended early brings the evening forward; extreme naps and odd days have limited effect."""
    early = suggest([*evenings(1), sleep(TODAY, "12:00", "13:20")], "13:30")
    assert "18:50" <= early["at"] <= "19:10"
    assert early["evening"]["shift"] < 0
    late = suggest([*evenings(1), sleep(TODAY, "12:00", "18:00")], "18:01")
    assert late["at"] <= "21:00"
    normal = suggest([*evenings(0.5, odd=True), sleep(TODAY, "12:00", "14:00")], "14:01")
    assert "19:25" <= normal["at"] <= "19:40"


def test_evening_before_the_nap() -> None:
    """In the morning the evening assumes the coming nap as usual, later if the child got up late."""
    result = suggest(evenings(1), "07:30")
    assert (result["kind"], result["at"]) == ("nap", "12:00")
    evening = datetime.fromisoformat(result["evening"]["at"]).astimezone(TZ)
    assert f"{evening:%H:%M}" == "19:30"


def test_evening_without_nap() -> None:
    """A skipped nap is no reason to treat the morning like the end of a nap."""
    result = suggest(evenings(1), "18:00")
    assert result["evening"]["shift"] == 0 or result["kind"] == "nap"
    never = suggest(diary(8), "09:00")
    assert (never["kind"], never["at"]) == ("night", "19:30")


def test_nap_hint_for_toddlers() -> None:
    """At most two hours and four hours before the night, only for toddlers."""
    toddler, baby = date(2025, 3, 1), date(2026, 6, 1)

    def until(start: str, birth: date | None) -> str | None:
        sleeps = [*evenings(0), Sleep("x", at(TODAY, start))]
        value = nap_until(sleeps, at(TODAY, start) + timedelta(minutes=5), NIGHT, TZ, birth)
        return f"{value.astimezone(TZ):%H:%M}" if value else None

    assert until("12:00", toddler) == "14:00"
    assert until("14:30", toddler) == "15:30"
    assert until("15:20", toddler) is None
    assert until("12:00", baby) is None
    assert until("12:00", None) is None
    assert until("20:00", toddler) is None
    assert nap_until(evenings(0), at(TODAY, "10:00"), NIGHT, TZ, toddler) is None


def test_evening_without_nap_stays_after_the_night_began() -> None:
    """Awake since the morning: the suggestion must not vanish at the start of the night."""
    sleeps = diary(8)
    for clock in ("18:55", "19:05", "19:45"):
        assert suggest(sleeps, clock)["at"] == "19:30"
