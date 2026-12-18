"""Copper readability and evidence-bound length matching, no EDA install needed."""
import math
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from pcb_route_quality import audit, tangent
sys.path.pop(0)


def segment(a, b, n="A", w=8, arc=0):
    return dict(net=n, a=a, b=b, layer=1, width=w, angle=arc)


def check(lines, groups=(), **kwargs):
    return audit(lines, [], dict(max_turn_deg=45, short_mm=.4, widths_mil={},
                                 default_width_mil=8, match_groups=groups), **kwargs)


class RouteTests(unittest.TestCase):
    def test_rotated_right_and_acute(self):
        leg = segment((0, 0), (1, 1))
        for end, key in [((2, 0), "right"), ((1, 0), "acute")]:
            r = check([leg, segment(end, (1, 1))])
            self.assertEqual(r["counts"][key], 1)
            self.assertIsNone(r["rank"])

    def test_smooth_quarter_turn(self):
        for sign in (1, -1):
            path = [segment((-1, 0), (0, 0)), segment((0, 0), (1, sign), arc=sign*90),
                    segment((1, sign), (1, sign*2))]
            self.assertEqual(check(path)["geometry"], "PASS")
            self.assertAlmostEqual(tangent((0,0), (1,sign), sign*90)[2], math.pi/2)
            path[1]["angle"] *= -1
            self.assertEqual(check(path)["geometry"], "BLOCK")

    def test_width_changes(self):
        r = check([segment((i,0), (i+1,0), w=w) for i,w in enumerate((32,10,32))])
        self.assertEqual(r["counts"]["width_steps"], 2)
        self.assertEqual(r["counts"]["variable_nets"], 1)
        self.assertEqual(r["geometry"], "BLOCK")

    def test_branch_pad_and_short(self):
        lines = [segment((0,0), (1,0)), segment((1,0), (1,1))]
        self.assertEqual(check(lines, on_pad=lambda *args: True)["counts"]["right"], 0)
        self.assertEqual(check(lines+[segment((1,0), (2,0))])["counts"]["right"], 0)
        jog = [lines[0],segment((1,0),(1.1,.1)),segment((1.1,.1),(2,.1))]
        self.assertEqual(check(jog)["counts"]["short_between_bends"], 1)

    def test_match_requires_evidence_and_checks_actual_lengths(self):
        paths = [segment((0,0),(1,0),"DP"), segment((0,1),(1.254,1),"DN")]
        rule = dict(nets=["DP","DN"], max_skew_mil=10, source="test specification")
        self.assertEqual(check(paths,[rule])["geometry"], "PASS")
        self.assertEqual(check(paths,[dict(rule,max_skew_mil=9)])["geometry"], "BLOCK")
        for bad in (dict(rule,source=""),dict(rule,nets=["DP","MISSING"])):
            with self.assertRaises(ValueError):
                check(paths,[bad])
        with self.assertRaises(ValueError):
            check(paths+[segment((1,0),(1,1),"DP"),segment((1,0),(2,0),"DP")],[rule])

    def test_uart_names_do_not_trigger_tuning(self):
        lines = [segment((0,0),(9,0),"USART_TXD"),segment((0,1),(2,1),"USART_RXD")]
        self.assertEqual(check(lines)["match_groups"], [])


class CleanupTests(unittest.TestCase):
    def test_jog_cleanup_respects_obstacle_and_endpoints(self):
        from scripts.pcb_route_smooth import simplify
        path = [(0,0), (1,0), (1.2,.2), (2,.2), (2.2,0), (3,0)]
        self.assertEqual(simplify(path,lambda alt: False),path)
        self.assertEqual(simplify(path,lambda alt: True),[path[0],path[-1]])

    def test_length_is_final_tie_breaker(self):
        long = check([segment((0,0),(6,0))])
        jog = check([segment((0,0),(1,0)),segment((1,0),(2,1))])
        self.assertLess(long["rank"],jog["rank"])

