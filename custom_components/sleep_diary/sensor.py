"""Sensors of the sleep diary."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import UnitOfTime
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .entity import SleepDiaryEntity
from .manager import SleepDiaryConfigEntry


@dataclass(frozen=True, kw_only=True)
class SleepSensorDescription(SensorEntityDescription):
    """Describes a sensor calculated from the overview of the diary."""

    value_fn: Callable[[dict[str, Any]], Any]
    attributes_fn: Callable[[dict[str, Any]], dict[str, Any]] | None = None


def _duration(key: str, value_fn: Callable[[dict[str, Any]], Any]) -> SleepSensorDescription:
    return SleepSensorDescription(
        key=key,
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.MINUTES,
        suggested_unit_of_measurement=UnitOfTime.HOURS,
        suggested_display_precision=1,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=value_fn,
    )


SENSORS: tuple[SleepSensorDescription, ...] = (
    _duration("sleep_today", lambda o: o["today"]["total"]),
    _duration("naps_today", lambda o: o["today"]["nap"]),
    _duration("last_night", lambda o: o["last_night"] and o["last_night"]["minutes"]),
    SleepSensorDescription(
        key="nap_count",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda o: o["today"]["naps"],
    ),
    SleepSensorDescription(
        key="next_sleep",
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=lambda o: o["next"] and o["next"]["kind"] and dt_util.parse_datetime(o["next"]["at"]),
        attributes_fn=lambda o: (
            {
                "kind": o["next"]["kind"],
                "earliest": o["next"]["from"],
                "latest": o["next"]["to"],
                "basis": o["next"]["basis"],
            }
            if o["next"] and o["next"]["kind"]
            else {}
        ),
    ),
    # Tonight's bedtime, all day long while the child is awake
    SleepSensorDescription(
        key="evening_sleep",
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=lambda o: o["next"] and o["next"]["kind"] and dt_util.parse_datetime(o["next"]["evening"]["at"]),
        attributes_fn=lambda o: (
            {
                "earliest": o["next"]["evening"]["from"],
                "latest": o["next"]["evening"]["to"],
                "shift": o["next"]["evening"]["shift"],
                "basis": o["next"]["basis"],
            }
            if o["next"] and o["next"]["kind"]
            else {}
        ),
    ),
    # Asleep or awake since, depending on the switch
    SleepSensorDescription(
        key="since",
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=lambda o: o["since"] and dt_util.parse_datetime(o["since"]),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: SleepDiaryConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Set up the sensors."""
    async_add_entities(SleepSensor(entry, description) for description in SENSORS)


class SleepSensor(SleepDiaryEntity, SensorEntity):
    """A figure of the diary."""

    entity_description: SleepSensorDescription

    def __init__(self, entry: SleepDiaryConfigEntry, description: SleepSensorDescription) -> None:
        """Initialize the sensor."""
        super().__init__(entry, description.key)
        self.entity_description = description

    @callback
    def _refresh(self) -> None:
        overview = self.diary.overview()
        self._attr_native_value = self.entity_description.value_fn(overview)
        if self.entity_description.attributes_fn:
            self._attr_extra_state_attributes = self.entity_description.attributes_fn(overview)
