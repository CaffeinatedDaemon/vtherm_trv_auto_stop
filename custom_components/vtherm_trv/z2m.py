"""Zigbee2MQTT vote filter.

VTherm counts a TRV as active for the central boiler from the TRV entity's own
``hvac_action``. Zigbee2MQTT builds that from the valve's ``running_state``, and
some valves keep reporting ``heat`` for a while after being parked at their
minimum setpoint. The guard cannot change the count, but Zigbee2MQTT can change
what it reports: a per-device ``homeassistant.climate.action_template`` override.

When the option is on, this module gives each guarded TRV that comes from
Zigbee2MQTT an override that reports ``heating`` only while the valve heats
*and* its setpoint is above the park setpoint. It uses the Zigbee2MQTT runtime
API (``bridge/request/device/options``): Zigbee2MQTT deep-merges the option
into the device's settings, saves its configuration and republishes the
discovery, without a restart. Other options of the device are left untouched.

Every override applied is recorded, so it is removed again (``action_template:
null`` restores Zigbee2MQTT's default) when the option is turned off, a room is
no longer guarded or the integration is removed. ``homeassistant: null`` is
never sent: it would disable the device's discovery.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Callable
from typing import Any

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr, entity_registry as er
from vtherm_api.log_collector import get_vtherm_logger

_LOGGER = get_vtherm_logger(__name__)

_Z2M_IDENTIFIER_PREFIX = "zigbee2mqtt_"
_MQTT_DOMAIN = "mqtt"

STATUS_APPLIED = "applied"
STATUS_PENDING = "pending"
STATUS_NOT_Z2M = "not a Zigbee2MQTT device"


def action_template(threshold: float) -> str:
    """The override: Zigbee2MQTT's default mapping, except a parked valve is idle.

    ``threshold`` sits just above the park setpoint. A payload without
    ``occupied_heating_setpoint`` behaves like the default template.
    """
    return (
        '{% if "running_state" in value_json %}'
        "{% set rs = value_json.running_state %}"
        "{% set sp = value_json.occupied_heating_setpoint | float(999) %}"
        f"{{% if rs == 'heat' and sp > {threshold:g} %}}heating"
        "{% elif rs == 'heat' or rs == 'idle' %}idle"
        "{% elif rs == 'cool' %}cooling"
        "{% elif rs == 'fan_only' %}fan"
        "{% endif %}"
        "{% endif %}"
    )


def z2m_ieee(hass: HomeAssistant, trv_entity_id: str) -> str | None:
    """IEEE address of a TRV that comes from Zigbee2MQTT, else None."""
    entry = er.async_get(hass).async_get(trv_entity_id)
    if entry is None or entry.device_id is None:
        return None
    device = dr.async_get(hass).async_get(entry.device_id)
    if device is None:
        return None
    for domain, value in device.identifiers:
        if domain == _MQTT_DOMAIN and value.startswith(_Z2M_IDENTIFIER_PREFIX):
            ieee = value[len(_Z2M_IDENTIFIER_PREFIX):]
            if ieee.startswith("0x"):
                return ieee
    return None


class Z2mVoteFilter:
    """Applies and removes the Zigbee2MQTT override on the guarded TRVs."""

    def __init__(
        self,
        hass: HomeAssistant,
        base_topic: str,
        applied: dict[str, dict[str, Any]],
        save: Callable[[], None],
        on_change: Callable[[], None],
    ) -> None:
        self._hass = hass
        self._base = base_topic.strip().strip("/") or "zigbee2mqtt"
        # ieee -> {"trv": entity_id, "template": str}; persisted with the holds.
        self._applied = applied
        self._save = save
        self._on_change = on_change
        # transaction -> (ieee, trv entity id, template or None for a removal)
        self._pending: dict[str, tuple[str, str, str | None]] = {}
        # trv entity id -> human readable status
        self.status: dict[str, str] = {}
        self._unsub: Callable[[], None] | None = None

    async def async_start(self) -> bool:
        """Wait for MQTT and listen to Zigbee2MQTT's answers. False if MQTT is missing."""
        if _MQTT_DOMAIN not in self._hass.config.components:
            _LOGGER.warning("Zigbee2MQTT vote filter: the MQTT integration is not set up")
            return False
        from homeassistant.components import mqtt  # noqa: PLC0415

        if not await mqtt.async_wait_for_mqtt_client(self._hass):
            _LOGGER.warning("Zigbee2MQTT vote filter: MQTT is not available")
            return False
        self._unsub = await mqtt.async_subscribe(
            self._hass, f"{self._base}/bridge/response/device/options", self._on_response
        )
        return True

    @callback
    def stop(self) -> None:
        if self._unsub is not None:
            self._unsub()
            self._unsub = None

    async def async_sync(self, wanted: dict[str, tuple[str, float]]) -> None:
        """Make the applied overrides match ``wanted`` (ieee -> (trv, threshold))."""
        for ieee, record in list(self._applied.items()):
            if ieee not in wanted:
                await self._send(ieee, record.get("trv", ieee), None)
        for ieee, (trv, threshold) in wanted.items():
            template = action_template(threshold)
            if self._applied.get(ieee, {}).get("template") == template:
                self.status[trv] = STATUS_APPLIED
                continue
            await self._send(ieee, trv, template)
        self._on_change()

    async def async_remove_all(self) -> None:
        """Remove every override this integration applied."""
        await self.async_sync({})

    def mark_not_z2m(self, trv: str) -> None:
        self.status[trv] = STATUS_NOT_Z2M

    async def _send(self, ieee: str, trv: str, template: str | None) -> None:
        from homeassistant.components import mqtt  # noqa: PLC0415

        transaction = uuid.uuid4().hex
        self._pending[transaction] = (ieee, trv, template)
        self.status[trv] = STATUS_PENDING
        payload = {
            "id": ieee,
            # Deep-merged by Zigbee2MQTT: only this key of the device changes.
            "options": {"homeassistant": {"climate": {"action_template": template}}},
            "transaction": transaction,
        }
        _LOGGER.info(
            "Zigbee2MQTT vote filter: %s override on %s (%s)",
            "applying" if template else "removing",
            trv,
            ieee,
        )
        await mqtt.async_publish(
            self._hass, f"{self._base}/bridge/request/device/options", json.dumps(payload)
        )

    @callback
    def _on_response(self, msg) -> None:
        try:
            response = json.loads(msg.payload)
        except (TypeError, ValueError):
            return
        transaction = response.get("transaction")
        if transaction not in self._pending:
            return  # another client's request
        ieee, trv, template = self._pending.pop(transaction)
        if response.get("status") != "ok":
            error = response.get("error") or "unknown error"
            self.status[trv] = f"error: {error}"
            _LOGGER.warning("Zigbee2MQTT vote filter: %s refused: %s", trv, error)
        elif template is None:
            self._applied.pop(ieee, None)
            self.status.pop(trv, None)
            self._save()
        else:
            self._applied[ieee] = {"trv": trv, "template": template}
            self.status[trv] = STATUS_APPLIED
            self._save()
        self._on_change()
