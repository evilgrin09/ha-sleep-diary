"""Suggests when the next sleep is due.

Learned from the diary: a nap after the usual time awake, the night at the usual time of day,
moved by as much as it usually moves for this child when the last nap ends earlier or later.
Until enough days are recorded, a guide by age (optional) and the night times are used instead.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta, tzinfo
from statistics import median, quantiles
from typing import Any

from .const import KIND_NAP, KIND_NIGHT
from .logic import DAY, NightTimes, Sleep, kind_of, minutes, night_summary

LEARN_DAYS = 14
MIN_DAYS = 5
# No nap is suggested that would begin later than this before the usual bedtime.
NAP_BEFORE_NIGHT = timedelta(minutes=60)
NIGHT_TOLERANCE = 30
# Awake for longer: something was not recorded.
STALE = timedelta(hours=16)

# How far the bedtime moves per minute that the last nap ends later. The diary decides; this is
# only the assumption for the start, which counts as much as five days that differ by 30 minutes.
ASSUMED_SHIFT = 0.5
ASSUMED_WEIGHT = 5 * 30**2
MAX_SHIFT = 90

# Usual minutes awake (shortest, suggested, longest) by age below the given number of months:
# Mobil Krankenkasse, values from experience. Up to 3 months the page advises a break after one hour.
# https://mobil-krankenkasse.de/Familienwelt/Elternalltag/schlaf-und-wachzeiten-bei-babys.html
AGE_GUIDE = (
    (4, 60, 60, 120),
    (6, 90, 120, 150),
    (8, 120, 150, 180),
    (11, 180, 210, 240),
    (14, 240, 300, 360),
)

# Toddlers: a nap of at most two hours that ends at least four hours before the night.
# Schlarb et al., Somnologie 2024, https://doi.org/10.1007/s11818-024-00461-8
TODDLER_MONTHS = range(12, 72)
NAP_MAX = timedelta(hours=2)
NAP_TO_NIGHT = timedelta(hours=4)


@dataclass(slots=True)
class _Day:
    """A complete past day."""

    # Minutes awake before each nap
    windows: list[int]
    # Minutes asleep per nap
    lengths: list[int]
    # End of the last nap, or of the night without naps; minutes after midnight like the bedtime
    awake_from: int
    # Minutes after midnight on the wall clock, more than 1440 after midnight
    bedtime: int


def age_months(birth: date, day: date) -> int:
    """Completed months."""
    return (day.year - birth.year) * 12 + day.month - birth.month - (day.day < birth.day)


def age_guide(birth: date | None, day: date) -> tuple[int, int, int] | None:
    """Shortest, suggested and longest usual time awake at this age."""
    if birth is None:
        return None
    months = age_months(birth, day)
    return next((tuple(guide) for limit, *guide in AGE_GUIDE if 0 <= months < limit), None)


def _wall(value: datetime, day: date, tz: tzinfo) -> int:
    """Minutes since the midnight of the day on the clock on the wall."""
    local = value.astimezone(tz)
    return (local.date() - day).days * 1440 + local.hour * 60 + local.minute


def _naps(
    sleeps: list[Sleep], day: date, morning: datetime, now: datetime, night: NightTimes, tz: tzinfo
) -> list[Sleep]:
    return [
        s
        for s in sleeps
        if s.start >= morning and s.start.astimezone(tz).date() == day and kind_of(s, now, night, tz) == KIND_NAP
    ]


def _past_day(sleeps: list[Sleep], day: date, now: datetime, night: NightTimes, tz: tzinfo) -> _Day | None:
    """The day between two recorded nights, None if one of them is missing."""
    before = night_summary(sleeps, day, now, night, tz)
    after = night_summary(sleeps, day + DAY, now, night, tz)
    if not before or not before["end"] or not after:
        return None
    morning = datetime.fromisoformat(before["end"])
    naps = _naps(sleeps, day, morning, now, night, tz)
    ends = [morning, *(s.end for s in naps if s.end)]
    return _Day(
        [minutes(nap.start - end) for end, nap in zip(ends, naps, strict=False)],
        [minutes(nap.end - nap.start) for nap in naps if nap.end],
        _wall(ends[-1], day, tz),
        _wall(datetime.fromisoformat(after["start"]), day, tz),
    )


def _bedtime(days: list[_Day], naps: int, awake_from: int | None) -> dict[str, int]:
    """Bedtime learned from the days, for a day whose last nap ends at the given time.

    A line through the days, held by the assumption until they show enough: a child whose
    bedtime does not depend on the nap gets the same time every day.
    """
    # Days without any nap follow other rules than days with naps.
    similar = [d for d in days if bool(d.windows) == bool(naps)]
    if awake_from is None or len(similar) < MIN_DAYS:
        low, middle, high = _spread([d.bedtime for d in days])
        return {"from": low, "at": middle, "to": high, "shift": 0}
    usual_from, usual_bed = median(d.awake_from for d in similar), median(d.bedtime for d in similar)
    offsets = [(d.awake_from - usual_from, d.bedtime - usual_bed) for d in similar]
    # One odd day must not decide on its own.
    offsets = [(_clamp(x, MAX_SHIFT), _clamp(y, MAX_SHIFT)) for x, y in offsets]
    slope = (sum(x * y for x, y in offsets) + ASSUMED_SHIFT * ASSUMED_WEIGHT) / (
        sum(x * x for x, _ in offsets) + ASSUMED_WEIGHT
    )
    slope = min(max(slope, 0), 1)
    shift = _clamp(slope * (awake_from - usual_from), MAX_SHIFT)
    low, _, high = quantiles([y - slope * x for x, y in offsets], n=4, method="inclusive")
    middle = round((usual_bed + shift) / 5) * 5
    return {
        "from": min(int((usual_bed + shift + low) // 5 * 5), middle),
        "at": middle,
        "to": max(int(-(-(usual_bed + shift + high) // 5) * 5), middle),
        "shift": round(shift / 5) * 5,
    }


def _clamp(value: float, limit: float) -> float:
    return min(max(value, -limit), limit)


def _spread(values: list[int]) -> tuple[int, int, int]:
    """Quarter, middle and three quarters of the values, on five minutes."""
    low, middle, high = quantiles(values, n=4, method="inclusive")
    return int(low // 5 * 5), round(middle / 5) * 5, int(-(-high // 5) * 5)


def _learned_days(sleeps: list[Sleep], day: date, now: datetime, night: NightTimes, tz: tzinfo) -> list[_Day]:
    """The complete ones of the days before the given day."""
    first = datetime.combine(day - timedelta(days=LEARN_DAYS + 1), time(12), tz).astimezone(UTC)
    recent = [s for s in sleeps if s.start >= first]
    return [
        past
        for ago in range(1, LEARN_DAYS + 1)
        if (past := _past_day(recent, day - timedelta(days=ago), now, night, tz))
    ]


def _at(value: float, day: date, tz: tzinfo) -> datetime:
    wall = datetime.combine(day, time()) + timedelta(minutes=value)
    return wall.replace(tzinfo=tz).astimezone(UTC)


def nap_until(sleeps: list[Sleep], now: datetime, night: NightTimes, tz: tzinfo, birth: date | None) -> datetime | None:
    """When a toddler's current nap should end at the latest, so it does not disturb the night."""
    if not sleeps or sleeps[-1].end or birth is None or kind_of(sleeps[-1], now, night, tz) != KIND_NAP:
        return None
    start = sleeps[-1].start
    day = start.astimezone(tz).date()
    if age_months(birth, day) not in TODDLER_MONTHS:
        return None
    days = _learned_days(sleeps, day, now, night, tz)
    bed = _spread([d.bedtime for d in days])[1] if len(days) >= MIN_DAYS else night.start.hour * 60 + night.start.minute
    until = min(start + NAP_MAX, _at(bed, day, tz) - NAP_TO_NIGHT)
    # Began too late anyway: a hint in the first minutes would not help.
    return until if until >= start + timedelta(minutes=20) else None


