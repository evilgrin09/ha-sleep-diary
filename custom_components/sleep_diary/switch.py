"""Switches of the sleep diary: the child sleeps, and is shortly awake meanwhile."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .entity import SleepDiaryEntity
from .manager import SleepDiaryConfigEntry


async def async_setup_entry(
    hass: HomeAssistant, entry: SleepDiaryConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Set up the switch."""
    async_add_entities([SleepSwitch(entry, "sleep"), ShortAwakeSwitch(entry, "short_awake")])


class DiarySwitch(SleepDiaryEntity, SwitchEntity):
    """Common part of the switches."""

    def _user_id(self) -> str | None:
        return self._context.user_id if self._context else None


class SleepSwitch(DiarySwitch):
    """Start and stop of the sleep."""

    @property
    def is_on(self) -> bool:
        """Whether the child sleeps."""
        return self.diary.running is not None

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Start the sleep; nothing happens if somebody else already did."""
        if not self.is_on:
            await self.diary.async_start(self._user_id())

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Stop the sleep."""
        if self.is_on:
            await self.diary.async_stop(self._user_id())


class ShortAwakeSwitch(DiarySwitch):
    """Awake for a moment, without ending the sleep; only available during a sleep."""

    @property
    def available(self) -> bool:
        """Whether a sleep is running."""
        return self.diary.running is not None

    @property
    def is_on(self) -> bool:
        """Whether the child is shortly awake."""
        return self.diary.running is not None and self.diary.running.open_break is not None

    async def async_turn_on(self, **kwargs: Any) -> None:
        """The child is awake."""
        await self.diary.async_break(self._user_id(), True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """The child sleeps again."""
        await self.diary.async_break(self._user_id(), False)
