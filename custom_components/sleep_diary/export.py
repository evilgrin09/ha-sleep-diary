"""Export as CSV, readable for spreadsheets and for the integration Schlummer."""

from __future__ import annotations

import csv
from datetime import date
from http import HTTPStatus
import io

from aiohttp import web
from homeassistant.components.http import HomeAssistantView
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .manager import SleepDiary

COLUMNS = ("record", "type", "start", "end", "net_minutes", "interruptions", "caregiver", "note")


def _text(value: str) -> str:
    """Free text that a spreadsheet does not run as a formula."""
    return f"'{value}" if value.startswith(("=", "+", "-", "@", "\t", "\r")) else value


def _interruption(item: dict[str, str]) -> str:
    """Like ``2026-12-01 23:15:00+01:00/5``: start and minutes."""
    start, end = (dt_util.parse_datetime(item[key], raise_on_error=True) for key in ("start", "end"))
    return f"{dt_util.as_local(start).isoformat(' ')}/{round((end - start).total_seconds() / 60)}"


def create_csv(diary: SleepDiary, first: date, last: date) -> str:
    """All finished sleeps that began on the given days, oldest first."""
    output = io.StringIO()
    # With semicolon and byte order mark, a German spreadsheet opens the file correctly.
    output.write("\ufeff")
    writer = csv.writer(output, delimiter=";", lineterminator="\r\n")
    writer.writerow(COLUMNS)
    for day in reversed(diary.entries(first, last)):
        if day["end"] is None:
            continue
        writer.writerow(
            (
                "sleep",
                "night" if day["is_night"] else "nap",
                *(
                    dt_util.as_local(dt_util.parse_datetime(day[key], raise_on_error=True)).isoformat(" ")
                    for key in ("start", "end")
                ),
                day["minutes"],
                "; ".join(_interruption(item) for item in day["breaks"]),
                _text(day["started_by"]),
                _text(day["note"]),
            )
        )
    return output.getvalue()


class ExportView(HomeAssistantView):
    """Download, opened by the panel with a signed link."""

    url = f"/api/{DOMAIN}/export"
    name = f"api:{DOMAIN}:export"

    async def get(self, request: web.Request) -> web.Response:
        """Send the file."""
        hass: HomeAssistant = request.app["hass"]
        first = dt_util.parse_date(request.query.get("first", ""))
        last = dt_util.parse_date(request.query.get("last", ""))
        if first is None or last is None or first > last:
            return self.json_message("Invalid period", HTTPStatus.BAD_REQUEST)
        if (diary := hass.data.get(DOMAIN, {}).get(request.query.get("child", ""))) is None:
            return self.json_message("Unknown child", HTTPStatus.NOT_FOUND)
        return web.Response(
            text=create_csv(diary, first, last),
            content_type="text/csv",
            charset="utf-8",
            headers={
                "Content-Disposition": f'attachment; filename="schlaftagebuch_{first}_{last}.csv"',
                "Cache-Control": "no-store",
            },
        )
