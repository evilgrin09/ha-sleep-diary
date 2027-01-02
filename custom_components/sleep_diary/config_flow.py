"""Config flow of the sleep diary."""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import selector
from homeassistant.util import dt as dt_util, slugify
import voluptuous as vol

from . import reminders
from .const import (
    CONF_BIRTH_DATE,
    CONF_CHILD_NAME,
    CONF_NAP_ALARM,
    CONF_NAP_LIMIT,
    CONF_NIGHT_END,
    CONF_NIGHT_LIMIT,
    CONF_NIGHT_START,
    CONF_NOTIFY,
    CONF_SHOW_PANEL,
    CONF_SUGGESTIONS,
    DEFAULT_NAP_LIMIT,
    DEFAULT_NIGHT_END,
    DEFAULT_NIGHT_LIMIT,
    DEFAULT_NIGHT_START,
    DOMAIN,
    NAME,
)


def _hours() -> selector.NumberSelector:
    return selector.NumberSelector(
        selector.NumberSelectorConfig(
            min=0, max=24, step=0.5, unit_of_measurement="h", mode=selector.NumberSelectorMode.BOX
        )
    )


def _schema(hass: HomeAssistant, values: dict[str, Any] | None) -> vol.Schema:
    """The form; phones that are gone stay selectable as long as they are selected."""
    targets = reminders.available_targets(hass)
    targets += [t for t in (values or {}).get(CONF_NOTIFY, []) if t not in targets]
    return vol.Schema(
        {
            vol.Required(CONF_CHILD_NAME): selector.TextSelector(),
            vol.Optional(CONF_BIRTH_DATE): selector.DateSelector(),
            vol.Required(CONF_NIGHT_START, default=DEFAULT_NIGHT_START): selector.TimeSelector(),
            vol.Required(CONF_NIGHT_END, default=DEFAULT_NIGHT_END): selector.TimeSelector(),
            vol.Required(CONF_SUGGESTIONS, default=True): selector.BooleanSelector(),
            vol.Optional(CONF_NOTIFY, default=[]): selector.SelectSelector(
                selector.SelectSelectorConfig(options=targets, multiple=True)
            ),
            vol.Required(CONF_NAP_ALARM, default=0): selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=0, max=240, step=5, unit_of_measurement="min", mode=selector.NumberSelectorMode.BOX
                )
            ),
            vol.Required(CONF_NAP_LIMIT, default=DEFAULT_NAP_LIMIT): _hours(),
            vol.Required(CONF_NIGHT_LIMIT, default=DEFAULT_NIGHT_LIMIT): _hours(),
            vol.Required(CONF_SHOW_PANEL, default=True): selector.BooleanSelector(),
        }
    )


def _validate(user_input: dict[str, Any]) -> dict[str, str]:
    user_input[CONF_CHILD_NAME] = user_input[CONF_CHILD_NAME].strip()
    if not user_input[CONF_CHILD_NAME]:
        return {CONF_CHILD_NAME: "name_missing"}
    birth = user_input.get(CONF_BIRTH_DATE)
    if birth and birth > dt_util.now().date().isoformat():
        return {CONF_BIRTH_DATE: "birth_in_future"}
    if user_input[CONF_NIGHT_START] == user_input[CONF_NIGHT_END]:
        return {CONF_NIGHT_END: "same_times"}
    return {}


class SleepDiaryConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle the config flow; every child is an entry of its own."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Ask for the child and the night times."""
        errors: dict[str, str] = {}
        if user_input is not None and not (errors := _validate(user_input)):
            await self.async_set_unique_id(slugify(user_input[CONF_CHILD_NAME]))
            self._abort_if_unique_id_configured()
            return self.async_create_entry(title=f"{NAME} {user_input[CONF_CHILD_NAME]}", data={}, options=user_input)
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(_schema(self.hass, user_input), user_input),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Return the options flow."""
        return SleepDiaryOptionsFlow()


class SleepDiaryOptionsFlow(OptionsFlow):
    """Change the same settings later."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Manage the options."""
        errors: dict[str, str] = {}
        if user_input is not None and not (errors := _validate(user_input)):
            return self.async_create_entry(data=user_input)
        values = user_input or dict(self.config_entry.options)
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(_schema(self.hass, values), values),
            errors=errors,
        )
