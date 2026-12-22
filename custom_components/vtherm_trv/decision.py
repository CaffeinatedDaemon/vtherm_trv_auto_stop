"""Pure hold/release decision of the TRV guard.

Kept free of Home Assistant imports so it can be unit-tested on its own.

A thermostat is *held* when its room has reached the target: the guard then
withdraws VTherm's control of the TRVs and parks them at their minimum setpoint,
so they report ``idle`` and stop voting for the central boiler.

How quickly the guard holds and releases is set by a **level**, in the spirit of
the VTherm auto start/stop plugin:

* a **score** accumulates how far above (positive) or below (negative) the
  target the room has been, multiplied by the minutes it stayed there
  (°C·min). When the deviation changes sign the score is halved rather than
  reset, so a short wobble does not restart the detection;
* the room temperature is **projected** ahead with its trend (VTherm's
  temperature slope) over the level's minimum duration;
* a switch (hold or release) is only allowed once the level's **minimum
  duration** has passed since the previous switch, which protects the boiler
  from short cycles.

Hold when: score ≥ threshold, room ≥ target + stop margin, and the projection
is not below that line either (the room is not already cooling away).
Release when: the projection is ≤ target − restart gap. A room that is clearly
cold (``COLD_OVERRIDE`` below the release line) is released at once, whatever
the delay, so comfort never waits on the boiler protection.

The ``instant`` level has no threshold, no delay and no projection: it holds as
soon as the room reaches target + margin and releases at target − gap.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

HVAC_HEAT = "heat"

# Temperatures are compared rounded to this many decimals so that float noise
# (19.499999 vs 19.5) never flips a decision.
_PRECISION = 2

# Two measurements closer than this (minutes) are treated as one: a burst of
# state changes must not count the same deviation several times.
MIN_SAMPLE_MINUTES = 0.2

# A held room this far below the release line is released at once.
COLD_OVERRIDE = 1.0

# The projection uses the slope over at most this many minutes, so a noisy
# slope cannot project an absurd temperature.
MAX_PROJECTION_MINUTES = 30


class Level(StrEnum):
    """How cautiously the guard switches."""

    INSTANT = "instant"
    FAST = "fast"
    MEDIUM = "medium"
    SLOW = "slow"


@dataclass(frozen=True, slots=True)
class LevelParams:
    """Parameters of a level."""

    min_minutes: float
    """Minimum minutes between two switches, also the projection horizon."""

    threshold: float
    """Score (°C·min above target) needed before a hold."""


LEVEL_PARAMS: dict[Level, LevelParams] = {
    Level.INSTANT: LevelParams(0, 0),
    Level.FAST: LevelParams(5, 1),
    Level.MEDIUM: LevelParams(10, 3),
    Level.SLOW: LevelParams(20, 6),
}

DEFAULT_LEVEL = Level.INSTANT


class Reason(StrEnum):
    """What the guard is doing, and why. Also the states of the status sensor."""

    AT_TARGET = "at_target"
    """Held: room at target, TRVs parked."""
    RELEASE_PENDING = "release_pending"
    """Held, room below the release line, waiting for the minimum duration."""
    CONFIRMING = "confirming"
    """Room at target, score or minimum duration not reached yet."""
    BELOW_TARGET = "below_target"
    """Not held: TRVs heat normally."""
    DISABLED = "disabled"
    NOT_HEATING = "not_heating"
    VTHERM_NOT_HEATING = "vtherm_not_heating"
    NO_TEMPERATURE = "no_temperature"
    OTHER_INHIBITION = "other_inhibition"


@dataclass(frozen=True, slots=True)
class GuardInputs:
    """Everything the decision depends on, read from the VTherm state."""

    enabled: bool
    # Mode the user asked for (requested_state.hvac_mode). Stays "heat" while held.
    requested_mode: str | None
    # Effective VTherm mode. "off" while held, so only read when not holding.
    vtherm_mode: str | None
    # True when this guard currently holds the thermostat.
    holding: bool
    room: float | None
    target: float | None
    stop_margin: float
    restart_gap: float
    # Room temperature trend in °C per hour (VTherm temperature_slope).
    slope_per_hour: float | None = None


@dataclass(frozen=True, slots=True)
class GuardDecision:
    """The verdict: hold or not, and why."""

    hold: bool
    reason: Reason


def _r(value: float) -> float:
    return round(value, _PRECISION)


class HoldDetector:
    """Stateful hold/release detection for one thermostat.

    ``now`` is a monotonic time in seconds supplied by the caller, so the class
    stays deterministic and testable.
    """

    def __init__(self, level: Level = DEFAULT_LEVEL) -> None:
        self._level = level
        self._params = LEVEL_PARAMS[level]
        self.score = 0.0
        self.projected: float | None = None
        self._last_sample: float | None = None
        self._last_switch: float | None = None
        self._last_hold: bool | None = None

    # --- Configuration --------------------------------------------------------

    @property
    def level(self) -> Level:
        return self._level

    @property
    def params(self) -> LevelParams:
        return self._params

    def set_level(self, level: Level) -> None:
        """Change the level. The score is a measurement and is kept."""
        self._level = level
        self._params = LEVEL_PARAMS[level]

    def reset_switch_delay(self) -> None:
        """The user changed something (target, preset, mode, enable): decide at once."""
        self._last_switch = None

    # --- Detection ------------------------------------------------------------

    def update(self, inputs: GuardInputs, now: float) -> GuardDecision:
        """Accumulate the latest measurement and return the decision."""
        decision = self._decide(inputs, now)
        if self._last_hold is not None and decision.hold != self._last_hold:
            self._last_switch = now
        self._last_hold = decision.hold
        return decision

    def _decide(self, inputs: GuardInputs, now: float) -> GuardDecision:
        if not inputs.enabled:
            return GuardDecision(False, Reason.DISABLED)
        if inputs.requested_mode != HVAC_HEAT:
            return GuardDecision(False, Reason.NOT_HEATING)
        # Without a room temperature the guard cannot know the room is warm
        # enough: hand control back to VTherm, whose safety mode handles it.
        if inputs.room is None or inputs.target is None:
            self._last_sample = None
            return GuardDecision(False, Reason.NO_TEMPERATURE)
        # Something else turned the VTherm off (window, central mode, safety):
        # it is not calling for heat, so there is nothing to guard.
        if not inputs.holding and inputs.vtherm_mode != HVAC_HEAT:
            self._last_sample = None
            return GuardDecision(False, Reason.VTHERM_NOT_HEATING)

        room = _r(inputs.room)
        target = _r(inputs.target)
        self._accumulate(_r(room - target), now)

        horizon = min(self._params.min_minutes, MAX_PROJECTION_MINUTES)
        slope_min = (inputs.slope_per_hour or 0.0) / 60
        projected = _r(room + slope_min * horizon)
        self.projected = projected

        delay_over = self._delay_over(now)
        hold_line = _r(target + inputs.stop_margin)
        release_line = _r(target - inputs.restart_gap)

        if inputs.holding:
            if room <= _r(release_line - COLD_OVERRIDE):
                return GuardDecision(False, Reason.BELOW_TARGET)
            if projected <= release_line:
                if delay_over:
                    return GuardDecision(False, Reason.BELOW_TARGET)
                return GuardDecision(True, Reason.RELEASE_PENDING)
            return GuardDecision(True, Reason.AT_TARGET)

        if room >= hold_line and projected >= hold_line:
            if self.score >= self._params.threshold and delay_over:
                return GuardDecision(True, Reason.AT_TARGET)
            return GuardDecision(False, Reason.CONFIRMING)
        return GuardDecision(False, Reason.BELOW_TARGET)

    def _accumulate(self, error: float, now: float) -> None:
        threshold = self._params.threshold
        if self._last_sample is None:
            self._last_sample = now
            return
        minutes = (now - self._last_sample) / 60
        if minutes < MIN_SAMPLE_MINUTES:
            return
        self._last_sample = now
        delta = error * minutes
        if delta * self.score < 0:
            self.score /= 2
        # Rounded so that the score adds up as it would by hand (0.2 × 5 = 1.0).
        self.score = round(max(-threshold, min(threshold, self.score + delta)), 4)

    def _delay_over(self, now: float) -> bool:
        if self._last_switch is None:
            return True
        return (now - self._last_switch) / 60 >= self._params.min_minutes
