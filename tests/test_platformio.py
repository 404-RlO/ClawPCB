"""Compiler integration regressions with explicit synthetic artifacts, not simulator evidence."""
import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, patch
from types import SimpleNamespace

from claw2.catalog import catalog
from claw2.firmware import Firmware
from claw2.platformio import PROFILES, profile, outputs, board_attributes, project_configuration, LIBRARIES, validate_libraries
from claw2.projects import ProjectFiles
from support import project_context


class PlatformIOTests(unittest.TestCase):
    def test_every_catalog_board_has_a_build_profile_and_concrete_pins(self):
        boards = [i for i in catalog()["items"] if i["kind"] == "board"]
        self.assertEqual({i["id"] for i in boards}, set(PROFILES))
        for board in boards:
            with self.subTest(board=board["id"]):
                self.assertEqual(board["build_backend"], "platformio")
                self.assertEqual(board["build"], profile(board["id"]))
                self.assertTrue(board["pins"])
                if board["id"] == "wokwi-pi-pico":
                    self.assertTrue({"GP0", "GP22", "GND.1", "GND.8"}.issubset(board["pins"]))

    def test_confirmations_and_locked_configuration_for_all_families(self):
        for board in PROFILES:
            with self.subTest(board=board), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary).resolve()
                project = root / "workspace/test"
                project.mkdir(parents=True)
                with project_context(root, project) as store:
                    state = store.propose_hardware(board, [], "Synthetic fixture")
                    self.assertFalse((project / "platformio.ini").exists())
                    store.confirm_hardware(state["revision"])
                    state = store.propose_wiring([], "Compiler-only fixture")
                    with self.assertRaises(ValueError):
                        store.apply()
                    store.confirm_wiring(state["revision"])
                    store.apply()
                    expected = profile(board)
                    diagram = json.loads((project/"diagram.json").read_text("utf-8"))
                    self.assertEqual(diagram["parts"][0]["attrs"],board_attributes(expected))
                    self.assertEqual((project / "platformio.ini").read_text(), project_configuration(expected))
                    source = "main/main.c" if expected["framework"] == "espidf" else "src/main.cpp"
                    self.assertTrue((project / source).exists())
                    store.assert_contract()
                    with self.assertRaises(ValueError):
                        store.validate_source("platformio.ini", "[env:claw]\nboard=other\n")
                    (project / "platformio.ini").write_text("changed", "utf-8")
                    with self.assertRaisesRegex(ValueError, "文件变化"):
                        store.assert_contract()

    def test_legacy_migration_preserves_source_confirmations_and_old_configuration(self):
        from claw2.build_profile import LEGACY_PROJECT
        from support import approved_design
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            with approved_design(root, root) as store:
                state = store.apply()
                source = root / "main/main.c"
                source.write_text("// existing firmware\n", "utf-8")
                cmake = root / "CMakeLists.txt"
                cmake.write_text(LEGACY_PROJECT, "utf-8")
                state["applied"].pop("build_backend")
                state["applied"]["hashes"]["CMakeLists.txt"] = hashlib.sha256(cmake.read_bytes()).hexdigest()
                store.save(state, "synthetic_legacy_state")
                migrated = store.apply()
                self.assertTrue(migrated["hardware_confirmed"] and migrated["wiring_confirmed"])
                self.assertEqual(source.read_text(), "// existing firmware\n")
                self.assertTrue(list(store.directory.glob("before-apply/*/CMakeLists.txt")))
                store.assert_contract()

    def test_library_file_cannot_override_board_or_run_build_scripts(self):
        validate_libraries(LIBRARIES)
        validate_libraries("[env:claw]\nlib_deps=\n  adafruit/DHT sensor library@1.4.6\n")
        for content in ("[env:claw]\nlib_deps=\nboard=uno\n", "[platformio]\nextra_configs=outside.ini\n",
                        "[env:claw]\nlib_deps=https://example.com/code.zip\n", "[env:claw]\nlib_deps=owner/name@*\n"):
            with self.subTest(content=content), self.assertRaises(ValueError):
                validate_libraries(content)

    def test_trusted_build_hook_upgrade_keeps_plan_and_confirmations(self):
        from support import approved_design
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            with approved_design(root, root) as store:
                original = store.apply()
                old = (root / "claw_platformio.py").read_text("utf-8")
                with patch("claw2.design.esp_hook", return_value=old + "\n# trusted package update\n"):
                    updated = store.apply()
                self.assertEqual(original["applied"]["plan_hash"], updated["applied"]["plan_hash"])
                self.assertTrue(updated["hardware_confirmed"] and updated["wiring_confirmed"])
                self.assertIn("trusted package update", (root / "claw_platformio.py").read_text())
                store.assert_contract()

    def test_esp_merge_uses_native_platformio_esptool_and_all_flash_images(self):
        from claw2.platformio import esp_hook
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            executable = root / ("esptool.exe" if os.name == "nt" else "esptool")
            executable.write_bytes(b"native tool fixture")
            actions = []
            values = {"$PYTHONEXE":"python", "$BUILD_DIR":str(root / "build"), "$ESP32_APP_OFFSET":"0x10000"}
            env = SimpleNamespace(
                BoardConfig=lambda: {"build.mcu":"esp32", "build.flash_mode":"dio", "upload.flash_size":"4MB"},
                PioPlatform=lambda: SimpleNamespace(get_package_dir=lambda name:str(root)),
                subst=lambda value:values.get(value,value),
                get=lambda key,default: [("0x1000","bootloader.bin"),("0x8000","partitions.bin")],
                AddPostAction=lambda target,callback:actions.append(callback))
            namespace = {"Import":lambda name:None,"env":env}
            exec(compile(esp_hook(), "trusted_hook", "exec"),namespace)
            with patch("subprocess.run") as process:
                actions[0]([], [root / "firmware.bin"], env)
            command = process.call_args.args[0]
            self.assertEqual(command[0],str(executable))
            self.assertIn("merge-bin",command)
            for expected in ("0x1000","bootloader.bin","0x8000","partitions.bin","0x10000",str(root/"firmware.bin")):
                self.assertIn(expected,command)

    def test_switch_to_arduino_preserves_but_does_not_validate_inactive_idf_source(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            project = root / "workspace/test"
            (project / "main").mkdir(parents=True)
            old = project / "main/main.c"
            old.write_text("#define LED_GPIO 4\n", "utf-8")
            with project_context(root, project) as store:
                state = store.propose_hardware("wokwi-arduino-uno", [], "Compiler-only fixture")
                store.confirm_hardware(state["revision"])
                state = store.propose_wiring([], "No peripherals")
                store.confirm_wiring(state["revision"])
                store.apply()
                store.validate_sources()
                self.assertEqual(old.read_text(), "#define LED_GPIO 4\n")
                (project / "src/main.cpp").write_text("#define LED_GPIO 9\n", "utf-8")
                with self.assertRaisesRegex(ValueError, "未确认GPIO"):
                    store.validate_sources()

    def test_platformio_cache_and_generic_preview_reject_tampered_outputs_and_dependencies(self):
        for board in ("wokwi-arduino-uno", "wokwi-pi-pico", "board-stm32-bluepill", "board-esp32-c3-devkitm-1"):
            with self.subTest(board=board), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary).resolve()
                build = profile(board)
                (root / "hardware.json").write_text(json.dumps({"board": board, "build": build}), "utf-8")
                # No design state: only test artifact/hash assembly, not production confirmation gates.
                (root / "hardware.json").unlink()
                artifacts = outputs(build)
                (root / "wokwi.toml").write_text('[wokwi]\nfirmware="' + artifacts["firmware"] + '"\nelf="' + artifacts["elf"] + '"\n', "utf-8")
                (root / "diagram.json").write_text("{}", "utf-8")
                (root / "platformio.ini").write_text(project_configuration(build), "utf-8")
                for name in artifacts.values():
                    path = root / name
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(b"synthetic-compiler-output")
                files = ProjectFiles(root, root / "run")
                with patch("claw2.firmware.ROOT", root):
                    firmware = Firmware(files, lambda *a, **k: None)
                    firmware.profile = build
                    firmware.target = build["target"]
                    firmware.built = {"sources": files.fingerprint(), "artifacts": firmware.artifact_hashes()}
                    firmware.save_build()
                    firmware.restore_build()
                    request = json.loads(Path(firmware.prepare_preview()).read_text())
                    self.assertEqual(request["version"], 2)
                    self.assertEqual(request["outputs"]["firmware"], artifacts["firmware"])
                    path = root / artifacts["firmware"]
                    path.write_bytes(b"changed")
                    with self.assertRaises(ValueError):
                        firmware.restore_build()
                    path.write_bytes(b"synthetic-compiler-output")
                    firmware.restore_build()
                    dependency = root / ".pio/libdeps/claw/example/src/driver.cpp"
                    dependency.parent.mkdir(parents=True)
                    dependency.write_text("edited dependency", "utf-8")
                    with self.assertRaisesRegex(ValueError, "编译依赖或配置已变化"):
                        firmware.prepare_preview()
                    with self.assertRaises(ValueError):
                        firmware.restore_build()


