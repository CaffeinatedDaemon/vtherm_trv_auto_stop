"""Config and options flow of VTherm TRV Guard."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import selector

from .const import (
    ATTR_IS_OVER_CLIMATE,
    ATTR_OVER_CLIMATE,
    CONF_PARK_TEMPERATURE,
    CONF_RESTART_GAP,
    CONF_STOP_MARGIN,
    CONF_THERMOSTATS,
    CONF_Z2M_BASE_TOPIC,
    CONF_Z2M_FILTER,
    DEFAULT_RESTART_GAP,
    DEFAULT_STOP_MARGIN,
    DEFAULT_Z2M_BASE_TOPIC,
    DOMAIN,
    VTHERM_DOMAIN,
)


def _is_eligible(hass: HomeAssistant, entity_id: str) -> bool:
    """An over_climate VTherm, i.e. one that drives TRV climate entities.

    Read from three published markers, so a thermostat whose state has not
    been fully written yet (just after a restart) is still recognized.
    """
    state = hass.states.get(entity_id)
    if state is None:
        return False
    attrs = state.attributes
    configuration = attrs.get("configuration") or {}
    return (
        attrs.get(ATTR_IS_OVER_CLIMATE) is True
        or ATTR_OVER_CLIMATE in attrs
        or configuration.get("type") == "over_climate"
    )


def _eligible_thermostats(hass: HomeAssistant) -> list[str]:
    registry = er.async_get(hass)
    return sorted(
        entry.entity_id
        for entry in registry.entities.values()
        if entry.platform == VTHERM_DOMAIN
        and entry.domain == "climate"
        and not entry.disabled
        and _is_eligible(hass, entry.entity_id)
    )


def _schema(hass: HomeAssistant, defaults: dict[str, Any]) -> vol.Schema:
    park = defaults.get(CONF_PARK_TEMPERATURE)
    selected = list(defaults.get(CONF_THERMOSTATS, []))
    # Only offer thermostats the guard can work with; keep the current choice
    # listed even if one of them is momentarily not recognized.
    offered = sorted(set(_eligible_thermostats(hass)) | set(selected))
    return vol.Schema(
        {
            vol.Required(CONF_THERMOSTATS, default=selected): selector.EntitySelector(
                selector.EntitySelectorConfig(
                    domain="climate",
                    integration=VTHERM_DOMAIN,
                    include_entities=offered,
                    multiple=True,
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
            vol.Required(
                CONF_Z2M_FILTER, default=defaults.get(CONF_Z2M_FILTER, False)
            ): selector.BooleanSelector(),
            vol.Required(
                CONF_Z2M_BASE_TOPIC,
                default=defaults.get(CONF_Z2M_BASE_TOPIC, DEFAULT_Z2M_BASE_TOPIC),
            ): selector.TextSelector(),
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


def _thermostat_list(user_input: dict[str, Any]) -> list[str]:
    """The selector gives a list; tolerate a single id from an older frontend."""
    value = user_input.get(CONF_THERMOSTATS) or []
    return [value] if isinstance(value, str) else list(value)


def _validate(
    hass: HomeAssistant, user_input: dict[str, Any]
) -> tuple[dict[str, str], dict[str, str]]:
    """Return (errors, description placeholders). Names the thermostat at fault."""
    thermostats = _thermostat_list(user_input)
    if not thermostats:
        return {CONF_THERMOSTATS: "no_thermostat"}, {}
    for entity_id in thermostats:
        if hass.states.get(entity_id) is None:
            return {CONF_THERMOSTATS: "invalid_entity"}, {"entity": entity_id}
        if not _is_eligible(hass, entity_id):
            return {CONF_THERMOSTATS: "not_over_climate"}, {"entity": entity_id}
    return {}, {}


class TrvGuardConfigFlow(ConfigFlow, domain=DOMAIN):
    """Single-entry config flow."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        await self.async_set_unique_id(DOMAIN)
        self._abort_if_unique_id_configured()
        errors: dict[str, str] = {}
        placeholders: dict[str, str] = {"entity": ""}
        if user_input is not None:
            user_input = {**user_input, CONF_THERMOSTATS: _thermostat_list(user_input)}
            errors, found = _validate(self.hass, user_input)
            placeholders.update(found)
            if not errors:
                return self.async_create_entry(title="VTherm TRV Guard", data=user_input)
        return self.async_show_form(
            step_id="user",
            data_schema=_schema(self.hass, user_input or {}),
            errors=errors,
            description_placeholders=placeholders,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return TrvGuardOptionsFlow()


class TrvGuardOptionsFlow(OptionsFlow):
    """Edit the guarded thermostats and the thresholds."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        placeholders: dict[str, str] = {"entity": ""}
        if user_input is not None:
            user_input = {**user_input, CONF_THERMOSTATS: _thermostat_list(user_input)}
            errors, found = _validate(self.hass, user_input)
            placeholders.update(found)
            if not errors:
                return self.async_create_entry(data=user_input)
        defaults = user_input or {**self.config_entry.data, **self.config_entry.options}
        return self.async_show_form(
            step_id="init",
            data_schema=_schema(self.hass, defaults),
            errors=errors,
            description_placeholders=placeholders,
        )
