"""Calculations of the sleep diary, independent of Home Assistant's runtime.

All times are stored in UTC with minute precision. Days, night times and positions on the
24 hour bar are calculated in the time zone of the Home Assistant installation.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta, tzinfo
from itertools import pairwise
from typing import Any

from .const import KIND_NAP, KIND_NIGHT

DAY = timedelta(days=1)


@dataclass(slots=True)
class Break:
    """Shortly awake during a sleep; without end the child is still awake."""

    start: datetime
    end: datetime | None = None


@dataclass(slots=True)
class Sleep:
    """One sleep; without end the child is still asleep."""

    id: str
    start: datetime
    end: datetime | None = None
    # None = decided by the night times
    kind: str | None = None
    note: str = ""
    # Added by hand (instead of start/stop)
    manual: bool = False
    started_by: str | None = None
    ended_by: str | None = None
    edited_by: str | None = None
    # Sorted, within the sleep and free of overlaps; only the last one can be open.
    breaks: list[Break] = field(default_factory=list)

    @property
    def open_break(self) -> Break | None:
        """The current waking up."""
        return self.breaks[-1] if self.breaks and self.breaks[-1].end is None else None

    def pieces(self, now: datetime) -> list[tuple[datetime, datetime]]:
        """The times really asleep, without the breaks."""
        result = []
        start = self.start
        for item in self.breaks:
            result.append((start, item.start))
            start = item.end or now
        result.append((start, self.end or now))
        return [(a, b) for a, b in result if b > a]

    def asleep(self, now: datetime) -> timedelta:
        """Duration without the breaks."""
        return sum((b - a for a, b in self.pieces(now)), timedelta())

    def as_dict(self) -> dict[str, Any]:
        """Data for the storage."""
        return {
            "id": self.id,
            "start": self.start.isoformat(),
            "end": self.end.isoformat() if self.end else None,
            "kind": self.kind,
            "note": self.note,
            "manual": self.manual,
            "started_by": self.started_by,
            "ended_by": self.ended_by,
            "edited_by": self.edited_by,
            "breaks": [[b.start.isoformat(), b.end.isoformat() if b.end else None] for b in self.breaks],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Sleep:
        """Create from stored data."""
        return cls(
            **{
                **data,
                "start": datetime.fromisoformat(data["start"]),
                "end": datetime.fromisoformat(data["end"]) if data["end"] else None,
                "breaks": [
                    Break(datetime.fromisoformat(start), datetime.fromisoformat(end) if end else None)
                    for start, end in data.get("breaks", [])
                ],
            }
        )


@dataclass(frozen=True, slots=True)
class NightTimes:
    """Local times between which sleep counts as night sleep."""

    start: time
    end: time


def local_midnight(day: date, tz: tzinfo) -> datetime:
    """Start of a local day in UTC, so differences are real durations also when the clocks change."""
    return datetime.combine(day, time(), tz).astimezone(UTC)


def minutes(delta: timedelta) -> int:
    """Whole minutes that have passed."""
    return int(delta.total_seconds() // 60)


def _overlap(start: datetime, end: datetime, lower: datetime, upper: datetime) -> timedelta:
    return max(min(end, upper) - max(start, lower), timedelta())


def kind_of(sleep: Sleep, now: datetime, night: NightTimes, tz: tzinfo) -> str:
    """Night sleep or nap: at least half of the sleep has to lie within the night times."""
    if sleep.kind:
        return sleep.kind
    # A sleep that has just started counts as one minute, so its start decides.
    end = max(sleep.end or now, sleep.start + timedelta(minutes=1))
    within = timedelta()
    day = sleep.start.astimezone(tz).date() - DAY
    while day <= end.astimezone(tz).date():
        last_day = day if night.start < night.end else day + DAY
        within += _overlap(
            sleep.start,
            end,
            datetime.combine(day, night.start, tz).astimezone(UTC),
            datetime.combine(last_day, night.end, tz).astimezone(UTC),
        )
        day += DAY
    return KIND_NIGHT if within * 2 >= end - sleep.start else KIND_NAP


def day_summary(sleeps: Iterable[Sleep], day: date, now: datetime, night: NightTimes, tz: tzinfo) -> dict[str, Any]:
    """Figures of one calendar day; sleep across midnight is split between both days."""
    lower, upper = local_midnight(day, tz), local_midnight(day + DAY, tz)
    result: dict[str, Any] = {"date": day.isoformat(), KIND_NIGHT: 0, KIND_NAP: 0, "naps": 0, "segments": []}
    for sleep in sleeps:
        end = sleep.end or now
        if sleep.start >= upper or end < lower or (end == lower and sleep.start < lower):
            continue
        kind = kind_of(sleep, now, night, tz)
        if kind == KIND_NAP and sleep.start >= lower:
            result["naps"] += 1
        # Breaks are gaps. A sleep that has just begun has no duration yet, but is shown.
        for piece_start, piece_end in sleep.pieces(now) or [(sleep.start, end)]:
            start, end = max(piece_start, lower), min(piece_end, upper)
            if end < start or (end == start and piece_end > piece_start):
                continue
            result[kind] += minutes(end - start)
            # Positions follow the clock on the wall.
            first, last = start.astimezone(tz), end.astimezone(tz)
            result["segments"].append(
                {
                    "from": first.hour * 60 + first.minute,
                    "to": 1440 if end == upper else last.hour * 60 + last.minute,
                    "kind": kind,
                }
            )
    result["total"] = result[KIND_NIGHT] + result[KIND_NAP]
    return result


def night_summary(
    sleeps: Iterable[Sleep], day: date, now: datetime, night: NightTimes, tz: tzinfo
) -> dict[str, Any] | None:
    """The night that ends on the given day: night sleep begun between noon and noon."""
    lower = datetime.combine(day - DAY, time(12), tz).astimezone(UTC)
    upper = datetime.combine(day, time(12), tz).astimezone(UTC)
    parts = [s for s in sleeps if lower <= s.start < upper and kind_of(s, now, night, tz) == KIND_NIGHT]
    if not parts:
        return None
    last_end = parts[-1].end
    return {
        "minutes": sum(minutes(s.asleep(now)) for s in parts),
        # Back to sleep without a gap is no waking up.
        "wakeups": sum(1 for a, b in pairwise(parts) if a.end != b.start) + sum(len(s.breaks) for s in parts),
        "awake": sum(minutes(b.start - a.end) for a, b in pairwise(parts) if a.end)
        + sum(minutes((b.end or now) - b.start) for s in parts for b in s.breaks),
        "start": parts[0].start.isoformat(),
        "end": last_end.isoformat() if last_end else None,
    }


def averages(days: list[dict[str, Any]], first_day: date | None, today: date) -> dict[str, Any]:
    """Averages per day over complete days with entries (not today, not the day the diary began)."""
    complete = [d for d in days if d["total"] and first_day and first_day < date.fromisoformat(d["date"]) < today]
    count = len(complete)
    if not count:
        return {"days": 0}
    return {
        "days": count,
        **{key: round(sum(d[key] for d in complete) / count, 1) for key in ("total", KIND_NIGHT, KIND_NAP, "naps")},
    }
