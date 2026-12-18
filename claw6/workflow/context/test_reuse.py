"""Regression tests for shared on-demand Claw6 data."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import brief
import brief_cache as cache


class ReuseTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        env = patch.dict(os.environ, {"CLAW6_BRIEF_CACHE": str(self.root / "store")})
        env.start()
        self.addCleanup(env.stop)
        self.file = self.root / "task.json"
        self.file.write_text(
            '{"version":"fullpcb-v1","parts":[{"ref":"R1","uuid":"part1","pads":[{"pin":"1","net":"A","uuid":"a1"},{"pin":"1","net":"","uuid":"a2"}]},{"ref":"R2","uuid":"part2","pads":[{"pin":"1","net":"B","uuid":"b1"}]}]}',
            encoding="utf8",
        )

    def read(self, expected, **kwargs):
        meta = {}
        v = brief.view(self.file, stats=meta, **kwargs)
        self.assertEqual(meta["cache"], expected)
        return json.loads(v)

    def test_one_pack_all_queries_and_copies(self):
        old = self.read("built", refs=["R1"])
        self.assertEqual(old["parts"], [["R1", [["1", "A"], ["1", ""]]]])
        target = self.root / "other.json"
        target.write_bytes(self.file.read_bytes())
        self.file = target
        with patch.object(brief, "pack", side_effect=AssertionError("repacked")):
            self.assertEqual(
                self.read("hit", nets=["B"], ids=True)["parts"],
                [["R2", "part2", [["1", "B", "b1"]]]],
            )
            self.assertEqual(len(self.read("hit")["parts"]), 2)
            self.assertEqual(self.read("hit")["source"], target.name)
            with self.assertRaises(ValueError):
                brief.view(target, refs=["unknown"])
        self.assertEqual(len(list(cache.directory().rglob("*.jsonl"))), 1)

    def test_modified_same_size_same_time(self):
        old = self.read("built")
        tm = self.file.stat().st_mtime_ns
        self.file.write_bytes(self.file.read_bytes().replace(b'"A"', b'"Z"'))
        os.utime(self.file, ns=(tm, tm))
        new = self.read("built", nets=["Z"])
        self.assertNotEqual(old["sha256"], new["sha256"])
        with patch.object(cache, "FORMAT", "test-v2"):
            self.read("built")
        self.file.unlink()
        with self.assertRaises(FileNotFoundError):
            brief.view(self.file)

    def test_corrupt_and_readonly(self):
        old = self.read("built")
        file = next(cache.directory().rglob("*.jsonl"))
        file.write_bytes(file.read_bytes().replace(b'"A"', b'"Y"'))
        self.assertEqual(self.read("built"), old)
        file.write_bytes(b"partial")
        self.assertEqual(self.read("built"), old)
        with (
            patch.object(cache, "directory", return_value=self.file),
            patch("sys.stderr"),
        ):
            self.assertEqual(self.read("memory"), old)

    def test_native(self):
        self.file = self.root / "board.kicad_pcb"
        self.file.write_text(
            '(kicad_pcb (layers (0 "F.Cu" signal))(footprint "a(b)" (property "Reference" "C1")(pad "1" smd rect))(zone (keepout (tracks not_allowed))))'
        )
        brief.view(self.file, board=True)
        with patch.object(brief, "sexprs", side_effect=AssertionError("reparsed")):
            self.assertIn("keepout", brief.view(self.file, board=True))
            self.assertNotIn("keepout", brief.view(self.file, refs=["C1"]))
            self.assertIn("a(b)", brief.view(self.file, refs=["C1"]))

    def test_transient_publish_error(self):
        replace = os.replace
        attempts = []

        def busy(*args):
            attempts.append(1)
            if len(attempts) == 1:
                raise PermissionError("busy")
            return replace(*args)

        with (
            patch.object(cache.os, "replace", side_effect=busy),
            patch.object(brief, "pack", wraps=brief.pack) as build,
        ):
            self.read("built")
            self.read("hit")
            self.assertEqual(build.call_count, 1)
        self.assertEqual(len(attempts), 2)

    def test_concurrent_first_use(self):
        processes = [
            subprocess.Popen(
                [sys.executable, "-B", brief.__file__, str(self.file), "--stats"],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            for _ in range(5)
        ]
        states = []
        for proc in processes:
            out, err = proc.communicate(timeout=30)
            self.assertEqual(proc.returncode, 0, err)
            states.append(json.loads(out)["cache"])
        self.assertEqual(sorted(states), ["built"] + ["hit"] * 4)


if __name__ == "__main__":
    unittest.main()
