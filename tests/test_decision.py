"""Unit tests of the pure hold/release decision (no Home Assistant needed).

Run from the repository root:  python3 -m unittest discover -s tests
"""

import importlib.util
import pathlib
import sys
import unittest

_PATH = pathlib.Path(__file__).parents[1] / "custom_components" / "vtherm_trv" / "decision.py"
_spec = importlib.util.spec_from_file_location("trv_decision", _PATH)
decision = importlib.util.module_from_spec(_spec)
sys.modules["trv_decision"] = decision
_spec.loader.exec_module(decision)

GuardInputs = decision.GuardInputs
HoldDetector = decision.HoldDetector
Level = decision.Level
Reason = decision.Reason

MIN = 60.0  # seconds


def inputs(**kw):
    base = dict(
        enabled=True,
        requested_mode="heat",
        vtherm_mode="heat",
        holding=False,
        room=19.0,
        target=19.5,
        stop_margin=0.0,
        restart_gap=0.3,
        slope_per_hour=0.0,
    )
    base.update(kw)
    if base["holding"]:
        base.setdefault("vtherm_mode", "off")
    return GuardInputs(**base)


class Run:
    """Drives a detector like the guard does: holding follows the decisions."""

    def __init__(self, level):
        self.det = HoldDetector(level)
        self.holding = False
        self.t = 0.0

    def step(self, minutes=1.0, **kw):
        self.t += minutes * MIN
        kw.setdefault("vtherm_mode", "off" if self.holding else "heat")
        d = self.det.update(inputs(holding=self.holding, **kw), self.t)
        self.holding = d.hold
        return d


class InstantTest(unittest.TestCase):
    """The instant level keeps the original threshold behaviour."""

    def test_below_target_not_held(self):
        d = Run(Level.INSTANT).step(room=19.4)
        self.assertFalse(d.hold)
        self.assertEqual(d.reason, Reason.BELOW_TARGET)

    def test_at_target_held_immediately(self):
        self.assertTrue(Run(Level.INSTANT).step(room=19.5).hold)

    def test_float_noise_at_target_held(self):
        self.assertTrue(Run(Level.INSTANT).step(room=19.499999).hold)

    def test_stop_margin(self):
        self.assertFalse(Run(Level.INSTANT).step(room=19.5, stop_margin=0.2).hold)
        self.assertTrue(Run(Level.INSTANT).step(room=19.7, stop_margin=0.2).hold)

    def test_hysteresis(self):
        r = Run(Level.INSTANT)
        self.assertTrue(r.step(room=19.6).hold)
        self.assertTrue(r.step(room=19.3).hold)
        d = r.step(room=19.2)
        self.assertFalse(d.hold)
        self.assertEqual(d.reason, Reason.BELOW_TARGET)

    def test_night_preset_keeps_hold_morning_releases(self):
        r = Run(Level.INSTANT)
        r.step(room=19.6)
        self.assertTrue(r.step(room=19.0, target=16).hold)
        self.assertFalse(r.step(room=17.0, target=19.5).hold)


class GatesTest(unittest.TestCase):
    def test_disabled_releases(self):
        r = Run(Level.INSTANT)
        r.step(room=21)
        d = r.step(room=21, enabled=False)
        self.assertFalse(d.hold)
        self.assertEqual(d.reason, Reason.DISABLED)

    def test_user_off_releases(self):
        r = Run(Level.INSTANT)
        r.step(room=21)
        d = r.step(room=21, requested_mode="off")
        self.assertEqual((d.hold, d.reason), (False, Reason.NOT_HEATING))

    def test_vtherm_off_for_other_reason_not_held(self):
        d = Run(Level.INSTANT).step(room=21, vtherm_mode="off")
        self.assertEqual((d.hold, d.reason), (False, Reason.VTHERM_NOT_HEATING))

    def test_missing_temperature_releases(self):
        for kw in ({"room": None}, {"target": None}):
            r = Run(Level.INSTANT)
            r.step(room=21)
            d = r.step(**kw) if "room" not in kw else r.step(room=None)
            self.assertEqual((d.hold, d.reason), (False, Reason.NO_TEMPERATURE))


