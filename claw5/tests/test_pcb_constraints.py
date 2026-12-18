import unittest
from scripts.pcb_constraints import evaluate, rank, reference_coverage


class LayoutTests(unittest.TestCase):
    def setUp(self):
        self.board = {
            "footprint": {"U": {"x": 0, "y": 0, "pins": [
                {"padNumber": "1", "x": 0, "y": 0},
                {"padNumber": "2", "x": 100, "y": 0}]}},
            "tracks": [{"net": "A", "l": 1, "a": [0, 0], "b": [100, 0]}],
            "vias": []}
        self.rules = {"fixed": {"U": [0, 0]},
                      "distance": [{"id": "gap", "pads": ["U.1", "U.2"], "max": 2.54}],
                      "groups": {"pair": {"nets": ["A"], "layers": [1], "max_vias": 0}},
                      "weights": {"gap": 2}}

    def test_hard_limits_before_cost(self):
        good = evaluate(self.board, self.rules)
        self.assertEqual(good["cost"], 5.08)
        self.board["footprint"]["U"]["x"] = 1
        self.board["tracks"][0]["l"] = 2
        self.board["vias"].append({"net": "A"})
        self.rules["groups"]["pair"]["nets"].append("B")
        self.rules["distance"][0]["max"] = 2
        bad = evaluate(self.board, self.rules)
        self.assertEqual(set(bad["violations"]), {"anchor:U", "gap", "pair:layers", "pair:vias", "pair:missing"})
        bad["cost"] = 0
        self.assertIs(rank([bad, good]), good)
        with self.assertRaises(ValueError):
            rank([bad])

    def test_sampling_is_length_weighted(self):
        self.board["tracks"].append({"net": "A", "l": 2, "a": [0, 0], "b": [300, 0]})
        result = reference_coverage(self.board, {"A"}, lambda layer, x, y: layer == 1)
        self.assertEqual(result["percent"], 25)
        with self.assertRaises(ValueError):
            reference_coverage(self.board, {"B"}, lambda *args: True)

    def test_waypoint_must_be_on_route(self):
        from scripts.pcb_constraints import ordered_path
        a, b, c = [0, 0], [100, 0], [110, 10]
        self.board["tracks"].append({"net": "A", "l": 1, "a": b, "b": c})
        self.assertTrue(ordered_path(self.board, "A", [a, b, c], 1))
        self.assertFalse(ordered_path(self.board, "A", [a, c, b], 1))
        self.assertFalse(ordered_path(self.board, "A", [a, b], 2))

    def test_rotated_smd_clearance_and_local_supply(self):
        self.board["footprint"]["U"]["pins"] = [
            {"padNumber": "1", "x": 0, "y": 0, "pad": ["RECT", 10, 40],
             "rotation": 90, "hole": None}]
        via = {"net": "V", "x": 19, "y": 0, "holeDiameter": 10}
        self.board["vias"] = [via]
        rules = {"min_via_pad_gap_mm": .06, "nearby_vias": [
            {"id": "supply", "pad": "U.1", "net": "V", "radius_mm": 1, "min_count": 1}]}
        self.assertEqual(evaluate(self.board, rules)["violations"], ["via-pad:U.1"])
        via["x"] = 30
        self.assertFalse(evaluate(self.board, rules)["violations"])
        via["net"] = "GND"
        self.assertEqual(evaluate(self.board, rules)["violations"], ["supply"])
        via.update(x=50, net="V")
        self.assertEqual(evaluate(self.board, rules)["violations"], ["supply"])
