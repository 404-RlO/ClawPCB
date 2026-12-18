import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from claw2.behavior_validation import CAPTURE_FILES, check_capture, verify_trace


BUTTON = [(0, "x"), (4, "1"), (300, "0"), (302, "1"), (304, "0"), (500, "1"),
          (750, "0"), (1550, "1"), (1800, "0"), (2000, "1")]
LED = [(0, "x"), (10, "0"), (340, "1"), (784, "0"), (1834, "1")]


def make_vcd(button=BUTTON, led=LED, *, timescale="1 ms", ticks_per_ms=1):
    header = (f"$timescale\n{timescale}\n$end\n"
              '$scope module logic $end\n$var wire 1 ! D0 $end\n$var wire 1 " D1 $end\n'
              "$upscope $end\n$enddefinitions $end\n")
    events = [(ms, value, symbol) for channel, symbol in ((button, "!"), (led, '"'))
              for ms, value in channel]
    return header + "".join(f"#{ms * ticks_per_ms}\n{value}{symbol}\n" for ms, value, symbol in sorted(events))


class BehaviorValidationTests(unittest.TestCase):
    def test_correct_trace_groups_button_bounce_and_accepts_last_release(self):
        for timescale, ticks in (("1 ms", 1), ("10ns", 100_000)):
            with self.subTest(timescale=timescale):
                result = verify_trace(make_vcd(timescale=timescale, ticks_per_ms=ticks))
                self.assertEqual(result["status"], "passed")
                self.assertEqual(result["presses"][0]["transitions"][0]["after_press_ms"], 36)

    def test_long_hold_repeats_even_if_final_state_is_correct(self):
        result = verify_trace(make_vcd(led=LED + [(1000, "1"), (1200, "0")]))
        self.assertEqual(result["status"], "failed")
        self.assertFalse(result["checks"]["press_2"])
        self.assertTrue(result["checks"]["press_3"])

    def test_boot_led_on_and_slow_response_fail_separately(self):
        result = verify_trace(make_vcd(led=[(10, "1"), (410, "0"), (450, "1"), *LED[3:]]))
        self.assertEqual(result["status"], "failed")
        self.assertFalse(result["checks"]["initial_off"])
        self.assertFalse(result["checks"]["press_1"])
        slow = verify_trace(make_vcd(led=[(410, "1") if t == 340 else (t, v) for t, v in LED]))
        self.assertEqual(slow["status"], "failed")
        self.assertFalse(slow["checks"]["press_1"])

    def test_release_edge_or_unprompted_toggle_fails(self):
        for time in (500, 600):
            with self.subTest(time=time):
                result = verify_trace(make_vcd(led=[(time, "1") if t == 340 else (t, v) for t, v in LED]))
                self.assertEqual(result["status"], "failed")
                self.assertFalse(result["checks"]["no_changes_outside_presses"])

    def test_no_output_toggle_is_failure_with_complete_stimulus(self):
        result = verify_trace(make_vcd(led=LED[:2]))
        self.assertEqual(result["status"], "failed")
        self.assertFalse(result["checks"]["press_1"])

    def test_missing_release_unknown_level_and_short_hold_are_inconclusive(self):
        early_release = [(1000, level) if time == 1550 else (time, level) for time, level in BUTTON]
        for trace in (make_vcd(button=BUTTON[:-1]), make_vcd(led=LED + [(1100, "z")]),
                      make_vcd(button=early_release), make_vcd(button=BUTTON + [(550, "x"), (551, "1")])):
            with self.subTest(trace=trace):
                self.assertEqual(verify_trace(trace)["status"], "inconclusive")

    def test_missing_channel_reversed_timestamps_and_suspended_capture_are_rejected(self):
        trace = make_vcd()
        for invalid in (trace.replace(" D1 ", " D2 "), trace + "#1\n0!\n", trace + "$dumpoff $end\n"):
            with self.subTest(trace=invalid):
                with self.assertRaises(ValueError):
                    verify_trace(invalid)

    def test_prepared_capture_checks_all_inputs_before_using_trace(self):
        with tempfile.TemporaryDirectory() as directory:
            capture = Path(directory)
            for name in CAPTURE_FILES:
                (capture / name).write_bytes(name.encode("ascii"))
            manifest = {"project": "button_led", "plan_sha256": "fixture-plan",
                        "capture_inputs": {name: hashlib.sha256(name.encode("ascii")).hexdigest()
                                           for name in CAPTURE_FILES}}
            (capture / "capture.json").write_text(json.dumps(manifest), "utf-8")
            (capture / "wokwi.vcd").write_text(make_vcd(), "ascii")
            result = check_capture(capture)
            self.assertEqual(result["status"], "passed")
            self.assertEqual(result["snapshot_plan_sha256"], "fixture-plan")
            (capture / "firmware.bin").write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "已变更"):
                check_capture(capture)


if __name__ == "__main__":
    unittest.main()