class PlatformIOAsyncTests(unittest.IsolatedAsyncioTestCase):
    async def test_timeout_reports_failure_without_a_success_cache(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            build = profile("wokwi-arduino-uno")
            (root/"hardware.json").write_text(json.dumps({"board":"wokwi-arduino-uno"}),"utf-8")
            (root/"platformio.ini").write_text(project_configuration(build),"utf-8")
            (root/"claw-libraries.ini").write_text(LIBRARIES,"utf-8")
            events = []
            with patch("claw2.firmware.ROOT",root):
                firmware = Firmware(ProjectFiles(root,root/"run"),lambda kind,**data:events.append((kind,data)))
                with patch.object(firmware,"prepare_environment",new_callable=AsyncMock,return_value={}), patch(
                    "claw2.firmware.run_process",new_callable=AsyncMock,side_effect=TimeoutError):
                    with self.assertRaisesRegex(TimeoutError,"子进程已终止"):
                        await firmware.build()
                self.assertIsNone(firmware.built)
                self.assertTrue(firmware.last_result["timed_out"])
                self.assertFalse(firmware.cache_path.exists())
                self.assertEqual(events[-1][0],"build_end")

    async def test_unsupported_or_modified_config_never_starts_compiler(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            (root / "hardware.json").write_text(json.dumps({"board": "unknown-board"}))
            with self.assertRaises(ValueError):
                Firmware(ProjectFiles(root, root / "run"), lambda *a, **k: None)
            (root / "hardware.json").write_text(json.dumps({"board": "wokwi-arduino-uno"}))
            (root / "platformio.ini").write_text("[env:claw]\nboard=other\n")
            firmware = Firmware(ProjectFiles(root, root / "run"), lambda *a, **k: None)
            with patch("claw2.firmware.run_process", new_callable=AsyncMock) as process, self.assertRaises(ValueError):
                await firmware.build()
            process.assert_not_called()


if __name__ == "__main__":
    unittest.main()
