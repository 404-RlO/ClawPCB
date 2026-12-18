"""Capability/evidence negative cases; synthetic fixtures never approve hardware."""
import copy
import json
from pathlib import Path
import shutil
import tempfile
import unittest

from claw2.validation import ValidationRegistry, sha256
from claw2.validation_evidence import compose_layers

ROOT = Path(__file__).resolve().parents[1]


class ValidationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        (self.root / "configs").mkdir()
        (self.root / "configs/hardware_catalog.json").write_text(json.dumps({"items": [
            {"id": "board-demo", "name": "Demo", "simulator": "builtin", "pins": ["GND", "1"]},
            {"id": "no-pins", "name": "No pins", "simulator": "builtin", "pins": []}]}))
        self.database = self.root / "component_database"
        shutil.copytree(ROOT / "component_database/schemas", self.database / "schemas")
        (self.database / "validation").mkdir()
        (self.database / "reference_circuits").mkdir()
        self.asset = self.root / "model.cir"
        self.asset.write_text('.subckt TEST IN OUT\nR1 IN OUT 1k\n.ends\n')
        self.asset_spec = {"workspace": "claw2", "path": "model.cir", "sha256": sha256(self.asset)}
        self.data = {"schema_version": 1, "components": {
            "chip-demo": {"name": "Demo chip", "role": "regulator", "models": {
                "analog": {"kind": "file", "engine": "ngspice", "fidelity": "vendor",
                           "conditions": ["Synthetic test only"], "asset": self.asset_spec,
                           "pin_mapping": {"IN": "pin1", "OUT": "pin2"}},
                "physical": {"kind": "file", "engine": "tscircuit", "fidelity": "package_geometry",
                             "conditions": ["Synthetic test only"], "asset": self.asset_spec}}, "references": []},
            "mcu-demo": {"name": "MCU proxy", "role": "mcu", "models": {"firmware": {
                "kind": "proxy", "engine": "wokwi", "fidelity": "firmware_proxy", "proxy_id": "board-demo",
                "conditions": ["Firmware logic only"]}}, "references": []}}}
        self.reference = {"schema_version": 1, "id": "demo", "revision": 1, "status": "candidate",
                          "name": "Demo", "description": "Synthetic reference", "conditions": [],
                          "components": [{"ref": "U1", "component_id": "chip-demo"}],
                          "blocks": [{"id": "power", "domain": "analog", "refs": ["U1"], "conditions": ["Test only"]}],
                          "source_inputs": [self.asset_spec], "references": [], "constraints": {"input_V": 5},
                          "required_stages": ["firmware_build", "local_analog", "pcb_checks", "physical_board"]}
        self.write_data()

    def write_data(self):
        (self.database / "validation/capabilities.json").write_text(json.dumps(self.data), encoding="utf-8")
        (self.database / "reference_circuits/demo.json").write_text(json.dumps(self.reference), encoding="utf-8")

    def registry(self):
        self.write_data()
        return ValidationRegistry(self.root, {"claw2": self.root})

    def test_catalog_builtin_is_attemptable_not_behavior_verified(self):
        result = self.registry().selection(["board-demo"])
        self.assertTrue(result["eligible_to_attempt"])
        self.assertFalse(result["behavior_verified"])
        self.assertFalse(result["components"][0]["execution_verified"])

    def test_unknown_and_missing_pins_are_not_inferred_supported(self):
        for part in ["unknown", "no-pins"]:
            self.assertFalse(self.registry().selection([part])["eligible_to_attempt"])

    def test_model_file_exists_does_not_mean_execution_passed(self):
        result = self.registry().selection(["chip-demo"], "analog")
        self.assertTrue(result["eligible_to_attempt"])
        self.assertTrue(result["components"][0]["asset_present"])
        self.assertFalse(result["components"][0]["execution_verified"])

    def test_analog_file_without_pin_mapping_is_blocked(self):
        del self.data["components"]["chip-demo"]["models"]["analog"]["pin_mapping"]
        self.assertFalse(self.registry().selection(["chip-demo"], "analog")["eligible_to_attempt"])

    def test_missing_model_is_not_replaced_by_a_footprint(self):
        self.data["components"]["chip-demo"]["models"]["analog"] = {
            "kind": "missing", "engine": "ngspice", "fidelity": "unknown", "conditions": []}
        registry = self.registry()
        self.assertTrue(registry.selection(["chip-demo"], "physical")["eligible_to_attempt"])
        self.assertFalse(registry.selection(["chip-demo"], "analog")["eligible_to_attempt"])

    def test_unknown_engine_is_not_attemptable(self):
        self.data["components"]["chip-demo"]["models"]["analog"]["engine"] = "unregistered"
        self.assertFalse(self.registry().selection(["chip-demo"], "analog")["eligible_to_attempt"])

    def test_changed_model_hash_is_rejected(self):
        registry = self.registry()
        self.asset.write_text("changed model")
        self.assertFalse(registry.selection(["chip-demo"], "analog")["eligible_to_attempt"])

    def test_missing_model_file_is_rejected(self):
        registry = self.registry()
        self.asset.unlink()
        self.assertFalse(registry.selection(["chip-demo"], "analog")["eligible_to_attempt"])

    def test_unsafe_asset_paths_are_rejected_without_leaking_absolute_paths(self):
        registry = self.registry()
        for value in ["../outside", "/absolute", "C:/secret", "C:secret", "\\\\host\\share", "foo\\bar", "model.cir:secret"]:
            with self.subTest(value=value):
                okay, issues = registry.check_asset({**self.asset_spec, "path": value})
                self.assertFalse(okay)
                self.assertNotIn(value, str(issues))

    def test_linked_asset_is_rejected(self):
        link = self.root / "linked.cir"
        try:
            link.symlink_to(self.asset)
        except OSError:
            self.skipTest("Windows symbolic-link privilege unavailable")
        self.assertFalse(self.registry().check_asset({**self.asset_spec, "path": "linked.cir"})[0])

    def test_proxy_is_limited_to_firmware(self):
        registry = self.registry()
        self.assertTrue(registry.selection(["mcu-demo"], "firmware")["eligible_to_attempt"])
        self.assertFalse(registry.selection(["mcu-demo"], "analog")["eligible_to_attempt"])

    def test_proxy_to_an_unknown_runtime_type_is_blocked(self):
        self.data["components"]["mcu-demo"]["models"]["firmware"]["proxy_id"] = "missing-board"
        self.assertFalse(self.registry().selection(["mcu-demo"])["eligible_to_attempt"])

    def test_empty_selection_bad_domain_and_path_identifier_are_rejected(self):
        registry = self.registry()
        for parts, domain in [([], "analog"), (["chip-demo"], "all"), (["../escape"], "physical")]:
            with self.assertRaises(ValueError):
                registry.selection(parts, domain)
        with self.assertRaises(ValueError):
            registry.reference("../escape")

    def test_declared_behavior_pass_or_approved_reference_is_schema_rejected(self):
        self.data["components"]["chip-demo"]["models"]["analog"]["behavior_verified"] = True
        with self.assertRaises(ValueError):
            self.registry()
        del self.data["components"]["chip-demo"]["models"]["analog"]["behavior_verified"]
        self.reference["status"] = "approved"
        with self.assertRaises(ValueError):
            self.registry().reference("demo")

    def test_reference_candidate_does_not_imply_whole_board_passed(self):
        result = self.registry().reference("demo")
        self.assertTrue(result["source_bindings_valid"])
        self.assertTrue(result["blocks"][0]["eligible_to_attempt"])
        self.assertFalse(result["whole_board_verified"])
        self.assertFalse(result["physical_verified"])

    def test_changed_reference_source_invalidates_every_block(self):
        registry = self.registry()
        self.asset.write_text("changed input")
        result = registry.reference("demo")
        self.assertFalse(result["source_bindings_valid"])
        self.assertFalse(result["blocks"][0]["eligible_to_attempt"])

    def test_retired_reference_is_not_attemptable(self):
        self.reference["status"] = "retired"
        self.assertFalse(self.registry().reference("demo")["blocks"][0]["eligible_to_attempt"])

    def test_unknown_and_duplicate_reference_labels_are_rejected(self):
        self.reference["blocks"][0]["refs"] = ["UNKNOWN"]
        with self.assertRaises(ValueError):
            self.registry().reference("demo")
        self.reference["blocks"][0]["refs"] = ["U1"]
        self.reference["components"].append(copy.deepcopy(self.reference["components"][0]))
        with self.assertRaises(ValueError):
            self.registry().reference("demo")

    def test_local_results_never_promote_to_whole_board_or_physical(self):
        ref = self.registry().reference("demo")
        report = compose_layers(ref, pcb_ok=True, analog_ok=True, firmware_ok=True, behavior_ok=True)
        self.assertEqual(report["layers"]["local_analog"]["state"], "passed")
        self.assertEqual(report["layers"]["physical_board"]["state"], "not_executed")
        self.assertFalse(report["gates"]["whole_board_verified"])
        self.assertFalse(report["gates"]["physical_verified"])
        self.assertIn("physical_board", report["gates"]["missing_required_stages"])

    def test_stale_subject_cannot_reuse_passed_evidence(self):
        report = compose_layers(self.registry().reference("demo"), analog_ok=True, evidence_current=False)
        self.assertEqual(report["layers"]["local_analog"]["state"], "stale")

    def test_preflight_does_not_write_registry_or_model_files(self):
        registry = self.registry()
        before = {str(p): sha256(p) for p in self.root.rglob("*") if p.is_file()}
        registry.reference("demo")
        after = {str(p): sha256(p) for p in self.root.rglob("*") if p.is_file()}
        self.assertEqual(before, after)
