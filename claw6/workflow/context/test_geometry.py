"""Regression fixtures: no lookup by nickname, no rounding and no pad-number merge."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import brief
import pcb_geometry as g
from test_context import verify_file


class Templates(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root = Path(t.name)
        env = patch.dict(os.environ, {"CLAW6_BRIEF_CACHE": str(self.root / "cache")})
        env.start()
        self.addCleanup(env.stop)
        self.path = self.root / "input.kicad_pcb"

    def fp(
        self,
        ref,
        net,
        width="0.6000000000000000001",
        angle="0",
        face="F",
        lock="",
        uid=None,
    ):
        return f'''(footprint "X(1)" (layer "{face}.Cu") {lock}
            (at 20 30 {angle}) (uuid "{uid or uuid4()}")
            (property "Reference" "{ref}") (property "Value" "@G")
            (fp_line(start 1 0)(end 1 1)(stroke(width 0.10)(type solid))(layer "F.CrtYd")(uuid "{uuid4()}"))
            (fp_line(start 0 0)(end 1 0)(stroke(width 0.10)(type solid))(layer "F.CrtYd")(uuid "{uuid4()}"))
            (pad "1" smd rect (at 0 0)(size {width} 1)(layers "F.Cu" "F.Mask")(net "{net}")(uuid "{uuid4()}"))
            (pad "1" thru_hole oval (at 1 0 45)(size 2 1)(drill oval 1 0.5)(layers "*.Cu")(net 2 "other")(uuid "{uuid4()}"))
            (pad "" np_thru_hole circle(at 0 2)(size 1 1)(drill 1)(layers "*.Cu"))
            (zone (keepout (vias not_allowed))) (unknown "retain this"))'''

    def test_different_pose_nets_and_precision(self):
        self.path.write_text(
            "(kicad_pcb "
            + self.fp("X1", "A")
            + self.fp("X2", "B", angle="90", face="B", lock="(locked yes)")
            + self.fp("X3", "C", width="0.6000000000000000002")
            + "(segment (start 1 2)(end 2 3))(via(at 2 3)))"
        )
        verify_file(self.path)
        stats = {}
        s = brief.view(self.path, stats=stats)
        self.assertEqual(stats["geometry_groups"], 2)
        self.assertEqual(stats["instances"], 3)
        self.assertIn("(@style ", s)
        self.assertIn("0.6000000000000000002", s)
        with patch.object(g, "pack", side_effect=AssertionError("repacked")):
            sub = brief.view(self.path, refs=["X2"])
            self.assertIn("locked yes", sub)
            self.assertIn("B.Cu", sub)
            self.assertNotIn('"X1"', sub)
            self.assertIn("segment", brief.view(self.path, board=True))
            self.assertNotIn("@use", brief.view(self.path, expanded=True))

    def test_uuid_link(self):
        uid = str(uuid4())
        self.path.write_text(
            "(kicad_pcb "
            + self.fp("X1", "GND", uid=uid)
            + f'(group "test"(members "{uid}")))'
        )
        _, s = verify_file(self.path)
        self.assertEqual(s.count(uid), 2)
        self.assertIn("@id", s)

    def test_raw_fallback(self):
        self.path.write_text('(kicad_pcb (future @id)(layers (0 "F.Cu" signal)))')
        _, s = verify_file(self.path)
        self.assertNotIn("format", json.loads(s.splitlines()[0]))

    def test_unexpected_slot(self):
        with self.assertRaises(ValueError):
            g.expand(["(", "footprint", '"A"', ")"], [], {"net": ['"extra"']})


if __name__ == "__main__":
    unittest.main()
