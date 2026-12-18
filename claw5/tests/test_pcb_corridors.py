"""Blank board resource allocation, independent of the CAD importers."""

import json
import unittest

from scripts.pcb_corridors import plan


def specimen():
    classes = dict(
        ref=("ground", 86),
        feed=("power", 88),
        resonator=("crystal", 100),
        a=("signal", 45),
        b=("signal", 45),
        local=("signal", 45),
    )
    contract = dict(
        modules={"A": {}, "B": {}},
        nets={
            n: dict(
                kind=k,
                priority=p,
                scope="cross" if n in ("a", "b") else "internal",
                modules=["A", "B"] if n in ("a", "b") else ["A"],
            )
            for n, (k, p) in classes.items()
        },
    )
    pads = [
        dict(ref=f"J{i}", net=n, x=x, y=y, w=0.5, h=0.5, layers=[5])
        for n, y in zip(classes, (2, 5, 8, 11, 12, 16))
        for i, x in enumerate((1, 28))
    ]
    return dict(
        contract=contract,
        pads=pads,
        widths=dict.fromkeys(classes, 0.2),
        bounds=[0, 0, 30, 20],
        layers=[5, 14],
        clearance=0.2,
        bundles=[dict(nets=["a", "b"], axis="x", pitch=0.7)],
    )


class CorridorTests(unittest.TestCase):
    def test_contract_priorities_and_determinism(self):
        args = specimen()
        result = plan(**args)
        args["pads"].reverse()
        self.assertEqual(result, plan(**args))
        self.assertEqual(result, json.loads(json.dumps(result, allow_nan=False)))
        self.assertEqual(result["modules"]["B"]["cross"], 2)
        schedule = result["schedule"]
        self.assertEqual(schedule[0]["nets"], ["resonator"])
        self.assertEqual(schedule[-1]["nets"], ["local"])
        self.assertEqual(sorted(n for row in schedule for n in row["nets"]), sorted(args["widths"]))
        self.assertEqual(
            {r["kind"] for r in result["reservations"]}, {"supply", "ground", "bus", "critical"}
        )
        self.assertEqual(result["nets"]["a"]["group"], result["nets"]["b"]["group"])
        self.assertEqual(result["nets"]["b"]["lane"], 1)
        self.assertTrue(
            all(r["layer"] == 5 for r in result["reservations"] if r["kind"] == "critical")
        )
        self.assertTrue(
            all(r["layer"] == 14 for r in result["reservations"] if r["kind"] == "ground")
        )

    def test_bus_keeps_order_and_uses_other_layer(self):
        args = specimen()
        args["obstacles"] = [dict(box=[0, 8.5, 30, 15], layers=[5])]
        result = plan(**args)
        (band,) = [r for r in result["reservations"] if r["kind"] == "bus"]
        self.assertEqual(band["layer"], 14)
        self.assertEqual(band["nets"], ["a", "b"])
        self.assertAlmostEqual(band["width"], 0.9)
        self.assertAlmostEqual(band["positions"][1] - band["positions"][0], 0.7)
        self.assertFalse(result["rejected_bundles"])
        # Same inputs mirrored and with axes transposed, no board-specific frame.
        for p in args["pads"]:
            p["x"], p["y"] = p["y"] - 30, p["x"]
        args["bounds"] = [-30, 0, -10, 30]
        args["obstacles"][0]["box"] = [-21.5, 0, -15, 30]
        args["bundles"][0]["axis"] = "y"
        (turned,) = [r for r in plan(**args)["reservations"] if r["kind"] == "bus"]
        self.assertEqual((turned["axis"], turned["layer"]), ("y", 14))
        for a, b in zip(turned["positions"], band["positions"]):
            self.assertAlmostEqual(a + 30, b)

    def test_unsatisfied_request_is_visible_and_not_reserved(self):
        args = specimen()
        args["obstacles"] = [dict(box=args["bounds"], layers=args["layers"])]
        result = plan(**args)
        self.assertTrue(result["conflicts"])
        self.assertEqual(result["reservations"], [])
        self.assertEqual(result["rejected_bundles"][0]["reason"], "blocked trunk")
        self.assertTrue(all(c["capacity"] == 0 for c in result["conflicts"]))
        self.assertNotEqual(result["nets"]["a"]["group"], result["nets"]["local"]["group"])

    def test_disjoint_bands_and_fixed_classes(self):
        args = specimen()
        args["bundles"][0]["nets"] = ["resonator", "a"]
        result = plan(**args)
        self.assertEqual(result["rejected_bundles"][0]["reason"], "protected electrical class")
        self.assertFalse(any(row["kind"] == "bus" for row in result["reservations"]))
        args = specimen()
        args["bundles"] *= 2
        with self.assertRaises(ValueError):
            plan(**args)

    def test_widths_and_obstacles_cannot_silently_disappear(self):
        args = specimen()
        args["widths"]["a"] = float("nan")
        with self.assertRaises(ValueError):
            plan(**args)
        args = specimen()
        args["pads"][1]["layers"] = [0]
        with self.assertRaises(ValueError):
            plan(**args)
        args = specimen()
        args["pads"][0]["net"] = "extra"
        with self.assertRaises(ValueError):
            plan(**args)


if __name__ == "__main__":
    unittest.main()
