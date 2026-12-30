"""Tests of the panel's API."""

from __future__ import annotations

import csv
import io
from typing import Any

from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.typing import ClientSessionGenerator, WebSocketGenerator


class Client:
    """Short calls."""

    def __init__(self, ws: Any, child: str) -> None:
        """Initialize."""
        self.ws = ws
        self.child = child

    async def raw(self, command: str, **data: Any) -> dict[str, Any]:
        """Send and return the whole answer."""
        await self.ws.send_json_auto_id({"type": f"sleep_diary/{command}", "child": self.child, **data})
        while (answer := await self.ws.receive_json())["type"] == "event":
            pass
        return answer

    async def __call__(self, command: str, **data: Any) -> Any:
        """Send and return the result."""
        answer = await self.raw(command, **data)
        assert answer["success"], answer
        return answer["result"]

    async def error(self, command: str, **data: Any) -> str:
        """Send and return the error."""
        answer = await self.raw(command, **data)
        assert not answer["success"]
        return answer["error"]["code"]


@pytest.fixture
async def client(
    hass: HomeAssistant, entry: MockConfigEntry, hass_ws_client: WebSocketGenerator, hass_read_only_access_token: str
) -> Client:
    """A user with the fewest rights."""
    return Client(await hass_ws_client(hass, hass_read_only_access_token), entry.entry_id)


async def test_start_stop_is_pushed_to_others(
    hass: HomeAssistant, client: Client, freezer: FrozenDateTimeFactory, hass_ws_client: WebSocketGenerator
) -> None:
    """The panel of the admin follows what the other user does."""
    admin = await hass_ws_client(hass)
    await admin.send_json_auto_id({"type": "sleep_diary/subscribe"})
    assert (await admin.receive_json())["success"]
    assert (await admin.receive_json())["event"]["children"][0]["running"] is None

    assert await client.error("stop") == "not_running"
    await client("start", minutes_ago=10)
    running = (await admin.receive_json())["event"]["children"][0]["running"]
    assert (running["start"], running["minutes"]) == ("2026-12-30T13:50:00+00:00", 10)
    assert await client.error("start") == "already_running"
    assert await client.error("stop", minutes_ago=10) == "end_before_start"
    freezer.tick(3600)
    assert await client("stop", minutes_ago=5) == {"saved": True}
    # The update of every minute may come first
    while (event := (await admin.receive_json())["event"]["children"][0])["running"]:
        pass
    assert event["today"]["total"] == 65


async def test_edit(client: Client, entry: MockConfigEntry) -> None:
    """Add, change and delete."""
    first = (await client("add", start="2026-12-30T09:00:00", end="2026-12-30T10:00:00"))["id"]
    second = (await client("add", start="2026-12-30T12:00:00", end="2026-12-30T13:00:00"))["id"]
    assert await client.error("update", entry_id=first, end="2026-12-30T12:30:00") == "overlap"
    # An older entry cannot be reopened while a later one exists
    assert await client.error("update", entry_id=first, end=None) == "overlap"
    await client("update", entry_id=first, start="2026-12-30T09:30:00", kind="night", note="unruhig")
    item = entry.runtime_data.overview()["entries"][1]
    assert (item["minutes"], item["is_night"], item["note"]) == (30, True, "unruhig")
    assert item["edited_by"]
    # Kind back to automatic; other fields untouched
    await client("update", entry_id=first, kind=None)
    assert entry.runtime_data.overview()["entries"][1]["is_night"] is False
    # "Still asleep"
    await client("update", entry_id=second, end=None)
    assert entry.runtime_data.running.id == second
    await client("update", entry_id=second, end="2026-12-30T14:00:00")
    assert entry.runtime_data.running is None
    await client("delete", entry_id=second)
    assert await client.error("delete", entry_id=second) == "not_found"
    assert len(entry.runtime_data.sleeps) == 1


async def test_add_running(client: Client, entry: MockConfigEntry) -> None:
    """Add a sleep that still goes on; only one can run."""
    await client("add", start="2026-12-30T14:00:00", end=None)
    assert entry.runtime_data.overview()["running"]["minutes"] == 60
    assert await client.error("add", start="2026-12-30T14:30:00", end=None) == "overlap"


