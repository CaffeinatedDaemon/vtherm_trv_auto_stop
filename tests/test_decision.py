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
Reason = decision.Reason
decide = decision.decide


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
    )
    base.update(kw)
    return GuardInputs(**base)


class DecideTest(unittest.TestCase):
    def test_below_target_not_held(self):
        d = decide(inputs(room=19.4))
        self.assertFalse(d.hold)
        self.assertEqual(d.reason, Reason.BELOW_TARGET)

    def test_at_target_held(self):
        self.assertTrue(decide(inputs(room=19.5)).hold)

    def test_float_noise_at_target_held(self):
        self.assertTrue(decide(inputs(room=19.499999, target=19.5)).hold)

    def test_above_target_held(self):
        self.assertTrue(decide(inputs(room=20.1)).hold)

    def test_stop_margin_delays_hold(self):
        self.assertFalse(decide(inputs(room=19.5, stop_margin=0.2)).hold)
        self.assertTrue(decide(inputs(room=19.7, stop_margin=0.2)).hold)

    def test_holding_kept_inside_gap(self):
        self.assertTrue(decide(inputs(holding=True, vtherm_mode="off", room=19.3)).hold)

    def test_holding_released_at_gap(self):
        d = decide(inputs(holding=True, vtherm_mode="off", room=19.2))
        self.assertFalse(d.hold)
        self.assertEqual(d.reason, Reason.BELOW_TARGET)

    def test_holding_kept_when_target_lowered(self):
        # Night preset: target drops from 19.5 to 16 while held, room still warm.
        self.assertTrue(decide(inputs(holding=True, vtherm_mode="off", room=19.0, target=16)).hold)

    def test_holding_released_when_target_raised(self):
        # Morning preset: target 19.5, room cooled to 17 overnight.
        self.assertFalse(decide(inputs(holding=True, vtherm_mode="off", room=17.0)).hold)

    def test_disabled_never_holds(self):
        d = decide(inputs(enabled=False, room=21, holding=True))
        self.assertFalse(d.hold)
        self.assertEqual(d.reason, Reason.DISABLED)

    def test_user_off_never_holds(self):
        d = decide(inputs(requested_mode="off", room=21, holding=True))
        self.assertFalse(d.hold)
        self.assertEqual(d.reason, Reason.NOT_HEATING)

    def test_vtherm_off_for_other_reason_not_held(self):
        # Window open, central mode or safety: VTherm is already off.
        d = decide(inputs(vtherm_mode="off", room=21))
        self.assertFalse(d.hold)
        self.assertEqual(d.reason, Reason.VTHERM_NOT_HEATING)

    def test_missing_temperature_releases(self):
        for kw in ({"room": None}, {"target": None}):
            d = decide(inputs(holding=True, vtherm_mode="off", **kw))
            self.assertFalse(d.hold)
            self.assertEqual(d.reason, Reason.NO_TEMPERATURE)


if __name__ == "__main__":
    unittest.main()
