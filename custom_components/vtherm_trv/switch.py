"""Per-thermostat enable switch of the TRV guard."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import STATE_OFF
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from . import TrvGuardConfigEntry
from .entity import TrvGuardEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: TrvGuardConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities(
        TrvGuardSwitch(hass, guard) for guard in entry.runtime_data.guards.values()
    )


class TrvGuardSwitch(TrvGuardEntity, SwitchEntity, RestoreEntity):
    """Turns the guard on or off for one thermostat. On by default."""

    def __init__(self, hass: HomeAssistant, guard) -> None:
        super().__init__(hass, guard, "guard_enabled")

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last = await self.async_get_last_state()
        # Set before the guard starts, so a disabled guard never holds at startup.
        self._guard.enabled = not (last is not None and last.state == STATE_OFF)

    @property
    def is_on(self) -> bool:
        return self._guard.enabled

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._guard.async_set_enabled(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._guard.async_set_enabled(False)