async def test_days(client: Client) -> None:
    """History with averages."""
    for day in (27, 28, 29):
        await client("add", start=f"2026-12-{day}T20:00:00", end=f"2026-12-{day + 1}T06:00:00")
        await client("add", start=f"2026-12-{day}T12:00:00", end=f"2026-12-{day}T13:30:00")
    result = await client("days", count=7)
    assert [d["date"] for d in result["days"]] == [f"2026-12-{d}" for d in range(24, 31)]
    assert result["first_day"] == "2026-12-27"
    assert result["averages"] == {"days": 2, "total": 690, "night": 600, "nap": 90, "naps": 1}
    assert len(result["days"][4]["entries"]) == 2
    older = await client("days", count=2, skip=2)
    assert [d["date"] for d in older["days"]] == ["2026-12-27", "2026-12-28"]


async def test_not_loaded(hass: HomeAssistant, client: Client, entry: MockConfigEntry) -> None:
    """A clear answer while the integration is not loaded."""
    await hass.config_entries.async_unload(entry.entry_id)
    assert await client.error("start") == "not_loaded"


async def test_export(client: Client, hass_client_no_auth: ClientSessionGenerator) -> None:
    """A user without admin rights downloads with a signed link."""
    await client(
        "add",
        start="2026-12-28T20:00:00",
        end="2026-12-29T06:00:00",
        breaks=[{"start": "2026-12-28T23:15:00", "end": "2026-12-28T23:25:00"}],
    )
    await client("add", start="2026-12-29T12:00:00", end="2026-12-29T13:30:00", note='=1+1; "Zahn"\nzweite Zeile')
    await client("add", start="2026-12-30T14:00:00", end=None)
    http = await hass_client_no_auth()
    path = f"/api/sleep_diary/export?child={client.child}&first=2026-12-28&last=2026-12-30"
    assert (await http.get(path)).status == 401
    await client.ws.send_json_auto_id({"type": "auth/sign_path", "path": path, "expires": 60})
    signed = (await client.ws.receive_json())["result"]["path"]
    response = await http.get(signed)
    assert response.status == 200
    assert "schlaftagebuch_2026-12-28_2026-12-30.csv" in response.headers["Content-Disposition"]
    raw = await response.read()
    assert raw.startswith(b"\xef\xbb\xbf")
    night, nap = csv.DictReader(io.StringIO(raw.decode("utf-8-sig"), newline=""), delimiter=";")
    assert (night["record"], night["type"], night["net_minutes"]) == ("sleep", "night", "590")
    assert (night["start"], night["end"]) == ("2026-12-28 20:00:00+01:00", "2026-12-29 06:00:00+01:00")
    assert (nap["type"], nap["note"]) == ("nap", '\'=1+1; "Zahn"\nzweite Zeile')
    assert night["interruptions"] == "2026-12-28 23:15:00+01:00/10"
    # Another period than the signed one is refused
    assert (await http.get(signed.replace("2026-12-28", "2026-12-01"))).status == 401


async def test_short_awake(
    hass: HomeAssistant, client: Client, entry: MockConfigEntry, freezer: FrozenDateTimeFactory
) -> None:
    """Shortly awake during a nap: one nap, less sleep."""
    diary = entry.runtime_data
    assert await client.error("break", awake=True) == "not_running"
    await client("start")
    freezer.tick(30 * 60)
    await client("break", awake=True)
    # The other parent taps as well
    await client("break", awake=True)
    freezer.tick(10 * 60)
    running = diary.overview()["running"]
    assert (running["minutes"], len(running["breaks"]), running["breaks"][0]["end"]) == (30, 1, None)
    await client("break", awake=False)
    freezer.tick(20 * 60)
    # A tap by mistake leaves nothing behind
    await client("break", awake=True)
    await client("break", awake=False)
    await client("stop")
    today = diary.overview()["today"]
    assert (today["nap"], today["naps"], len(today["segments"])) == (50, 1, 2)


async def test_got_up_during_break(client: Client, entry: MockConfigEntry, freezer: FrozenDateTimeFactory) -> None:
    """Did not fall asleep again: the sleep ended when the child woke up."""
    await client("start")
    freezer.tick(3600)
    await client("break", awake=True)
    freezer.tick(900)
    assert await client("stop") == {"saved": True}
    [item] = entry.runtime_data.overview()["entries"]
    assert (item["minutes"], item["breaks"], item["end"]) == (60, [], "2026-12-30T15:00:00+00:00")


async def test_stop_before_a_break(client: Client, entry: MockConfigEntry, freezer: FrozenDateTimeFactory) -> None:
    """Stopping some minutes ago removes breaks that would be outside."""
    await client("start")
    for minutes in (60, 5, 3):
        freezer.tick(minutes * 60)
        if minutes != 3:
            await client("break", awake=minutes == 60)
    await client("stop", minutes_ago=5)
    [item] = entry.runtime_data.overview()["entries"]
    assert (item["minutes"], item["breaks"]) == (60, [])


