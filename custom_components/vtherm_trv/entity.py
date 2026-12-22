"""Shared base of the per-thermostat entities."""

from __future__ import annotations

from homeassistant.const import ATTR_FRIENDLY_NAME
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import Entity

from .const import DOMAIN, SIGNAL_GUARD_UPDATED
from .guard import TrvGuard

# Entity names, after the thermostat's name: "Living Room TRV guard level".
# The names are set here rather than through translations so that the room is
# always part of the name, whether or not the entity lands on the thermostat's
# device, and in every list Home Assistant shows.
ENTITY_LABELS: dict[str, str] = {
    "guard_enabled": "TRV guard",
    "holding": "TRV guard holding",
    "status": "TRV guard status",
    "level": "TRV guard level",
    "stop_margin": "TRV guard stop margin",
    "restart_gap": "TRV guard restart gap",
    "release": "TRV guard release hold",
}


def _vtherm_device(hass: HomeAssistant, vtherm_entity_id: str) -> dr.DeviceEntry | None:
    entry = er.async_get(hass).async_get(vtherm_entity_id)
    if entry is None or entry.device_id is None:
        return None
    return dr.async_get(hass).async_get(entry.device_id)


def vtherm_device_info(hass: HomeAssistant, vtherm_entity_id: str) -> DeviceInfo | None:
    """Device of the thermostat, so the guard entities show up next to it."""
    device = _vtherm_device(hass, vtherm_entity_id)
    return None if device is None else DeviceInfo(identifiers=device.identifiers)


def vtherm_display_name(hass: HomeAssistant, vtherm_entity_id: str) -> str:
    """The name the user knows the thermostat by (its room, usually)."""
    device = _vtherm_device(hass, vtherm_entity_id)
    if device is not None and (device.name_by_user or device.name):
        return device.name_by_user or device.name
    entry = er.async_get(hass).async_get(vtherm_entity_id)
    if entry is not None and (entry.name or entry.original_name):
        return entry.name or entry.original_name
    state = hass.states.get(vtherm_entity_id)
    if state is not None and state.attributes.get(ATTR_FRIENDLY_NAME):
        return state.attributes[ATTR_FRIENDLY_NAME]
    return vtherm_entity_id.split(".", 1)[-1].replace("_", " ").title()


class TrvGuardEntity(Entity):
    """An entity bound to one guard, shown on the thermostat's own device."""

    _attr_has_entity_name = False
    _attr_should_poll = False

    def __init__(self, hass: HomeAssistant, guard: TrvGuard, key: str) -> None:
        self._guard = guard
        # Kept for the state translations and for the dashboard widget, which
        # finds the guard entities on the thermostat's device by this key.
        self._attr_translation_key = key
        self._attr_unique_id = f"{DOMAIN}_{guard.vtherm_entity_id}_{key}"
        self._attr_name = f"{vtherm_display_name(hass, guard.vtherm_entity_id)} {ENTITY_LABELS[key]}"
        # Must be known before the entity is registered to land on the device.
        self._attr_device_info = vtherm_device_info(hass, guard.vtherm_entity_id)

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                SIGNAL_GUARD_UPDATED.format(self._guard.vtherm_entity_id),
                self._on_guard_updated,
            )
        )

    @callback
    def _on_guard_updated(self) -> None:
        self.async_write_ha_state()
