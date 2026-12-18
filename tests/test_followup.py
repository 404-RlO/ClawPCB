"""Product/version isolation and stdio checks; synthetic fixtures never approve users."""
import asyncio
import copy
import io
import json
from pathlib import Path
import shutil
import tempfile
import tomllib
import unittest
from unittest.mock import patch

from claw2.followup import Followup
from support import project_context, BOARD

SOURCE = Path(__file__).resolve().parents[1]
SPEC = {"mode": "carrier", "reference_id": "", "input_voltage_V": 5,
        "output_voltage_V": 3.3, "target_current_A": 0.5, "board_width_mm": 70,
        "board_height_mm": 56, "interfaces": "GPIO4 LED, UART 3.3V", "notes": ""}


class FollowupTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        project = self.root / "workspace/test"
        project.mkdir(parents=True)
        context = project_context(self.root, project)
        self.store = context.__enter__()
        self.addCleanup(context.__exit__, None, None, None)
        (self.root / "configs").mkdir()
        shutil.copy2(SOURCE / "configs/hardware_catalog.json", self.root / "configs/hardware_catalog.json")
        for folder in ("schemas", "validation", "reference_circuits"):
            shutil.copytree(SOURCE / "component_database" / folder, self.root / "component_database" / folder)
        self.followup = Followup("test", root=self.root, design=self.store)

    def ready(self, board=BOARD):
        state = self.store.propose_hardware(board, [], "Synthetic candidate")
        self.store.confirm_hardware(state["revision"])
        state = self.store.propose_wiring([], "Synthetic fixture")
        return self.store.confirm_wiring(state["revision"])

    def save(self, spec=None, revision=0):
        return self.followup.save_product(copy.deepcopy(spec or SPEC), revision=revision,
                                          design_revision=self.store.load()["revision"])

    def test_unconfirmed_project_can_inspect_but_not_save_product(self):
        overview = self.followup.overview()
        self.assertFalse(overview["can_save_product"])
        self.assertFalse(overview["whole_board_verified"])
        with self.assertRaises(ValueError):
            self.save()
        self.assertFalse(self.followup.directory.exists())

    def test_candidate_save_preserves_confirmations_and_retains_revisions(self):
        self.ready()
        original = self.store.path.read_bytes()
        first = self.save()
        self.assertEqual(first["state"], "candidate")
        second = self.save({**SPEC, "board_width_mm": 80}, revision=1)
        self.assertEqual(second["revision"], 2)
        self.assertEqual(self.followup._read("product-000001.json")["spec"]["board_width_mm"], 70)
        self.assertEqual(original, self.store.path.read_bytes())
        self.assertFalse(self.followup.overview()["pcb_generation_available"])

    def test_stale_product_and_design_revisions_cannot_overwrite(self):
        state = self.ready()
        self.save()
        before = self.followup._path("product.json").read_bytes()
        with self.assertRaisesRegex(ValueError, "产品方案已变化"):
            self.save()
        self.store.record_message("assistant", "Additional explanation")
        with self.assertRaisesRegex(ValueError, "方案已变化"):
            self.followup.save_product(SPEC, revision=1, design_revision=state["revision"])
        self.assertEqual(before, self.followup._path("product.json").read_bytes())

    def test_hardware_change_makes_candidate_stale_without_rewriting_it(self):
        self.ready()
        self.save()
        before = self.followup._path("product.json").read_bytes()
        self.store.propose_hardware("board-esp32-c3-devkitm-1", [], "Changed")
        result = self.followup.overview()
        self.assertEqual(result["product"]["state"], "stale")
        self.assertFalse(result["can_save_product"])
        self.assertEqual(before, self.followup._path("product.json").read_bytes())

    def test_catalog_change_invalidates_candidate(self):
        self.ready()
        self.save()
        path = self.root / "configs/hardware_catalog.json"
        path.write_bytes(path.read_bytes() + b'\n')
        self.assertEqual(self.followup.product()["state"], "stale")

    def test_invalid_specs_cannot_create_candidates(self):
        self.ready()
        for change in [{"input_voltage_V": float("nan")}, {"target_current_A": True},
                       {"board_width_mm": -1}, {"mode": "chip"}, {"interfaces": " "},
                       {"notes": "x" * 4001}, {"passed": True}]:
            with self.subTest(change=list(change)):
                with self.assertRaises(ValueError):
                    self.save({**SPEC, **change})
        self.assertFalse(self.followup.directory.exists())

    def test_wrong_board_cannot_select_s3_module_reference(self):
        self.ready("board-esp32-c3-devkitm-1")
        with self.assertRaisesRegex(ValueError, "不适用"):
            self.save({**SPEC, "mode": "module", "reference_id": "s3-module-button-led-v1"})

    def test_other_project_cannot_import_or_display_button_led_evidence(self):
        self.ready()
        with self.assertRaisesRegex(ValueError, "仅支持"):
            self.followup.import_existing_s3(design_revision=self.store.load()["revision"])
        self.followup._write("evidence.json", {"project": "test", "revision": 1, "adapter": "existing_s3_v1",
                                               "layers": {"pcb_checks": {"state": "passed"}}})
        overview = self.followup.overview()
        self.assertFalse(overview["can_import_existing_s3"])
        self.assertTrue(all(layer["state"] != "passed" for layer in overview["layers"].values()))

    def test_unknown_evidence_adapter_cannot_supply_pass_flags(self):
        self.ready()
        self.followup._write("evidence.json", {"project": "test", "revision": 1, "adapter": "made_up",
                                               "layers": {"physical_board": {"state": "passed"}}})
        self.assertEqual(self.followup.overview()["layers"]["physical_board"]["state"], "not_executed")

    def test_evidence_for_another_project_is_rejected(self):
        self.followup._write("evidence.json", {"project": "button_led"})
        with self.assertRaisesRegex(ValueError, "不属于"):
            self.followup.overview()

    def test_inspection_creates_no_followup_or_firmware_files(self):
        self.ready()
        before = {p.relative_to(self.root): p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        self.followup.overview()
        after = {p.relative_to(self.root): p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        self.assertEqual(before, after)

    def test_generic_build_cache_is_checked_and_source_edit_invalidates_it(self):
        from claw2.firmware import Firmware
        from claw2.projects import ProjectFiles
        self.ready()
        self.store.apply()
        project = self.store.project_dir
        wokwi = tomllib.loads((project / 'wokwi.toml').read_text(encoding='utf-8'))['wokwi']
        for key in ('firmware', 'elf'):
            path = project / wokwi[key]
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b'Synthetic compiler output; no real build')
        firmware = Firmware(ProjectFiles(project, self.root / 'synthetic-run'), lambda *a, **kw: None)
        with patch.object(Firmware, 'toolchain_signature', return_value={'synthetic': True}):
            firmware.built = {'sources': firmware.files.fingerprint(), 'artifacts': firmware.artifact_hashes()}
            firmware.save_build()
            current = self.followup.overview()
            self.assertEqual(current['layers']['firmware_build']['state'], 'passed')
            self.assertEqual(current['layers']['firmware_behavior']['state'], 'not_executed')
            self.assertFalse(current['whole_board_verified'])
            main = project / 'main/main.c'
            main.write_bytes(main.read_bytes() + b'\n// changed')
            stale = self.followup.overview()
            self.assertEqual(stale['layers']['firmware_build']['state'], 'stale')

    def test_stdio_routes_candidate_and_overview_without_running_firmware(self):
        from claw2 import server
        state = self.ready()
        messages = [{"command": "design", "project": "test", "id": "read"},
                    {"command": "save_product", "project": "test", "id": "save", "revision": 0,
                     "design_revision": state["revision"], "spec": SPEC},
                    {"command": "save_product", "project": "test", "id": "stale", "revision": 0,
                     "design_revision": state["revision"], "spec": SPEC}]
        events = []
        stream = io.StringIO(''.join(json.dumps(m) + '\n' for m in messages))
        with patch('claw2.followup.ROOT', self.root), patch.object(server, 'send', events.append), \
             patch.object(server, 'list_projects', return_value=['test']), patch.object(server.sys, 'stdin', stream), \
             patch.object(server, 'run_task') as run, patch.object(server, 'run_build_task') as build:
            asyncio.run(server.serve())
        saved = [e for e in events if e.get('id') == 'save' and e['event'] == 'followup_state']
        self.assertEqual(saved[0]['product']['revision'], 1)
        self.assertEqual(saved[0]['operation'], 'save_product')
        self.assertTrue(any(e['event'] == 'error' and e.get('id') == 'stale' for e in events))
        run.assert_not_called()
        build.assert_not_called()
