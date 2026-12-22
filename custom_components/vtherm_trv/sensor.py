"""Per-thermostat status sensor of the TRV guard."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import TrvGuardConfigEntry
from .decision import Reason
from .entity import TrvGuardEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: TrvGuardConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities(
        TrvGuardStatusSensor(hass, guard) for guard in entry.runtime_data.guards.values()
    )


class TrvGuardStatusSensor(TrvGuardEntity, SensorEntity):
    """What the guard is doing, as text: "Temperature reached", "Heating", ..."""

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = [reason.value for reason in Reason]

    def __init__(self, hass: HomeAssistant, guard) -> None:
        super().__init__(hass, guard, "status")

    @property
    def native_value(self) -> str:
        return self._guard.decision.reason.value

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        det = self._guard.detector
        attrs = {
            "level": det.level.value,
            "score": det.score,
            "score_threshold": det.params.threshold,
            "min_minutes": det.params.min_minutes,
            "projected_temperature": det.projected,
        }
        z2m = self._guard.z2m
        if z2m is not None:
            attrs["z2m_vote_filter"] = {
                trv: z2m.status.get(trv, "pending") for trv in self._guard.trv_entity_ids
            }
        return attrs
