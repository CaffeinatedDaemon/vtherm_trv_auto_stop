"""Per-thermostat "Release hold" button of the TRV guard (manual recovery)."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import TrvGuardConfigEntry
from .entity import TrvGuardEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: TrvGuardConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities(
        TrvGuardReleaseButton(hass, guard) for guard in entry.runtime_data.guards.values()
    )


class TrvGuardReleaseButton(TrvGuardEntity, ButtonEntity):
    """Hands the thermostat back to VTherm, whoever placed the hold.

    For recovery only: if the room is still at target and the guard is on, the
    guard holds it again, this time as its own.
    """

    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, hass: HomeAssistant, guard) -> None:
        super().__init__(hass, guard, "release")

    async def async_press(self) -> None:
        await self._guard.async_force_release()