class LevelTest(unittest.TestCase):
    def test_fast_confirms_before_holding(self):
        r = Run(Level.FAST)  # threshold 1 °C·min
        r.step(room=19.0)
        d = r.step(room=19.7)  # +0.2 for 1 min -> score 0.2
        self.assertEqual((d.hold, d.reason), (False, Reason.CONFIRMING))
        for _ in range(3):
            d = r.step(room=19.7)
        self.assertEqual(d.reason, Reason.CONFIRMING)  # score 0.8
        d = r.step(room=19.7)  # score 1.0
        self.assertTrue(d.hold)

    def test_slow_needs_more_than_medium(self):
        def minutes_to_hold(level):
            r = Run(level)
            r.step(room=19.0)
            for m in range(1, 200):
                if r.step(room=20.0).hold:
                    return m
            return None

        fast, medium, slow = (minutes_to_hold(l) for l in (Level.FAST, Level.MEDIUM, Level.SLOW))
        self.assertLess(fast, medium)
        self.assertLess(medium, slow)

    def test_short_spike_does_not_hold(self):
        r = Run(Level.MEDIUM)  # threshold 3
        r.step(room=19.0)
        r.step(room=20.0)  # +0.5 for 1 min -> 0.5
        r.step(room=19.4)  # sign flip: halved, then -0.1
        d = r.step(room=19.4)
        self.assertFalse(d.hold)
        self.assertEqual(d.reason, Reason.BELOW_TARGET)

    def test_cooling_trend_does_not_hold(self):
        r = Run(Level.MEDIUM)
        r.step(room=19.0)
        for _ in range(12):
            d = r.step(room=19.8, slope_per_hour=-3.0)  # projected 19.3 in 10 min
        self.assertFalse(d.hold)

    def test_release_waits_for_min_duration(self):
        r = Run(Level.MEDIUM)  # 10 min
        r.step(room=19.0)
        while not r.step(room=20.0).hold:
            pass
        d = r.step(room=19.1)  # below release line right after the switch
        self.assertEqual((d.hold, d.reason), (True, Reason.RELEASE_PENDING))
        for _ in range(8):
            d = r.step(room=19.1)
        self.assertTrue(d.hold)
        d = r.step(room=19.1)  # 10 min since the switch
        self.assertFalse(d.hold)

    def test_cold_room_released_at_once(self):
        r = Run(Level.SLOW)
        r.step(room=19.0)
        while not r.step(room=20.0).hold:
            pass
        d = r.step(room=18.1)  # release line 19.2 - 1.0
        self.assertFalse(d.hold)

    def test_user_change_skips_delay(self):
        r = Run(Level.MEDIUM)
        r.step(room=19.0)
        while not r.step(room=20.0).hold:
            pass
        r.det.reset_switch_delay()
        self.assertFalse(r.step(room=19.6, target=21).hold)

    def test_falling_trend_releases_early(self):
        r = Run(Level.MEDIUM)
        r.step(room=19.0)
        while not r.step(room=20.0).hold:
            pass
        for _ in range(10):
            r.step(room=19.6)
        # 19.4 now, falling 1.2 °C/h -> 19.2 in 10 min: release before it gets there
        self.assertFalse(r.step(room=19.4, slope_per_hour=-1.2).hold)

    def test_burst_of_updates_counted_once(self):
        det = HoldDetector(Level.FAST)
        det.update(inputs(room=19.0), 0)
        det.update(inputs(room=20.5), 60)
        score = det.score
        det.update(inputs(room=20.5), 61)
        det.update(inputs(room=20.5), 62)
        self.assertEqual(det.score, score)

    def test_level_change_keeps_score(self):
        det = HoldDetector(Level.SLOW)
        det.update(inputs(room=19.0), 0)
        det.update(inputs(room=20.5), 120)
        before = det.score
        det.set_level(Level.MEDIUM)
        self.assertEqual(det.score, before)


if __name__ == "__main__":
    unittest.main()
