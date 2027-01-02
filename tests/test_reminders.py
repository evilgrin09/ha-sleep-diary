"""Tests of the alarm and of the messages about a forgotten stop."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import Context, HomeAssistant, ServiceCall
from homeassistant.util import dt as dt_util
import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
    async_mock_service,
)

from custom_components.sleep_diary.manager import SleepDiary, SleepError

PHONES = ["notify.mobile_app_tim", "notify.mobile_app_anna"]


class Phone:
    """The messages of one phone, and time that passes minute by minute."""

    def __init__(self, hass: HomeAssistant, entry: MockConfigEntry, freezer: Any, calls: list[ServiceCall]) -> None:
        """Initialize."""
        self.hass, self.entry, self.freezer, self.calls = hass, entry, freezer, calls

    @property
    def diary(self) -> SleepDiary:
        """The diary."""
        return self.entry.runtime_data

    async def wait(self, minutes: int) -> list[str]:
        """Titles that arrive in the next minutes."""
        self.calls.clear()
        for _ in range(minutes):
            self.freezer.tick(timedelta(minutes=1))
            async_fire_time_changed(self.hass, dt_util.utcnow())
            await self.hass.async_block_till_done()
        return self.titles()

    def titles(self) -> list[str]:
        """Titles, or the command to take a message back."""
        return [c.data.get("title") or c.data["message"] for c in self.calls]

    async def tap(self, name: str) -> None:
        """Tap a button of the latest message."""
        last = [c for c in self.calls if "actions" in c.data["data"]][-1]
        [action] = [a["action"] for a in last.data["data"]["actions"] if f"|{name}|" in a["action"]]
        self.calls.clear()
        self.hass.bus.async_fire("mobile_app_notification_action", {"action": action}, context=Context(user_id="u1"))
        await self.hass.async_block_till_done()


@pytest.fixture
async def phone(hass: HomeAssistant, entry: MockConfigEntry, freezer: FrozenDateTimeFactory) -> Phone:
    """Two phones; the messages of the first one."""
    calls = async_mock_service(hass, "notify", "mobile_app_tim")
    async_mock_service(hass, "notify", "mobile_app_anna")
    hass.config.language = "de"
    hass.config_entries.async_update_entry(entry, options={**entry.options, "notify_targets": PHONES})
    await hass.async_block_till_done()
    return Phone(hass, entry, freezer, calls)


async def test_alarm(phone: Phone) -> None:
    """One message after one hour, later again after 15 minutes, then the child wakes up."""
    await phone.diary.async_start(None)
    await phone.diary.async_set_alarm(60)
    assert await phone.wait(59) == []
    assert await phone.wait(5) == ["Mia schläft noch"]
    data = phone.calls[0].data
    assert data["message"] == "Schläft seit 15:00 Uhr (1:00 Std.). Langsam wecken?"
    assert data["data"]["push"] == {"interruption-level": "time-sensitive"}
    assert data["data"]["url"] == f"/schlaftagebuch?child={phone.entry.entry_id}"
    await phone.tap("later")
    assert phone.titles() == ["clear_notification"]
    assert await phone.wait(14) == []
    assert await phone.wait(1) == ["Mia schläft noch"]
    await phone.tap("stop")
    assert phone.diary.running is None
    assert phone.diary.sleeps[0].ended_by == "u1"
    assert phone.titles() == ["clear_notification"]


async def test_alarm_moves_with_the_start_and_can_be_removed(phone: Phone) -> None:
    """The alarm is a duration; times in the past are refused."""
    await phone.diary.async_start(None)
    await phone.diary.async_set_alarm(60)
    start = dt_util.utcnow() - timedelta(minutes=20)
    await phone.diary.async_update(None, phone.diary.sleeps[0].id, {"start": start})
    assert await phone.wait(39) == []
    assert await phone.wait(1) == ["Mia schläft noch"]
    with pytest.raises(SleepError) as err:
        await phone.diary.async_set_alarm(30)
    assert err.value.code == "alarm_in_past"
    await phone.diary.async_set_alarm(90)
    await phone.diary.async_set_alarm(None)
    assert await phone.wait(60) == []


async def test_no_alarm_while_awake(phone: Phone) -> None:
    """Shortly awake: the alarm waits until the child sleeps again. After the end there is none."""
    await phone.diary.async_start(None)
    await phone.diary.async_set_alarm(30)
    await phone.wait(20)
    await phone.diary.async_break(None, True)
    assert await phone.wait(20) == []
    await phone.diary.async_break(None, False)
    assert await phone.wait(1) == ["Mia schläft noch"]
    await phone.diary.async_stop(None)
    assert await phone.wait(240) == ["clear_notification"] or phone.titles() == []


async def test_usual_alarm_only_for_naps(hass: HomeAssistant, phone: Phone, freezer: FrozenDateTimeFactory) -> None:
    """The alarm of the settings is set for every nap, not for the night."""
    hass.config_entries.async_update_entry(phone.entry, options={**phone.entry.options, "nap_alarm": 45})
    await hass.async_block_till_done()
    await phone.diary.async_start(None)
    assert phone.diary.overview()["running"]["alarm"] == "2026-12-30T14:45:00+00:00"
    await phone.wait(1)
    await phone.diary.async_stop(None)
    freezer.move_to("2026-12-30T19:00:00+00:00")
    await phone.diary.async_start(None)
    assert phone.diary.overview()["running"]["alarm"] is None


async def test_forgotten_nap(hass: HomeAssistant, phone: Phone) -> None:
    """Asks after three hours, every hour, at most three times; also after a restart."""
    hass.config_entries.async_update_entry(phone.entry, options={**phone.entry.options, "night_start": "23:00:00"})
    await hass.async_block_till_done()
    await phone.diary.async_start(None)
    assert await phone.wait(179) == []
    assert phone.diary.overview()["forgotten"] is False
    assert await phone.wait(1) == ["Schläft Mia noch?"]
    assert phone.diary.overview()["forgotten"] is True
    assert await hass.config_entries.async_reload(phone.entry.entry_id)
    await hass.async_block_till_done()
    assert await phone.wait(59) == []
    assert await phone.wait(121) == ["Schläft Mia noch?"] * 2
    # Answered: one more hour of silence, then it asks again
    await phone.tap("still")
    assert phone.titles() == ["clear_notification"]
    assert await phone.wait(59) == []
    assert await phone.wait(1) == ["Schläft Mia noch?"]


async def test_forgotten_night(phone: Phone, freezer: FrozenDateTimeFactory) -> None:
    """A night may last longer than a nap."""
    freezer.move_to("2026-12-30T19:00:00+00:00")
    await phone.diary.async_start(None)
    assert await phone.wait(13 * 60 - 1) == []
    assert await phone.wait(1) == ["Schläft Mia noch?"]


async def test_forgotten_break(phone: Phone) -> None:
    """Shortly awake for an hour: probably got up."""
    await phone.diary.async_start(None)
    await phone.wait(30)
    await phone.diary.async_break(None, True)
    assert await phone.wait(59) == []
    assert await phone.wait(1) == ["Ist Mia aufgestanden?"]
    await phone.tap("got_up")
    assert phone.diary.overview()["entries"][0]["minutes"] == 30


async def test_turned_off_and_broken_phone(hass: HomeAssistant, phone: Phone, caplog: pytest.LogCaptureFixture) -> None:
    """Limits of 0 never ask; a phone that is gone does not stop the other one."""
    options = {**phone.entry.options, "nap_limit": 0, "night_limit": 0}
    hass.config_entries.async_update_entry(
        phone.entry, options={**options, "notify_targets": ["notify.mobile_app_gone", *PHONES]}
    )
    await hass.async_block_till_done()
    await phone.diary.async_start(None)
    await phone.diary.async_set_alarm(10)
    assert await phone.wait(600) == ["Mia schläft noch"]
    assert "mobile_app_gone" in caplog.text


async def test_old_message_does_nothing(hass: HomeAssistant, phone: Phone) -> None:
    """A button of an earlier sleep must not end the current one."""
    await phone.diary.async_start(None)
    await phone.diary.async_set_alarm(5)
    await phone.wait(5)
    old = list(phone.calls)
    await phone.diary.async_stop(None)
    await phone.wait(5)
    await phone.diary.async_start(None)
    phone.calls.extend(old)
    await phone.tap("stop")
    assert phone.diary.running is not None
