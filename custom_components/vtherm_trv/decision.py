"""Pure hold/release decision of the TRV guard.

Kept free of Home Assistant imports so it can be unit-tested on its own.

A thermostat is *held* when its room has reached the target: the guard then
withdraws VTherm's control of the TRVs and parks them at their minimum setpoint,
so they report ``idle`` and stop voting for the central boiler. The hold is
released when the room falls ``restart_gap`` below the target. The gap is the
hysteresis that stops the boiler cycling around the target.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

HVAC_HEAT = "heat"

# Temperatures are compared rounded to this many decimals so that float noise
# (19.499999 vs 19.5) never flips a decision.
_PRECISION = 2


class Reason(StrEnum):
    """Why the guard holds or does not hold a thermostat."""

    DISABLED = "disabled"
    NOT_HEATING = "not_heating"
    VTHERM_NOT_HEATING = "vtherm_not_heating"
    NO_TEMPERATURE = "no_temperature"
    BELOW_TARGET = "below_target"
    AT_TARGET = "at_target"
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


@dataclass(frozen=True, slots=True)
class GuardDecision:
    """The verdict: hold or not, and why."""

    hold: bool
    reason: Reason


def decide(inputs: GuardInputs) -> GuardDecision:
    """Return whether the thermostat must be held."""
    if not inputs.enabled:
        return GuardDecision(False, Reason.DISABLED)

    if inputs.requested_mode != HVAC_HEAT:
        return GuardDecision(False, Reason.NOT_HEATING)

    # Without a room temperature the guard cannot know the room is warm enough:
    # hand control back to VTherm, whose own safety mode handles a stale sensor.
    if inputs.room is None or inputs.target is None:
        return GuardDecision(False, Reason.NO_TEMPERATURE)

    room = round(inputs.room, _PRECISION)
    target = round(inputs.target, _PRECISION)

    if inputs.holding:
        if room <= round(target - inputs.restart_gap, _PRECISION):
            return GuardDecision(False, Reason.BELOW_TARGET)
        return GuardDecision(True, Reason.AT_TARGET)

    # Something else turned the VTherm off (window, central mode, safety):
    # it is not calling for heat, so there is nothing to guard.
    if inputs.vtherm_mode != HVAC_HEAT:
        return GuardDecision(False, Reason.VTHERM_NOT_HEATING)

    if room >= round(target + inputs.stop_margin, _PRECISION):
        return GuardDecision(True, Reason.AT_TARGET)
    return GuardDecision(False, Reason.BELOW_TARGET)