async def test_edit_breaks(client: Client, entry: MockConfigEntry) -> None:
    """Breaks by hand have to fit into the sleep."""

    def item(start: str, end: str | None) -> dict[str, str | None]:
        return {"start": f"2026-12-30T{start}:00", "end": f"2026-12-30T{end}:00" if end else None}

    base = {"start": "2026-12-30T10:00:00", "end": "2026-12-30T12:00:00"}
    for breaks, error in (
        ([item("09:50", "10:10")], "break_outside"),
        ([item("11:50", "12:10")], "break_outside"),
        ([item("10:10", "10:30"), item("10:20", "10:40")], "break_outside"),
        ([item("10:30", "10:10")], "break_end_before_start"),
        ([item("10:30", None)], "break_without_end"),
    ):
        assert await client.error("add", **base, breaks=breaks) == error
    sleep_id = (await client("add", **base, breaks=[item("11:00", "11:10"), item("10:30", "10:35")]))["id"]
    [stored] = entry.runtime_data.overview()["entries"]
    assert stored["minutes"] == 105
    assert stored["breaks"][0]["start"] == "2026-12-30T09:30:00+00:00"
    # Shortening the sleep below a break is refused and changes nothing
    assert await client.error("update", entry_id=sleep_id, end="2026-12-30T11:05:00") == "break_outside"
    assert entry.runtime_data.overview()["entries"] == [stored]
    await client("update", entry_id=sleep_id, breaks=[])
    assert entry.runtime_data.overview()["entries"][0]["minutes"] == 120


async def test_several_children(
    hass: HomeAssistant, client: Client, entry: MockConfigEntry, hass_ws_client: WebSocketGenerator
) -> None:
    """Every child has an own diary; both are in the panel."""
    other = MockConfigEntry(domain="sleep_diary", unique_id="ben", options={**entry.options, "child_name": "Ben"})
    other.add_to_hass(hass)
    assert await hass.config_entries.async_setup(other.entry_id)
    await hass.async_block_till_done()
    ben = Client(await hass_ws_client(hass), other.entry_id)
    await client("start")
    await ben("add", start="2026-12-30T12:00:00", end="2026-12-30T13:00:00")
    await client.ws.send_json_auto_id({"type": "sleep_diary/subscribe"})
    assert (await client.ws.receive_json())["success"]
    children = (await client.ws.receive_json())["event"]["children"]
    assert [(c["child"], bool(c["running"]), c["today"]["total"]) for c in children] == [
        ("Mia", True, 0),
        ("Ben", False, 60),
    ]
    assert hass.states.get("switch.mia_sleep").state == "on"
    assert hass.states.get("switch.ben_sleep").state == "off"
    assert await client.error("delete", entry_id=other.runtime_data.sleeps[0].id) == "not_found"
    # The panel stays as long as one child uses it
    await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert "schlaftagebuch" in hass.data["frontend_panels"]
    assert await client.error("start") == "not_loaded"
    hass.config_entries.async_update_entry(other, options={**other.options, "show_panel": False})
    await hass.async_block_till_done()
    assert "schlaftagebuch" not in hass.data["frontend_panels"]


async def test_night_belongs_to_the_next_day(client: Client, freezer: FrozenDateTimeFactory) -> None:
    """The evening already belongs to tomorrow, in the history and in the export."""
    await client("add", start="2026-12-29T19:30:00", end="2026-12-30T06:30:00")
    await client("add", start="2026-12-30T12:00:00", end="2026-12-30T13:00:00")
    result = await client("days", count=3)
    assert [(d["date"], d["total"], len(d["entries"])) for d in result["days"]] == [
        ("2026-12-28", 0, 0),
        ("2026-12-29", 0, 0),
        ("2026-12-30", 720, 2),
    ]
    assert (result["first_day"], result["tonight"]) == ("2026-12-30", None)
    freezer.move_to("2026-12-30T19:00:00+00:00")
    await client("start")
    freezer.tick(1800)
    result = await client("days", count=3)
    assert result["days"][-1]["total"] == 720
    assert (result["tonight"]["date"], result["tonight"]["total"]) == ("2026-12-31", 30)
    assert (await client("days", count=3, skip=1))["tonight"] is None
    freezer.move_to("2026-12-30T23:30:00+00:00")
    result = await client("days", count=1)
    assert (result["days"][0]["date"], result["days"][0]["total"], result["tonight"]) == ("2026-12-31", 270, None)
