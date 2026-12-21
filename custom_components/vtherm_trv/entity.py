"""Shared base of the per-thermostat entities."""

from __future__ import annotations

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import Entity

from .const import DOMAIN, SIGNAL_GUARD_UPDATED
from .guard import TrvGuard


def vtherm_device_info(hass: HomeAssistant, vtherm_entity_id: str) -> DeviceInfo | None:
    """Device of the thermostat, so the guard entities show up next to it."""
    entry = er.async_get(hass).async_get(vtherm_entity_id)
    if entry is None or entry.device_id is None:
        return None
    device = dr.async_get(hass).async_get(entry.device_id)
    if device is None:
        return None
    return DeviceInfo(identifiers=device.identifiers)


class TrvGuardEntity(Entity):
    """An entity bound to one guard, shown on the thermostat's own device."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, hass: HomeAssistant, guard: TrvGuard, key: str) -> None:
        self._guard = guard
        self._attr_translation_key = key
        self._attr_unique_id = f"{DOMAIN}_{guard.vtherm_entity_id}_{key}"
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
