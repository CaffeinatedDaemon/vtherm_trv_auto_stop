"""Per-thermostat stop margin and restart gap of the TRV guard."""

from __future__ import annotations

from homeassistant.components.number import NumberMode, RestoreNumber
from homeassistant.const import EntityCategory, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import TrvGuardConfigEntry
from .entity import TrvGuardEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: TrvGuardConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    entities = []
    for guard in entry.runtime_data.guards.values():
        entities.append(TrvGuardStopMarginNumber(hass, guard))
        entities.append(TrvGuardRestartGapNumber(hass, guard))
    async_add_entities(entities)


class _TrvGuardNumber(TrvGuardEntity, RestoreNumber):
    """A per-room threshold. The integration options only seed a new room."""

    _attr_entity_category = EntityCategory.CONFIG
    _attr_mode = NumberMode.BOX
    _attr_native_step = 0.1
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last = await self.async_get_last_number_data()
        # Restored before the guard starts, so the first decision uses the room's value.
        if last is not None and last.native_value is not None:
            self._apply(float(last.native_value))

    def _apply(self, value: float) -> None:
        raise NotImplementedError


class TrvGuardStopMarginNumber(_TrvGuardNumber):
    """Hold once the room reaches target + this."""

    _attr_native_min_value = -1.0
    _attr_native_max_value = 1.0

    def __init__(self, hass: HomeAssistant, guard) -> None:
        super().__init__(hass, guard, "stop_margin")

    def _apply(self, value: float) -> None:
        self._guard.stop_margin = value

    @property
    def native_value(self) -> float:
        return self._guard.stop_margin

    async def async_set_native_value(self, value: float) -> None:
        await self._guard.async_set_thresholds(stop_margin=value)


class TrvGuardRestartGapNumber(_TrvGuardNumber):
    """Release once the room falls to target - this."""

    _attr_native_min_value = 0.0
    _attr_native_max_value = 2.0

    def __init__(self, hass: HomeAssistant, guard) -> None:
        super().__init__(hass, guard, "restart_gap")

    def _apply(self, value: float) -> None:
        self._guard.restart_gap = value

    @property
    def native_value(self) -> float:
        return self._guard.restart_gap

    async def async_set_native_value(self, value: float) -> None:
        await self._guard.async_set_thresholds(restart_gap=value)
