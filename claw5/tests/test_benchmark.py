"""Offline regression coverage for the benchmark. No third-party boards required."""

from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

TOOLS = Path(__file__).resolve().parents[1] / "benchmark" / "evaluator"
sys.path.insert(0, str(TOOLS))
import bench
import modules
import score
import trial

sys.path.pop(0)


class BenchmarkTests(unittest.TestCase):
    def test_fixed_baseline_does_not_mask_new_errors(self):
        def report(*rows):
            return dict(violations=list(rows), unconnected_items=[], schematic_parity=[])

        def finding(code="annular_width", uid="pad1", severity="error"):
            return dict(type=code, description="0.1 mm", severity=severity,
                        items=[dict(uuid=uid, pos=dict(x=1, y=2))])

        original = report(finding(), finding("clearance", "route"))
        frozen = report(finding())
        baseline = {s: bench.route_baseline(original, frozen)
                    for s in ("refill", "reopen")}

        def compare(first, second=None, air=0):
            with patch.object(bench, "read", side_effect=[first, second or first]):
                return bench.compare_routes(Path("."), baseline, air)["status"]

        self.assertEqual(compare(frozen), "BASELINE_ONLY")
        self.assertEqual(compare(report()), "NO_REGRESSION")
        self.assertEqual(compare(frozen, air=1), "BLOCK")
        for bad in (
            report(finding(uid="pad2")), report(finding(), finding()),
            report(dict(finding(), description="0.09 mm")), original,
            report(finding("via_dangling", severity="warning")),
            dict(frozen, unconnected_items=[{}]),
            dict(frozen, ignored_checks=[dict(key="shorting_items")]),
        ):
            self.assertEqual(compare(frozen, bad), "BLOCK")
            self.assertEqual(compare(bad, frozen), "BLOCK")
        short = report(finding("shorting_items"))
        self.assertFalse(bench.route_baseline(short, short)["fixed"])
        self.assertEqual(compare(short), "BLOCK")

    def test_expansion_opt_in_and_lock(self):
        with tempfile.TemporaryDirectory() as root, patch.object(bench, "BASE", Path(root)):
            folder = bench.expansion_root()
            data = folder / "cases" / "P001"
            data.mkdir(parents=True)
            (data / "board.kicad_pcb").write_bytes(b"unrouted")
            (data / "board.kicad_pro").write_bytes(b"{}")
            spec = dict(mode="A", tier="strict", split="heldout", inputs=bench.hashes(data),
                        reference=bench.hashes(data))
            bench.write(folder / "X.lock.json", {"P001": spec})
            self.assertFalse(bench.catalog())
            self.assertIn("P001", bench.catalog(expansion=True))
            bench.copy_input("P001", Path(root) / "blind")
            (data / "board.kicad_pcb").write_bytes(b"changed")
            with self.assertRaises(ValueError):
                bench.copy_input("P001", Path(root) / "modified")

    def test_local_learning_cases_are_opt_in(self):
        with tempfile.TemporaryDirectory() as root, patch.object(bench, "BASE", Path(root)):
            local = bench.learning_root()
            data = local / "cases" / "L01"
            data.mkdir(parents=True)
            (data / "board.kicad_pcb").write_bytes(b"input")
            (data / "board.kicad_pro").write_bytes(b"{}")
            spec = dict(mode="A", split="dev", inputs=bench.hashes(data),
                        reference=bench.hashes(data))
            lock = local / "L.lock.json"
            bench.write(lock, {"L01": spec})
            self.assertEqual(bench.catalog(), {})
            self.assertIn("L01", bench.catalog(learning=True))
            target = Path(root) / "pack"
            bench.copy_input("L01", target)
            self.assertEqual(bench.hashes(target), spec["inputs"])
            (data / "board.kicad_pro").write_bytes(b"modified")
            with self.assertRaises(ValueError):
                bench.copy_input("L01", Path(root) / "second")
            with patch.object(bench, "read", return_value={"L01": dict(
                spec, inputs={**spec["inputs"], "board.answer": "x"}
            )}):
                with self.assertRaises(ValueError):
                    bench.catalog(learning=True)

    @unittest.skipUnless(any((bench.BASE / "constraints" / f"{key}.lock.json").is_file()
                             for key in ("J", "K")), "requires private J/K suite manifests")
    def test_manifest(self):
        cases = bench.catalog()
        self.assertEqual(len(cases), 30)
        self.assertEqual(
            [sum(s["level"] == n for s in cases.values()) for n in range(1, 6)],
            [6, 6, 8, 6, 4],
        )
        self.assertEqual(sum(s["split"] == "heldout" for s in cases.values()), 6)
        self.assertEqual(
            len({s["inputs"]["board.kicad_pcb"] for s in cases.values()}), 30
        )
        for s in cases.values():
            self.assertNotIn("SOURCE.json", s["inputs"])
            if s["mode"] == "A":
                self.assertNotEqual(
                    s["reference"]["board.kicad_pcb"], s["inputs"]["board.kicad_pcb"]
                )

    def test_drc_counts(self):
        data = dict(
            violations=[
                {"severity": "warning"},
                {"severity": "error"},
                {"severity": "exclusion"},
            ],
            schematic_parity=[{}],
            unconnected_items=[{}, {}],
        )
        self.assertEqual(
            bench.tally(data), dict(errors=1, warnings=1, excluded=1, parity=1, opens=2)
        )
        with self.assertRaises(ValueError):
            bench.tally(dict(data, ignored_checks=[{"key": "unconnected_items"}]))
        with self.assertRaises(ValueError):
            bench.tally(dict(data, included_severities=["error"]))
        del data["unconnected_items"]
        with self.assertRaises(KeyError):
            bench.tally(data)

    def test_controlled_inputs(self):
        with (
            tempfile.TemporaryDirectory() as root,
            patch.object(bench, "BASE", Path(root)),
        ):
            payload = {"board.kicad_pcb": b"blank", "board.kicad_pro": b"rules"}
            spec = bench.materialize("T", payload, {}, {"board.kicad_pcb": b"answer"})
            with patch.object(bench, "catalog", return_value={"T": spec}):
                target = Path(root) / "blind"
                bench.copy_input("T", target)
                self.assertEqual((target / "board.kicad_pcb").read_bytes(), b"blank")
                with self.assertRaises(FileExistsError):
                    bench.copy_input("T", target)
                (Path(root) / "cases/T/board.kicad_pro").write_bytes(b"relaxed")
                with self.assertRaises(ValueError):
                    bench.copy_input("T", Path(root) / "next")

    def test_two_step_evidence(self):
        with tempfile.TemporaryDirectory() as root:
            dest = Path(root)
            (dest / "board.kicad_pcb").write_bytes(b"example")
            bench.write(dest / "board.kicad_pro", {})
            bench.write(dest / "metrics.json", {})

            def drc(argv, **kwargs):
                bench.write(
                    Path(argv[argv.index("-o") + 1]),
                    dict(
                        violations=[],
                        unconnected_items=[],
                        schematic_parity=[],
                        ignored_checks=[],
                        included_severities=["error", "warning", "exclusion"],
                    ),
                )

            with patch.object(bench.subprocess, "run", side_effect=drc) as run:
                bench.inspect_board(dest)
                self.assertEqual(run.call_count, 2)
                self.assertIn("--save-board", run.call_args_list[0].args[0])
                self.assertNotIn("--refill-zones", run.call_args_list[1].args[0])
            self.assertTrue(score.verify(dest))
            (dest / "reopen.json").write_text("{}")
            with self.assertRaises(ValueError):
                score.verify(dest)

    def test_copper_islands(self):
        from shapely.geometry import box

        layers = [[box(0, 0, 1, 1), box(2, 0, 3, 1)], [box(0, 0, 3, 1)]]
        probes = [("A", "GND", (0.5, 0.5)), ("B", "GND", (2.5, 0.5))]
        self.assertEqual(score.connectivity(layers, [], probes)["opens"], ["GND"])
        holes = [(0.5, 0.5), (2.5, 0.5)]
        self.assertFalse(score.connectivity(layers, holes, probes)["opens"])
        probes.append(("C", "VCC", (0.7, 0.7)))
        self.assertEqual(
            score.connectivity(layers, holes, probes)["shorts"], [["GND", "VCC"]]
        )

    def test_mechanics(self):
        part = dict(
            value="test",
            footprint="chip",
            pads=[["1", "V", 0, 0, 0, 0, ["RECT", 20, 20]]],
        )
        task = dict(parts={"A": part, "B": part}, size_mil=[800, 600, 0])
        legal = {"A": [100, 100, 0], "B": [200, 200, 180]}
        self.assertEqual(trial.validate(task, legal), [])
        for bad in ([110, 110, 0], [4, 20, 0], [300, 300, 90]):
            self.assertTrue(trial.validate(task, dict(legal, B=bad)))
        self.assertTrue(trial.validate(task, {"A": [100, 100, 0]}))
        self.assertIn('(net 1 "V")', modules.kicad(dict(task, layers=2)).decode())

    def test_no_score_until_review(self):
        sheet = dict(
            points=score.WEIGHTS,
            netlist_checked=True,
            cam_checked=True,
            mechanics_checked=True,
            warnings_reviewed=True,
        )
        self.assertEqual(score.reviewed_score(sheet), 100)
        self.assertIsNone(score.reviewed_score(dict(sheet, cam_checked=False)))
        with self.assertRaises(ValueError):
            score.reviewed_score(dict(sheet, points=dict(score.WEIGHTS, signal=16)))

    def test_native_logs_are_captured(self):
        with (
            tempfile.TemporaryDirectory() as root,
            patch.object(bench.subprocess, "run") as run,
        ):
            run.return_value.returncode = 0
            run.return_value.stderr = b"Font fallback\n"
            bench.worker("place", Path(root), "plan.json")
            self.assertEqual(
                (Path(root) / "native.log").read_bytes(), b"Font fallback\n"
            )
            self.assertTrue(run.call_args.kwargs["capture_output"])
