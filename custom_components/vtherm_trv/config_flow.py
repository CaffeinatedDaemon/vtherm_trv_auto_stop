"""Config and options flow of VTherm TRV Guard."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import selector

from .const import (
    ATTR_IS_OVER_CLIMATE,
    CONF_PARK_TEMPERATURE,
    CONF_RESTART_GAP,
    CONF_STOP_MARGIN,
    CONF_THERMOSTATS,
    DEFAULT_RESTART_GAP,
    DEFAULT_STOP_MARGIN,
    DOMAIN,
    VTHERM_DOMAIN,
)


def _schema(defaults: dict[str, Any]) -> vol.Schema:
    park = defaults.get(CONF_PARK_TEMPERATURE)
    return vol.Schema(
        {
            vol.Required(
                CONF_THERMOSTATS, default=defaults.get(CONF_THERMOSTATS, [])
            ): selector.EntitySelector(
                selector.EntitySelectorConfig(
                    domain="climate", integration=VTHERM_DOMAIN, multiple=True
                )
            ),
            vol.Required(
                CONF_STOP_MARGIN, default=defaults.get(CONF_STOP_MARGIN, DEFAULT_STOP_MARGIN)
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=-1, max=1, step=0.1, unit_of_measurement="°C",
                    mode=selector.NumberSelectorMode.BOX,
                )
            ),
            vol.Required(
                CONF_RESTART_GAP, default=defaults.get(CONF_RESTART_GAP, DEFAULT_RESTART_GAP)
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=0, max=2, step=0.1, unit_of_measurement="°C",
                    mode=selector.NumberSelectorMode.BOX,
                )
            ),
            vol.Optional(
                CONF_PARK_TEMPERATURE,
                description={"suggested_value": park} if park is not None else None,
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=4, max=15, step=0.5, unit_of_measurement="°C",
                    mode=selector.NumberSelectorMode.BOX,
                )
            ),
        }
    )


def _validate(hass: HomeAssistant, user_input: dict[str, Any]) -> dict[str, str]:
    """Only over_climate thermostats can be guarded (they drive TRV climates)."""
    for entity_id in user_input.get(CONF_THERMOSTATS, []):
        state = hass.states.get(entity_id)
        if state is None:
            return {CONF_THERMOSTATS: "invalid_entity"}
        if state.attributes.get(ATTR_IS_OVER_CLIMATE) is not True:
            return {CONF_THERMOSTATS: "not_over_climate"}
    if not user_input.get(CONF_THERMOSTATS):
        return {CONF_THERMOSTATS: "no_thermostat"}
    return {}


class TrvGuardConfigFlow(ConfigFlow, domain=DOMAIN):
    """Single-entry config flow."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        await self.async_set_unique_id(DOMAIN)
        self._abort_if_unique_id_configured()
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = _validate(self.hass, user_input)
            if not errors:
                return self.async_create_entry(title="VTherm TRV Guard", data=user_input)
        return self.async_show_form(
            step_id="user", data_schema=_schema(user_input or {}), errors=errors
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return TrvGuardOptionsFlow()


class TrvGuardOptionsFlow(OptionsFlow):
    """Edit the guarded thermostats and the thresholds."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = _validate(self.hass, user_input)
            if not errors:
                return self.async_create_entry(data=user_input)
        defaults = user_input or {**self.config_entry.data, **self.config_entry.options}
        return self.async_show_form(
            step_id="init", data_schema=_schema(defaults), errors=errors
        )
