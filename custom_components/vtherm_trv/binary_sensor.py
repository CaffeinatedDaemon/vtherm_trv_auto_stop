"""Per-thermostat "holding" sensor of the TRV guard."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import BinarySensorEntity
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
        TrvGuardHoldingSensor(hass, guard) for guard in entry.runtime_data.guards.values()
    )


class TrvGuardHoldingSensor(TrvGuardEntity, BinarySensorEntity):
    """On while the guard holds the thermostat (TRVs parked, no boiler vote)."""

    def __init__(self, hass: HomeAssistant, guard) -> None:
        super().__init__(hass, guard, "holding")

    @property
    def is_on(self) -> bool:
        return self._guard.holding

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {
            "reason": str(self._guard.decision.reason),
            "room_temperature": self._guard.room,
            "target_temperature": self._guard.target,
            "hold_from": self._guard.hold_from,
            "release_below": self._guard.release_below,
            "level": self._guard.level.value,
            "trv_entities": self._guard.trv_entity_ids,
        }
