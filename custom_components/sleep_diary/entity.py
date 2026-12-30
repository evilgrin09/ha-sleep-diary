"""Base entity of the sleep diary."""

from __future__ import annotations

from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import Entity

from .const import DOMAIN, SIGNAL_UPDATED
from .manager import SleepDiary, SleepDiaryConfigEntry


class SleepDiaryEntity(Entity):
    """An entity on the device of the child."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, entry: SleepDiaryConfigEntry, key: str) -> None:
        """Initialize the entity."""
        self.diary: SleepDiary = entry.runtime_data
        self._attr_translation_key = key
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)}, name=self.diary.child, entry_type=DeviceEntryType.SERVICE
        )

    async def async_added_to_hass(self) -> None:
        """Follow the diary."""
        self._refresh()
        self.async_on_remove(async_dispatcher_connect(self.hass, SIGNAL_UPDATED, self._updated))

    @callback
    def _updated(self, entry_id: str) -> None:
        if entry_id != self.diary.entry_id:
            return
        self._refresh()
        self.async_write_ha_state()

    @callback
    def _refresh(self) -> None:
        """Take over new values."""
