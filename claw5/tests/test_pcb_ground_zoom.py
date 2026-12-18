"""Multi-model reference via refinement without CAD file dependencies."""

import json
import unittest
from unittest.mock import patch

import numpy as np
import shapely as sh

from scripts import pcb_ground_zoom as zoom


class GroundZoomTests(unittest.TestCase):
    def test_every_pin_and_model_veto_worse_access(self):
        fixed = np.full((3, 2), np.inf)
        costs = np.array(
            [[[5, 1, 3], [3, 2, 3]], [[5, 1, 3], [3, 2, 3]], [[5, 1, 3], [3, 4, 3]]], float
        )
        pick, after = zoom.reassign(fixed, costs, [[0, 0], [0, 1], [0, 2]], 1, 0.5)
        self.assertEqual(pick, [2])
        self.assertTrue((after <= costs[:, :, 0]).all())

    def test_spacing_between_retained_and_new_holes(self):
        fixed = np.full((2, 2), np.inf)
        costs = np.array([[[9, 12, 1, 2], [9, 3, 6, 5]]] * 2)
        points = [[1, 2], [4, 1], [4, 1.5], [2, 1]]
        pick, after = zoom.reassign(fixed, costs, points, 2, 1.2)
        self.assertEqual(pick, [3, 1])
        self.assertEqual(after.tolist(), [[2, 3]] * 2)
        with self.assertRaises(ValueError):
            zoom.reassign(fixed, costs, points, 5, 1.2)

    def test_mask_and_fixed_vias_excluded(self):
        top = sh.box(5, -8, 24, 7)
        bottom = sh.union_all([sh.box(8, -5, 12, 3), sh.box(5, -1, 7, 1)])
        mask = sh.box(9, -4, 10, 2)
        xy = zoom.neighbourhood(
            top,
            bottom,
            mask,
            top.bounds,
            [(8.5, 1.0)],
            [(9.0, 1.0)],
            pitch=0.1,
            radius=3.0,
            margin=0.15,
            spacing=1.2,
        )
        self.assertTrue(len(xy))
        self.assertGreater(xy[:, 0].min(), 8.0)
        self.assertFalse(sh.intersects_xy(mask, *xy.T).any())
        self.assertGreaterEqual(np.min(np.linalg.norm(xy - [9.0, 1.0], axis=1)), 1.2 - 1e-7)

    def test_copper_prediction_and_rollback(self):
        plane = sh.box(0, 0, 15, 10)
        models = {
            k: dict(step=v, erosion=0.04)
            for k, v in {"coarse": 0.1, "fine": 0.05, "isolated": 0.1}.items()
        }
        before = {k: dict(pins={"port": 5.0}, p90=5.0, worst=5.0) for k in models}
        proposal = dict(moves=[], models=before, final_vias=1)
        args = (
            proposal,
            plane,
            plane,
            plane.bounds,
            {"port": (3.0, 3.0)},
            [(8.0, 3.0)],
            [],
            {k: [] for k in models},
            models,
            sh.box(2, 2, 4, 4),
        )
        after = zoom.refine(*args, pitch=0.1)
        self.assertEqual(after["zoom"]["status"], "PREDICTED")
        self.assertEqual(after["zoom"]["before_models"], before)
        self.assertEqual(after["final_vias"], 1)
        self.assertEqual(len(after["moves"]), 1)
        self.assertEqual(after["moves"][0][0], (8.0, 3.0))
        self.assertTrue(all(m["worst"] < 5 for m in after["models"].values()))
        json.dumps(after, allow_nan=False)
        self.assertEqual(proposal["moves"], [])
        with patch.object(zoom, "distances", return_value={"pins": {"port": {"mm": 6.0}}}):
            rejected = zoom.refine(*args, pitch=0.1)
        self.assertEqual(rejected["zoom"]["status"], "RETAINED")
        self.assertEqual(rejected["moves"], [])
        self.assertEqual(rejected["models"], before)

    def test_no_new_holes_without_discretionary_budget(self):
        proposal = dict(moves=[], final_vias=0)
        self.assertIs(zoom.refine(proposal, None, None, None, {}, [], [], {}, {}, None), proposal)


if __name__ == "__main__":
    unittest.main()
