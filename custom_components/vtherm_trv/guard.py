"""Per-thermostat TRV guard.

One ``TrvGuard`` watches one Versatile Thermostat and its TRVs. It only uses
public interfaces: the VTherm climate state attributes, the ``vtherm_api``
inhibition facade and the ``climate.set_temperature`` service of the TRVs.

How a hold works
----------------
1. ``set_inhibition(stop_underlyings=False)``: VTherm keeps the user's mode,
   preset and target, shows OFF and drops every command it would send to the
   TRVs. Nothing is switched off, which matters because these TRVs only offer
   the ``heat`` mode.
2. The guard sets each TRV's setpoint to its minimum (the "park" setpoint). The
   TRV closes its valve and reports ``idle``, so VTherm no longer counts it as
   active for the central boiler.
3. Releasing calls ``unset_inhibition``. VTherm resynchronizes with the real TRV
   setpoint (the park value), sees it differs from the target and sends the
   target again.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable
from datetime import timedelta
from typing import Any

from homeassistant.components.climate import (
    ATTR_CURRENT_TEMPERATURE,
    ATTR_MIN_TEMP,
    DOMAIN as CLIMATE_DOMAIN,
    SERVICE_SET_TEMPERATURE,
)
from homeassistant.const import (
    ATTR_ENTITY_ID,
    ATTR_TEMPERATURE,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
)
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import (
    async_call_later,
    async_track_state_change_event,
    async_track_time_interval,
)
from vtherm_api import InhibitionNotStartedError, VThermAPI
from vtherm_api.log_collector import get_vtherm_logger

from .const import (
    ATTR_INHIBITION,
    ATTR_OVER_CLIMATE,
    ATTR_REQUESTED_STATE,
    ATTR_SPECIFIC_STATES,
    ATTR_UNDERLYING_ENTITIES,
    FALLBACK_PARK_TEMPERATURE,
    PARK_RESEND_MIN_SEC,
    REEVALUATE_INTERVAL_SEC,
    RETRY_DELAY_SEC,
    SIGNAL_GUARD_UPDATED,
)
from .decision import GuardDecision, GuardInputs, HoldDetector, Level, Reason

_LOGGER = get_vtherm_logger(__name__)


def _as_float(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


class TrvGuard:
    """Holds one VTherm while its room is at target."""

    def __init__(
        self,
        hass: HomeAssistant,
        vtherm_entity_id: str,
        stop_margin: float,
        restart_gap: float,
        park_temperature: float | None,
        owned: set[str],
        save_owned: Callable[[], None],
    ) -> None:
        self._hass = hass
        self.vtherm_entity_id = vtherm_entity_id
        # Per-room values. The entry options only seed them: the number entities
        # restore the room's own value at startup.
        self.stop_margin = stop_margin
        self.restart_gap = restart_gap
        self._park_temperature = park_temperature
        # Shared set of the VTherms this integration holds, persisted so that a
        # hold restored by VTherm after a restart is still recognized as ours.
        self._owned = owned
        self._save_owned = save_owned

        self.enabled = True
        self.detector = HoldDetector()
        # Zigbee2MQTT vote filter, when enabled; read by the status sensor.
        self.z2m = None
        self.decision = GuardDecision(False, Reason.BELOW_TARGET)
        self.trv_entity_ids: list[str] = []
        self.room: float | None = None
        self.target: float | None = None

        self._lock = asyncio.Lock()
        self._unsubs: list[Callable[[], None]] = []
        self._trv_unsub: Callable[[], None] | None = None
        self._retry_unsub: Callable[[], None] | None = None
        self._last_park_sent: dict[str, float] = {}
        # Last user-facing request seen, to spot a deliberate change
        # (target, preset or mode) that must not wait for the switch delay.
        self._last_request: tuple | None = None

    # --- Public state -------------------------------------------------------

    @property
    def holding(self) -> bool:
        """True when this guard holds the thermostat."""
        return self.vtherm_entity_id in self._owned

    @property
    def level(self) -> Level:
        return self.detector.level

    @property
    def hold_from(self) -> float | None:
        """Room temperature from which the thermostat is held."""
        return None if self.target is None else round(self.target + self.stop_margin, 2)

    @property
    def release_below(self) -> float | None:
        """Room temperature at or under which a hold is released."""
        return None if self.target is None else round(self.target - self.restart_gap, 2)

    # --- Lifecycle ------------------------------------------------------------

    @callback
    def start(self) -> None:
        """Start watching the thermostat."""
        self._unsubs.append(
            async_track_state_change_event(
                self._hass, [self.vtherm_entity_id], self._on_state_change
            )
        )
        self._unsubs.append(
            async_track_time_interval(
                self._hass,
                self._on_timer,
                timedelta(seconds=REEVALUATE_INTERVAL_SEC),
            )
        )
        self._schedule_evaluate()

    @callback
    def stop(self) -> None:
        """Stop watching. Does not release a hold: VTherm keeps it across restarts."""
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()
        if self._trv_unsub:
            self._trv_unsub()
            self._trv_unsub = None
        self._cancel_retry()

    async def async_release(self) -> None:
        """Release the hold, if this guard owns one (entry removed or thermostat dropped)."""
        async with self._lock:
            if self.holding:
                await self._release()

    async def async_set_enabled(self, enabled: bool) -> None:
        """Enable or disable the guard for this thermostat."""
        self.enabled = enabled
        self.detector.reset_switch_delay()
        await self.async_evaluate()

    async def async_set_thresholds(
        self, stop_margin: float | None = None, restart_gap: float | None = None
    ) -> None:
        """Change this room's stop margin or restart gap."""
        if stop_margin is not None:
            self.stop_margin = stop_margin
        if restart_gap is not None:
            self.restart_gap = restart_gap
        self.detector.reset_switch_delay()
        await self.async_evaluate()

    async def async_set_level(self, level: Level) -> None:
        """Change how cautiously the guard switches."""
        self.detector.set_level(level)
        self.detector.reset_switch_delay()
        await self.async_evaluate()

    # --- Evaluation -----------------------------------------------------------

    @callback
    def _on_state_change(self, _event: Event) -> None:
        self._schedule_evaluate()

    @callback
    def _on_timer(self, _now) -> None:
        self._schedule_evaluate()

    @callback
    def _schedule_evaluate(self) -> None:
        self._hass.async_create_task(
            self.async_evaluate(), f"vtherm_trv evaluate {self.vtherm_entity_id}"
        )

    async def async_evaluate(self) -> None:
        """Read the VTherm state, decide, and apply the decision."""
        async with self._lock:
            await self._evaluate()
        async_dispatcher_send(
            self._hass, SIGNAL_GUARD_UPDATED.format(self.vtherm_entity_id)
        )

    async def _evaluate(self) -> None:
        state = self._hass.states.get(self.vtherm_entity_id)
        if state is None or state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
            return

        attrs = state.attributes
        self._update_trvs(attrs)
        self.room = _as_float(attrs.get(ATTR_CURRENT_TEMPERATURE))
        self.target = _as_float(attrs.get(ATTR_TEMPERATURE))

        snapshot = (attrs.get(ATTR_SPECIFIC_STATES) or {}).get(ATTR_INHIBITION) or {}
        inhibited = bool(snapshot.get("inhibited", False))

        if self.holding and not inhibited and self._vtherm_started():
            # The hold was lifted by someone else: forget it rather than fight.
            # Not before VTherm has restored its state, whose first publication
            # may not carry the hold yet.
            _LOGGER.info("%s - hold no longer active in VTherm, forgetting it", self)
            self._owned.discard(self.vtherm_entity_id)
            self._save_owned()

        if inhibited and not self.holding:
            if self._is_our_hold(snapshot):
                _LOGGER.warning(
                    "%s - adopting a hold with this guard's signature "
                    "(no entry stop, TRVs parked): its record was lost", self
                )
                self._owned.add(self.vtherm_entity_id)
                self._save_owned()
            else:
                # Another plugin inhibits this thermostat: never touch its hold.
                self.decision = GuardDecision(False, Reason.OTHER_INHIBITION)
                return

        requested_state = attrs.get(ATTR_REQUESTED_STATE) or {}
        requested = requested_state.get("hvac_mode")
        request = (requested, requested_state.get("preset"), self.target)
        if self._last_request is not None and request != self._last_request:
            self.detector.reset_switch_delay()
        self._last_request = request

        slope = _as_float((attrs.get(ATTR_SPECIFIC_STATES) or {}).get("temperature_slope"))
        self.decision = self.detector.update(
            GuardInputs(
                enabled=self.enabled,
                requested_mode=requested,
                vtherm_mode=state.state,
                holding=self.holding,
                room=self.room,
                target=self.target,
                stop_margin=self.stop_margin,
                restart_gap=self.restart_gap,
                slope_per_hour=slope,
            ),
            time.monotonic(),
        )

        if self.decision.hold and not self.holding:
            await self._hold()
        elif not self.decision.hold and self.holding:
            await self._release()
        elif self.holding:
            await self._park_trvs()

    # --- Actions --------------------------------------------------------------

    def _api(self) -> VThermAPI:
        api = VThermAPI.get_vtherm_api(self._hass)
        if api is None:
            raise HomeAssistantError("Versatile Thermostat API is not available")
        return api

    def _vtherm_started(self) -> bool:
        """True once VTherm has restored its hold state and accepts hold commands."""
        try:
            return self._api().is_inhibition_started(self.vtherm_entity_id)
        except (LookupError, TypeError, ValueError, HomeAssistantError):
            return False

    def _park_value(self, trv_attrs: dict[str, Any]) -> float:
        if self._park_temperature is not None:
            return self._park_temperature
        return _as_float(trv_attrs.get(ATTR_MIN_TEMP)) or FALLBACK_PARK_TEMPERATURE

    def _is_our_hold(self, snapshot: dict[str, Any]) -> bool:
        """A hold this guard placed: no entry stop requested, every TRV parked.

        The guard never asks VTherm to stop the TRVs (heat-only TRVs) and parks
        them at their minimum setpoint, so this pair identifies its own holds
        even if the record of them was lost.
        """
        if snapshot.get("entry_stop_requested") is not False:
            return False
        parked = 0
        for trv in self.trv_entity_ids:
            trv_state = self._hass.states.get(trv)
            if trv_state is None or trv_state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
                continue
            current = _as_float(trv_state.attributes.get(ATTR_TEMPERATURE))
            if current is None or abs(current - self._park_value(trv_state.attributes)) >= 0.05:
                return False
            parked += 1
        return parked > 0

    async def async_force_release(self) -> None:
        """Release the hold on this thermostat whoever placed it (manual recovery)."""
        async with self._lock:
            _LOGGER.warning("%s - releasing the hold on request", self)
            try:
                await self._api().unset_inhibition(self.vtherm_entity_id)
            except (InhibitionNotStartedError, LookupError, TypeError, HomeAssistantError) as err:
                raise HomeAssistantError(f"Could not release {self.vtherm_entity_id}: {err}") from err
            self._owned.discard(self.vtherm_entity_id)
            self._save_owned()
            self._last_park_sent.clear()
            self.detector.reset_switch_delay()
        await self.async_evaluate()

    async def _hold(self) -> None:
        try:
            api = self._api()
            if not api.is_inhibition_started(self.vtherm_entity_id):
                _LOGGER.debug("%s - VTherm not started yet, hold postponed", self)
                self._schedule_retry()
                return
            _LOGGER.info(
                "%s - room %.2f at target %.2f: holding, parking TRVs %s",
                self,
                self.room,
                self.target,
                self.trv_entity_ids,
            )
            # Mark ownership before the call: the VTherm state change it fires
            # re-enters the evaluation, which must see the hold as ours.
            self._owned.add(self.vtherm_entity_id)
            self._save_owned()
            await api.set_inhibition(self.vtherm_entity_id, False)
        except (InhibitionNotStartedError, LookupError, TypeError, HomeAssistantError) as err:
            _LOGGER.warning("%s - could not hold: %s", self, err)
            state = self._hass.states.get(self.vtherm_entity_id)
            snapshot = (
                ((state.attributes.get(ATTR_SPECIFIC_STATES) or {}).get(ATTR_INHIBITION) or {})
                if state is not None
                else {}
            )
            # Keep the record if VTherm applied the hold anyway: dropping it
            # would leave a hold nobody releases.
            if not snapshot.get("inhibited"):
                self._owned.discard(self.vtherm_entity_id)
                self._save_owned()
            self._schedule_retry()
            return
        self._last_park_sent.clear()
        await self._park_trvs()

    async def _release(self) -> None:
        _LOGGER.info(
            "%s - releasing (%s, room=%s, target=%s)",
            self,
            self.decision.reason,
            self.room,
            self.target,
        )
        try:
            await self._api().unset_inhibition(self.vtherm_entity_id)
        except (InhibitionNotStartedError, LookupError, TypeError, HomeAssistantError) as err:
            # Keep ownership so the next evaluation retries the release.
            _LOGGER.warning("%s - could not release: %s", self, err)
            self._schedule_retry()
            return
        self._owned.discard(self.vtherm_entity_id)
        self._save_owned()
        self._last_park_sent.clear()

    async def _park_trvs(self) -> None:
        """Put every TRV at its park setpoint, unless it already is there."""
        now = time.monotonic()
        for trv in self.trv_entity_ids:
            trv_state = self._hass.states.get(trv)
            if trv_state is None or trv_state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
                continue
            park = self._park_value(trv_state.attributes)
            current = _as_float(trv_state.attributes.get(ATTR_TEMPERATURE))
            if current is not None and abs(current - park) < 0.05:
                continue
            last = self._last_park_sent.get(trv)
            if last is not None and now - last < PARK_RESEND_MIN_SEC:
                continue
            self._last_park_sent[trv] = now
            _LOGGER.debug("%s - parking %s at %.1f (was %s)", self, trv, park, current)
            try:
                await self._hass.services.async_call(
                    CLIMATE_DOMAIN,
                    SERVICE_SET_TEMPERATURE,
                    {ATTR_ENTITY_ID: trv, ATTR_TEMPERATURE: park},
                    blocking=True,
                )
            except HomeAssistantError as err:
                _LOGGER.warning("%s - could not park %s: %s", self, trv, err)

    # --- Helpers --------------------------------------------------------------

    def _update_trvs(self, attrs: dict[str, Any]) -> None:
        """Track the TRVs of the thermostat, so a TRV change re-evaluates the hold."""
        trvs = list((attrs.get(ATTR_OVER_CLIMATE) or {}).get(ATTR_UNDERLYING_ENTITIES) or [])
        if trvs == self.trv_entity_ids:
            return
        self.trv_entity_ids = trvs
        if self._trv_unsub:
            self._trv_unsub()
            self._trv_unsub = None
        if trvs:
            self._trv_unsub = async_track_state_change_event(
                self._hass, trvs, self._on_state_change
            )

    @callback
    def _schedule_retry(self) -> None:
        if self._retry_unsub is not None:
            return

        @callback
        def _retry(_now) -> None:
            self._retry_unsub = None
            self._schedule_evaluate()

        self._retry_unsub = async_call_later(self._hass, RETRY_DELAY_SEC, _retry)

    @callback
    def _cancel_retry(self) -> None:
        if self._retry_unsub is not None:
            self._retry_unsub()
            self._retry_unsub = None

    def __str__(self) -> str:
        return f"TrvGuard({self.vtherm_entity_id})"
