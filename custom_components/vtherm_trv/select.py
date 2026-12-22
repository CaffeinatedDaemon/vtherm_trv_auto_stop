"""Per-thermostat level select of the TRV guard."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from . import TrvGuardConfigEntry
from .decision import Level
from .entity import TrvGuardEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: TrvGuardConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities(
        TrvGuardLevelSelect(hass, guard) for guard in entry.runtime_data.guards.values()
    )


class TrvGuardLevelSelect(TrvGuardEntity, SelectEntity, RestoreEntity):
    """How cautiously the guard holds and releases: instant, fast, medium, slow."""

    _attr_entity_category = EntityCategory.CONFIG
    _attr_options = [level.value for level in Level]

    def __init__(self, hass: HomeAssistant, guard) -> None:
        super().__init__(hass, guard, "level")

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last = await self.async_get_last_state()
        # Restored before the guard starts, so the first decision uses the saved level.
        if last is not None and last.state in self._attr_options:
            self._guard.detector.set_level(Level(last.state))

    @property
    def current_option(self) -> str:
        return self._guard.level.value

    async def async_select_option(self, option: str) -> None:
        await self._guard.async_set_level(Level(option))