def next_sleep(
    sleeps: list[Sleep], now: datetime, night: NightTimes, tz: tzinfo, birth: date | None = None
) -> dict[str, Any] | None:
    """The next sleep and this evening's bedtime, or how many days are still missing.

    None while there is nothing to suggest.
    """
    if not sleeps or (since := sleeps[-1].end) is None or now - since > STALE:
        return None
    day = since.astimezone(tz).date()
    local = now.astimezone(tz)
    if kind_of(sleeps[-1], now, night, tz) == KIND_NIGHT:
        clock = local.time()
        in_night = (
            night.start <= clock < night.end if night.start < night.end else clock >= night.start or clock < night.end
        )
        began = datetime.combine(local.date() - (DAY if clock < night.start else timedelta()), night.start, tz)
        # Woke up during this very night: back to sleep, whenever that works.
        if (in_night and since >= began) or local.date() != day:
            return None

    days = _learned_days(sleeps, day, now, night, tz)
    before = night_summary(sleeps, day, now, night, tz)
    morning = datetime.fromisoformat(before["end"]) if before and before["end"] else _at(0, day, tz)
    naps = _naps(sleeps, day, morning, now, night, tz)
    done = len(naps)

    def result(kind: str, basis: str, times: dict[str, datetime], evening: dict[str, Any]) -> dict[str, Any]:
        return {
            "kind": kind,
            "basis": basis,
            **{key: value.isoformat() for key, value in times.items()},
            "evening": {
                **{key: evening[key].isoformat() for key in ("from", "at", "to")},
                "shift": evening.get("shift", 0),
            },
            "days": len(days),
        }

    if len(days) >= MIN_DAYS:

        def evening(count: int, awake_from: int | None) -> dict[str, Any]:
            bed = _bedtime(days, count, awake_from)
            return {**{key: _at(bed[key], day, tz) for key in ("from", "at", "to")}, "shift": bed["shift"]}

        tonight = evening(done, _wall(since, day, tz))
        more = [d for d in days if len(d.windows) > done]
        if len(more) * 2 > len(days):
            low, middle, high = _spread([d.windows[done] for d in more])
            nap = {key: since + timedelta(minutes=m) for key, m in (("from", low), ("at", middle), ("to", high))}
            if nap["at"] <= _at(median(d.bedtime for d in days), day, tz) - NAP_BEFORE_NIGHT:
                # The evening depends on the coming nap, if that is usually the last one.
                is_last = sum(len(d.windows) == done + 1 for d in more) * 2 > len(more)
                length = median(d.lengths[done] for d in more)
                ends = _wall(nap["at"] + timedelta(minutes=length), day, tz) if is_last else None
                return result(KIND_NAP, "learned", nap, evening(done + 1, ends))
        times = {key: tonight[key] for key in ("from", "at", "to")}
        return result(KIND_NIGHT, "learned", times, tonight)

    if (guide := age_guide(birth, day)) is None:
        return {"kind": None, "days": len(days), "needed": MIN_DAYS}
    low, middle, high = (since + timedelta(minutes=m) for m in guide)
    start = night.start.hour * 60 + night.start.minute
    evening_at = _at(start, day, tz)
    if middle > evening_at - NAP_BEFORE_NIGHT:
        # Time awake since the last sleep, but not far from the configured night.
        evening_at = min(max(middle, evening_at - timedelta(minutes=30)), evening_at + timedelta(minutes=60))
    tolerance = timedelta(minutes=NIGHT_TOLERANCE)
    bed = {"from": evening_at - tolerance, "at": evening_at, "to": evening_at + tolerance}
    if middle <= _at(start, day, tz) - NAP_BEFORE_NIGHT:
        return result(KIND_NAP, "age", {"from": low, "at": middle, "to": high}, bed)
    return result(KIND_NIGHT, "age", bed, bed)
