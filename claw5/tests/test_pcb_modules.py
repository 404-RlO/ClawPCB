"""Pre-placement contracts, inference boundaries and stale board rejection."""

import json
import subprocess
import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

from scripts.pcb_floorplan import search
from scripts.pcb_modules import build, placement_groups, verify


def oscillator():
    pins = {
        "processor": {"a": "alpha", "b": "beta", "n": "", "in": "input"},
        "tank": {"1": "alpha", "2": "beta"},
        "left": {"1": "alpha", "2": "return"},
        "right": {"1": "beta", "2": "return"},
    }
    rule = dict(
        id="local",
        type="passive_crystal",
        anchor="processor",
        pins=["a", "b"],
        nets=["alpha", "beta"],
        crystal="tank",
        loads=["left", "right"],
        feedback=None,
        margin=0.65,
        buffer=1.0,
        layer="top",
        max_signal_vias=0,
        exclude_other_nets=["top", "bottom"],
        guard="reserve",
    )
    return pins, dict(
        format="claw5.electrical/v1",
        units="mm",
        source="fixture",
        ground="return",
        rules=[rule],
    )


class ContractTests(unittest.TestCase):
    def test_inherited_rule_and_anchor_port(self):
        pins, spec = oscillator()
        pins["external"] = {"x": "input", "y": "return"}
        contract = build(pins, electrical=spec, analog=["input"])
        self.assertNotIn("", contract["nets"])
        net = contract["nets"]["beta"]
        self.assertEqual(net["scope"], "internal")
        self.assertEqual((net["layer"], net["max_signal_vias"]), ("top", 0))
        self.assertEqual(net["kind"], "crystal")
        self.assertEqual(net["priority"], 100)
        module = contract["modules"][net["modules"][0]]
        self.assertEqual(module["members"], ["left", "processor", "right", "tank"])
        self.assertIn(["processor", "a"], module["critical_pins"])
        self.assertEqual(module["electrical_rules"], ["local"])
        self.assertEqual(module["interfaces"], ["input", "return"])
        self.assertEqual(contract["nets"]["return"]["source"], "declared")
        self.assertEqual(contract["nets"]["input"]["scope"], "cross")
        self.assertEqual(contract["nets"]["input"]["kind"], "analog")
        spec["rules"][0]["margin"] += 1
        with self.assertRaisesRegex(ValueError, "stale"):
            verify(contract, pins, electrical=spec, analog=["input"])

    def test_bad_electrical_and_grouping(self):
        pins, spec = oscillator()
        with self.assertRaisesRegex(ValueError, "split"):
            build(pins, electrical=spec, groups={"left-only": ["left"]})
        with self.assertRaisesRegex(ValueError, "unexpected pin"):
            build(dict(pins, extra={"2": "alpha"}), electrical=spec)
        with self.assertRaisesRegex(ValueError, "conflicting net"):
            build(pins, electrical=spec, pairs=[["alpha", "beta"]])
        good = build(pins, electrical=spec, groups={"local": list(pins)})
        self.assertEqual(good["nets"]["alpha"]["modules"], ["local"])

    def test_one_controller_can_have_multiple_clock_loops(self):
        pins, spec = oscillator()
        second = deepcopy(spec["rules"][0])
        second.update(id="backup", nets=["x", "y"], pins=["c", "d"],
                      crystal="backup", loads=["l2", "r2"])
        spec["rules"].append(second)
        pins["processor"].update(c="x", d="y")
        pins.update(backup={"1": "x", "2": "y"},
                    l2={"1": "x", "2": "return"}, r2={"1": "y", "2": "return"})
        report = build(pins, electrical=spec)
        (core,) = report["modules"].values()
        self.assertEqual(core["electrical_rules"], ["local", "backup"])
        self.assertEqual(report["nets"]["x"]["rule_id"], "backup")
        self.assertEqual(report["nets"]["alpha"]["rule_id"], "local")

    def test_physical_inventory_and_incident_families(self):
        pins = {
            "start": {"1": "up", "2": "down", "3": "io7", "4": "io8", "5": ""},
            "finish": {"9": "up", "8": "down", "4": "io7", "7": "io8"},
            "frame": {},
        }
        roles = dict(pairs=[["up", "down"]], protected=["up"])
        report = build(pins, **roles)
        self.assertEqual(report["nets"]["down"]["kind"], "differential")
        self.assertEqual(report["nets"]["up"]["kind"], "differential")
        self.assertEqual(report["pairs"], [["up", "down"]])
        self.assertEqual(report["nets"]["io7"]["family"], "IO#")
        self.assertEqual(report["nets"]["io7"]["pins"], [["finish", "4"], ["start", "3"]])
        self.assertEqual(len(report["modules"]), 3)
        reverse = {r: dict(reversed(list(v.items()))) for r, v in reversed(list(pins.items()))}
        self.assertEqual(json.dumps(report), json.dumps(build(reverse, **roles)))
        verify(json.loads(json.dumps(report)), pins, **roles)
        pins["start"].pop("5")
        with self.assertRaisesRegex(ValueError, "stale"):
            verify(report, pins, **roles)

    def test_repeated_branches_do_not_flood_through_a_hub_or_rail(self):
        pins = {"U1": {}}
        for j in range(7):
            pins["U1"][str(j)] = f"request{j}"
            pins[f"port{j}"] = {"1": f"request{j}", "2": f"out{j}", "3": "battery"}
            pins[f"load{j}"] = {"1": f"out{j}", "2": "return"}
            pins[f"bypass{j}"] = {"1": "battery", "2": "return"}
        result = build(pins, supply=["battery"], ground=["return"])
        mods = result["modules"]
        self.assertEqual(len(mods), 15)
        for j in range(7):
            (key,) = result["nets"][f"out{j}"]["modules"]
            self.assertEqual(mods[key]["members"], [f"load{j}", f"port{j}"])
            self.assertEqual(result["nets"][f"request{j}"]["scope"], "cross")

    def test_net_class_and_explicit_role_override(self):
        pins = {"A": {"1": "anonymous", "2": "VCC", "3": "route"}}
        result = build(pins, net_classes={"anonymous": "Analog"}, clock=["VCC"],
                       metadata={"A": {"footprint": "connector", "xy": [1, 2]}})
        self.assertEqual(result["nets"]["anonymous"]["kind"], "analog")
        self.assertEqual(result["nets"]["anonymous"]["source"], "inferred")
        self.assertEqual(result["nets"]["VCC"]["kind"], "clock")
        self.assertEqual(result["nets"]["VCC"]["source"], "declared")
        self.assertNotIn("xy", result)

    def test_placement_aliases_do_not_merge_repeated_roles(self):
        topology = {"pairs": [["k", "i"]], "repeat_families": [["a", "c"]]}
        groups = placement_groups(topology, [{"driver": "a", "output": "b"},
                                            {"driver": "c", "output": "d"}])
        self.assertEqual(list(groups.values()), [["a", "b"], ["c", "d"], ["i", "k"]])
        with self.assertRaises(ValueError):
            placement_groups(topology, [{"driver": "k", "output": "b"}])

    def test_bad_input_cannot_drop_or_reattach_terminals(self):
        pins = {"ref": {"A": "P", "B": "N", "C": "middle"}}
        for bad in [
            dict(pairs=[["P", "N"], ["P", "middle"]]),
            dict(pairs=["PN"]),
            dict(pairs=[["P", "P"]]),
            dict(groups={"a": ["ref"], "b": ["ref"]}),
            dict(groups={"a": ["no-such-item"]}),
            dict(net_classes={"no-such-net": "analog"}),
            dict(supply=["P"], ground=["P"]),
            dict(clock="P"),
        ]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                build(pins, **bad)
        with self.assertRaises(ValueError):
            build({"A": {"": "P"}})

    def test_layout_uses_one_contract_for_all_candidates(self):
        spec = dict(pinmap={"left": {"n": "join"}, "right": {"n": "join"}},
                    groups={"group": ["left", "right"]})
        contract = build(**spec)

        def part(ref, x):
            return dict(parts={ref: [x, 8, 0]}, pins={ref: [x, 8]}, boxes=[[x-1, 7, x+1, 9]])

        job = dict(domains=[[part("left", 5)], [part("right", 40), part("right", 30)]],
                   links=[("left", "right", 1)], bounds=[0, 0, 50, 20])
        view = search(**job, module_inputs=dict(spec, contract=contract))
        self.assertEqual(view["module_contract"], contract)
        self.assertEqual(view["module_domains"], {"group": [0, 1]})
        self.assertEqual(view["candidates"], search(**job)["candidates"])
        contract["nets"]["join"]["priority"] = 0
        with self.assertRaisesRegex(ValueError, "stale"):
            search(**job, module_inputs=dict(spec, contract=contract))
        with self.assertRaisesRegex(ValueError, "inventories differ"):
            search(**job, module_inputs=dict(pinmap={"left": {"n": "join"}}))

    def test_electrical_placement_exports_only_a_complete_contract(self):
        pins, profile = oscillator()
        scale = 1 / 0.0254
        xy = {
            "processor": [(9, 20), (11, 20), (13, 21), (7, 21)],
            "tank": [(9, 10), (11, 10)],
            "left": [(7, 12), (6, 12)],
            "right": [(13, 12), (14, 12)],
        }
        block = dict(
            parts={r: [p[0][0] * scale, p[0][1] * scale, 0] for r, p in xy.items()},
            pins={},
            boxes=[[v * scale for v in box] for box in [(5, 9, 15, 13), (6, 19, 14, 22)]],
            pads_mil=[[r, pin, x * scale, y * scale, 0.6 * scale, 0.6 * scale]
                      for r, nums in pins.items() for pin, (x, y) in zip(nums, xy[r])],
        )
        job = dict(domains=[[block]], links=[], bounds=[0, 0, 30 * scale, 30 * scale],
                   electrical=dict(pinmap=pins, profile=profile, span_weight=1))
        result = search(**job)
        verify(result["module_contract"], pins, electrical=profile)
        self.assertEqual(result["module_domains"], {"core:processor": [0]})
        with self.assertRaisesRegex(ValueError, "electrical inputs differ"):
            search(**job, module_inputs=dict(pinmap={}))
        pins["absent"] = {"n": "input"}
        result = search(**job)
        self.assertNotIn("module_contract", result)
        self.assertEqual(result["module_inventory_difference"], ["absent"])

    def test_cli_build_verify_reject_duplicate_keys_and_preserve_earlier_file(self):
        script = Path(__file__).resolve().parents[1] / "scripts/pcb_modules.py"
        with tempfile.TemporaryDirectory() as temp:
            inp, out = Path(temp, "spec.json"), Path(temp, "out.json")
            inp.write_text(json.dumps(dict(pinmap={"R": {"1": "rail"}})), encoding="utf8")

            def run(mode):
                return subprocess.run(
                    [sys.executable, "-B", str(script), str(inp), mode, str(out)],
                    cwd=temp, capture_output=True, text=True,
                )

            self.assertEqual(run("--out").returncode, 0)
            self.assertEqual(run("--verify").returncode, 0)
            before = out.read_bytes()
            self.assertNotEqual(run("--out").returncode, 0)
            self.assertEqual(out.read_bytes(), before)
            inp.write_text('{"pinmap":{"R":{"1":"different","1":"rail"}}}', encoding="utf8")
            self.assertIn("duplicate JSON field", run("--verify").stderr)


if __name__ == "__main__":
    unittest.main()
