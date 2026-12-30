"""Fixtures of the sleep diary tests."""

from __future__ import annotations

from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.sleep_diary.const import DOMAIN


@pytest.fixture(autouse=True)
async def _environment(hass: HomeAssistant, enable_custom_integrations: None, freezer: FrozenDateTimeFactory) -> None:
    await hass.config.async_set_time_zone("Europe/Berlin")
    # Wednesday, 15:00 local time
    freezer.move_to("2026-12-30T14:00:00+00:00")


@pytest.fixture
async def entry(hass: HomeAssistant, _environment: None) -> MockConfigEntry:
    """Return the set up integration."""
    assert await async_setup_component(hass, "homeassistant", {})
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Schlaftagebuch Mia",
        unique_id="mia",
        options={"child_name": "Mia", "night_start": "19:00:00", "night_end": "07:00:00", "show_panel": True},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry
