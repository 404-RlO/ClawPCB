import itertools
import unittest

import shapely as sh

from scripts.pcb_fanout_style import fanouts, pad_arcs
from scripts.pcb_sweep import cost, reverse


def pattern(matrix=(1, 0, 0, 1, 0, 0), net="test", layer=8, offset=0.45):
    a, b, c, d, x, y = matrix

    def pt(u, v):
        return (a * u + b * v + x, c * u + d * v + y)

    pad = sh.Polygon([pt(i, j) for i, j in [(-1, -0.18), (0.1, -0.18), (0.1, 0.18), (-1, 0.18)]])
    via = sh.Point(pt(1.35, offset)).buffer(0.34)
    return [("X", net, layer, pt(0, 0), pt(1.35, offset), 0.2, -35 * (a * d - b * c))], [
        (net, layer, "pad", pad),
        (net, layer, "via", via),
    ]


def solve(t, objects, fixed=(), guard=None):
    return fanouts(t, objects, fixed, guard or {}, "ref", gap=0.18, via_gap=0.21, margin=0.32)


class FanoutTests(unittest.TestCase):
    def test_rotation_reflection_reversal(self):
        for transform in [(1, 0, 0, 1, 0, 0), (0, -1, 1, 0, 22, -12), (-1, 0, 0, 1, 8, 11)]:
            t, objects = pattern(transform, "renamed", 13)
            for path in (t, reverse(t)):
                self.assertEqual(pad_arcs(path, objects), 1)
                result = solve(path, objects)["X"]["route"]
                self.assertEqual(cost(result)[0], 1)
                self.assertEqual(len(result), 2)
                self.assertTrue(all((e[1], e[2], e[5], e[6]) == ("renamed", 13, 0.2, 0) for e in result))
                self.assertTrue(
                    any(
                        abs(abs(p[0] - q[0]) - abs(p[1] - q[1])) < 1e-6 for _, _, _, p, q, _, _ in result
                    )
                )
                vertices = {result[0][3], result[-1][4]}
                self.assertIn(t[0][4], vertices)
                self.assertTrue(any(objects[0][3].covers(sh.Point(p)) for p in vertices))

    def test_straight_when_aligned(self):
        t, o = pattern(offset=0.05)
        route = solve(t, o)["X"]["route"]
        self.assertEqual(len(route), 1)
        self.assertEqual(route[0][3][1], route[0][4][1])
        self.assertEqual(route[0][-1], 0)

    def test_conflicts_and_protection(self):
        t, o = pattern()
        self.assertFalse(solve(t, o, {"test"}))
        self.assertFalse(solve(*pattern(net="ref")))
        block = sh.box(0.55, -0.2, 0.65, 0.65)
        self.assertFalse(solve(t, o + [("foreign", 8, "pad", block)]))
        self.assertTrue(solve(t, o + [("foreign", 9, "pad", block)]))
        self.assertFalse(solve(t, o, guard={8: sh.STRtree([block])}))

    def test_leave_internal_curve_and_straight_exit(self):
        t, o = pattern()
        self.assertFalse(solve(t, o[1:]))
        straight = [(*t[0][:4], (1.35, 0), 0.2, 0)]
        self.assertFalse(solve(straight, o))

    def test_elbow_becomes_short_diagonal(self):
        pts = [(0, 0), (0.7, 0), (0.9, 0.2), (0.9, 3)]
        t = [
            (str(i), "test", 8, p, q, 0.2, 90 if i == 1 else 0)
            for i, (p, q) in enumerate(itertools.pairwise(pts))
        ]
        objects = [("test", 8, "pad", sh.box(-0.5, -0.2, 0.15, 0.2))]
        route = solve(t, objects)["0"]["route"]
        self.assertEqual(cost(route)[0], 1)
        self.assertEqual(route[-1][4], pts[-1])
        self.assertEqual(len(route), 2)

    def test_short_via_approach_also_centres_the_pad(self):
        _, objects = pattern()
        t = [
            ("x", "test", 8, (0, 0), (0.55, 0), 0.2, 0),
            ("y", "test", 8, (0.55, 0), (1.35, 0.45), 0.2, 58.7155),
        ]
        route = solve(t, objects)["x"]["route"]
        self.assertEqual(route[0][3][1], 0)
        self.assertEqual(route[0][4], (0.9, 0))
        self.assertEqual(route[-1][4], (1.35, 0.45))
        self.assertEqual(cost(route)[0], 1)
        reloaded = [(str(i), *e[1:]) for i, e in enumerate(route)]
        self.assertFalse(solve(reloaded, objects))

    def test_arc_count_counts_lands_not_tracks(self):
        t, objects = pattern()
        self.assertEqual(pad_arcs(t, [objects[0], ("test", 8, "pad", objects[1][-1])]), 2)
        self.assertEqual(pad_arcs(t, []), 0)

    def test_no_new_cross_net_clearance_violation(self):
        t, o = pattern()
        # Intersecting foreign copper must prevent the local edit.
        u, other = pattern((1, 0, 0, -1, 0, 0.45), "other")
        self.assertFalse(solve(t + [("Y", *u[0][1:])], o + other))
