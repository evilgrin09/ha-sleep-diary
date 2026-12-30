"""Tests of the integration in Home Assistant."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from freezegun.api import FrozenDateTimeFactory
from homeassistant import config_entries
from homeassistant.core import Context, HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import ServiceValidationError
from homeassistant.util import dt as dt_util
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

from custom_components.sleep_diary.const import DOMAIN

SWITCH = "switch.mia_sleep"
OPTIONS = {
    "child_name": "Mia",
    "night_start": "19:00:00",
    "night_end": "07:00:00",
    "show_panel": True,
    "suggestions": True,
}


async def switch(hass: HomeAssistant, action: str, user_id: str | None = None) -> None:
    """Use the switch."""
    await hass.services.async_call(
        "switch", action, {"entity_id": SWITCH}, blocking=True, context=Context(user_id=user_id)
    )


async def pass_time(hass: HomeAssistant, freezer: FrozenDateTimeFactory, **delta: float) -> None:
    """Let time pass."""
    freezer.tick(timedelta(**delta))
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()


def value(hass: HomeAssistant, key: str) -> str:
    """State of a sensor."""
    return hass.states.get(f"sensor.mia_{key}").state


async def test_config_and_options_flow(hass: HomeAssistant) -> None:
    """Set up in the UI and rename later."""
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {**OPTIONS, "child_name": " ", "night_end": "19:00:00"}
    )
    assert result["errors"] == {"child_name": "name_missing"}
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {**OPTIONS, "night_end": "19:00:00"})
    assert result["errors"] == {"night_end": "same_times"}
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {**OPTIONS, "birth_date": "2027-01-01"})
    assert result["errors"] == {"birth_date": "birth_in_future"}
    result = await hass.config_entries.flow.async_configure(result["flow_id"], dict(OPTIONS))
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    entry = result["result"]
    assert entry.unique_id == "mia"
    second = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}, data={**OPTIONS, "child_name": "mia"}
    )
    assert second["reason"] == "already_configured"
    assert "schlaftagebuch" in hass.data["frontend_panels"]
    assert hass.data["frontend_panels"]["schlaftagebuch"].require_admin is False

    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {**OPTIONS, "child_name": "Ben", "show_panel": False}
    )
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.title == "Schlaftagebuch Ben"
    assert entry.runtime_data.child == "Ben"
    assert "schlaftagebuch" not in hass.data["frontend_panels"]
    # Entity ids stay the same
    assert hass.states.get(SWITCH).name == "Ben Sleep"


async def test_switch_and_sensors(hass: HomeAssistant, entry: MockConfigEntry, freezer: FrozenDateTimeFactory) -> None:
    """Start and stop by two users."""
    tim = await hass.auth.async_create_user("Tim", group_ids=["system-users"])
    anna = await hass.auth.async_create_user("Anna", group_ids=["system-users"])
    assert hass.states.get(SWITCH).state == "off"
    assert value(hass, "asleep_or_awake_since") == "unknown"

    await switch(hass, "turn_on", tim.id)
    assert hass.states.get(SWITCH).state == "on"
    await pass_time(hass, freezer, minutes=30)
    assert float(value(hass, "sleep_today")) == 0.5
    # The other parent is late: nothing changes
    await switch(hass, "turn_on", anna.id)
    await pass_time(hass, freezer, minutes=60)
    await switch(hass, "turn_off", anna.id)

    assert hass.states.get(SWITCH).state == "off"
    assert float(value(hass, "sleep_today")) == 1.5
    assert float(value(hass, "naps_today")) == 1.5
    assert value(hass, "number_of_naps_today") == "1"
    assert value(hass, "last_night") == "unknown"
    assert value(hass, "asleep_or_awake_since") == "2026-12-30T15:30:00+00:00"
    [item] = entry.runtime_data.overview()["entries"]
    assert (item["started_by"], item["ended_by"], item["minutes"]) == ("Tim", "Anna", 90)
    await switch(hass, "turn_off", anna.id)
    assert len(entry.runtime_data.sleeps) == 1

    # A new day begins
    await pass_time(hass, freezer, hours=7, minutes=30)
    assert dt_util.now().hour == 0
    assert float(value(hass, "sleep_today")) == 0


async def test_accidental_start(hass: HomeAssistant, entry: MockConfigEntry, freezer: FrozenDateTimeFactory) -> None:
    """Less than a minute is not kept."""
    await switch(hass, "turn_on")
    freezer.tick(20)
    await switch(hass, "turn_off")
    assert entry.runtime_data.sleeps == []


async def test_kept_after_restart_and_removal(
    hass: HomeAssistant, entry: MockConfigEntry, freezer: FrozenDateTimeFactory, hass_storage: dict[str, Any]
) -> None:
    """A running sleep survives a reload, entries even the removal of the integration."""
    await switch(hass, "turn_on")
    assert len(hass_storage["sleep_diary.entries.mia"]["data"]["entries"]) == 1
    freezer.tick(timedelta(hours=1))
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(SWITCH).state == "on"
    await switch(hass, "turn_off")
    await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    again = MockConfigEntry(domain=DOMAIN, unique_id="mia", options=OPTIONS)
    again.add_to_hass(hass)
    assert await hass.config_entries.async_setup(again.entry_id)
    assert again.runtime_data.overview()["today"]["total"] == 60


async def add(hass: HomeAssistant, start: str, end: str, **data: str) -> None:
    """Call the action."""
    await hass.services.async_call(DOMAIN, "add_entry", {"start": start, "end": end, **data}, blocking=True)


async def test_add_entry_action(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """Add by action, in local time."""
    await add(hass, "2026-12-29 20:00:00", "2026-12-30 06:00:00", note="  Zahn  ")
    assert float(value(hass, "last_night")) == 10
    # The day begins in the evening before
    assert float(value(hass, "sleep_today")) == 10
    [item] = entry.runtime_data.overview()["entries"]
    assert (item["start"], item["note"], item["manual"]) == ("2026-12-29T19:00:00+00:00", "Zahn", True)


@pytest.mark.parametrize(
    ("start", "end", "error"),
    [
        ("2026-12-30 10:00", "2026-12-30 09:00", "end_before_start"),
        ("2026-12-30 10:00", "2026-12-30 10:00", "end_before_start"),
        ("2026-12-30 14:00", "2026-12-30 15:30", "in_future"),
        ("2026-12-27 10:00", "2026-12-28 10:01", "too_long"),
        ("2026-12-30 12:59", "2026-12-30 13:01", "overlap"),
        ("2026-12-30 11:30", "2026-12-30 12:01", "overlap"),
        ("2026-12-30 12:15", "2026-12-30 12:20", "overlap"),
        ("2026-12-30 11:00", "2026-12-30 14:00", "overlap"),
    ],
)
async def test_invalid_times(hass: HomeAssistant, entry: MockConfigEntry, start: str, end: str, error: str) -> None:
    """Impossible entries are refused and change nothing."""
    await add(hass, "2026-12-30 12:00", "2026-12-30 13:00")
    with pytest.raises(ServiceValidationError) as err:
        await add(hass, start, end)
    assert err.value.translation_key == error
    assert len(entry.runtime_data.sleeps) == 1


async def test_adjacent_and_older(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """Entries may touch each other and be added in any order, also while a sleep runs."""
    await switch(hass, "turn_on")
    await add(hass, "2026-12-30 12:00", "2026-12-30 13:00")
    await add(hass, "2026-12-30 13:00", "2026-12-30 15:00")
    await add(hass, "2026-12-30 09:00", "2026-12-30 10:00")
    starts = [s.start for s in entry.runtime_data.sleeps]
    assert starts == sorted(starts)
    assert entry.runtime_data.running


async def test_next_sleep_sensor(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """The suggestion is a time that automations can use; it can be turned off."""
    for day in range(23, 30):
        await add(hass, f"2026-12-{day} 09:30", f"2026-12-{day} 10:30")
        await add(hass, f"2026-12-{day} 19:30", f"2026-12-{day + 1} 06:30")
    await add(hass, "2026-12-30 09:30", "2026-12-30 10:30")
    state = hass.states.get("sensor.mia_next_sleep")
    assert state.state == "2026-12-30T18:30:00+00:00"
    assert (state.attributes["kind"], state.attributes["basis"]) == ("night", "learned")
    assert value(hass, "evening_sleep") == state.state
    await switch(hass, "turn_on")
    assert value(hass, "next_sleep") == value(hass, "evening_sleep") == "unknown"
    await switch(hass, "turn_off")
    hass.config_entries.async_update_entry(entry, options={**OPTIONS, "suggestions": False})
    await hass.async_block_till_done()
    assert entry.runtime_data.overview()["next"] is None


async def test_short_awake_switch_and_night(
    hass: HomeAssistant, entry: MockConfigEntry, freezer: FrozenDateTimeFactory
) -> None:
    """The second switch only works during a sleep; a night keeps its breaks."""
    awake = "switch.mia_shortly_awake"
    assert hass.states.get(awake).state == "unavailable"
    freezer.move_to("2026-12-30T19:00:00+00:00")
    await switch(hass, "turn_on")
    assert hass.states.get(awake).state == "off"
    for hours, action in ((3, "turn_on"), (0.25, "turn_off")):
        await pass_time(hass, freezer, hours=hours)
        await hass.services.async_call("switch", action, {"entity_id": awake}, blocking=True)
    assert hass.states.get(awake).state == "off"
    await pass_time(hass, freezer, hours=6.75)
    await switch(hass, "turn_off")
    night = entry.runtime_data.overview()["last_night"]
    assert (night["minutes"], night["wakeups"], night["awake"]) == (585, 1, 15)
    assert await hass.config_entries.async_reload(entry.entry_id)
    assert len(entry.runtime_data.sleeps[0].breaks) == 1


async def test_add_entry_needs_child(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """With several children the action has to name one."""
    other = MockConfigEntry(domain=DOMAIN, unique_id="ben", options={**OPTIONS, "child_name": "Ben"})
    other.add_to_hass(hass)
    assert await hass.config_entries.async_setup(other.entry_id)
    with pytest.raises(ServiceValidationError) as err:
        await add(hass, "2026-12-30 10:00", "2026-12-30 11:00")
    assert err.value.translation_key == "child_missing"
    await add(hass, "2026-12-30 10:00", "2026-12-30 11:00", child=other.entry_id)
    assert (len(entry.runtime_data.sleeps), len(other.runtime_data.sleeps)) == (0, 1)
