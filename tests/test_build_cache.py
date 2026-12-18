"""Compilation-input reuse and build-profile migration regressions."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from claw2.build_profile import bootstrap_requirements, LEGACY_PROJECT, MINIMAL_PROJECT, DEFAULT_MAIN
from claw2.firmware import Firmware
from claw2.projects import ProjectFiles
from support import approved_design


class BuildCacheTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name).resolve()
        self.project = self.root / 'workspace/test'
        (self.project / 'build').mkdir(parents=True)
        for name, content in {'main.c': 'original', 'CMakeLists.txt': MINIMAL_PROJECT,
                              'sdkconfig': 'CONFIG_TEST=y', 'diagram.json': '{}',
                              'wokwi.toml': '[wokwi]\nfirmware="build/flasher_args.json"\nelf="build/app.elf"',
                              'build/flasher_args.json': '{"flash_files":{"0x0":"app.bin"}}',
                              'build/app.elf': 'elf', 'build/app.bin': 'binary'}.items():
            (self.project / name).write_text(content, 'utf-8')
        self.patcher = patch('claw2.firmware.ROOT', self.root)
        self.patcher.start()
        self.events = []
        self.files = ProjectFiles(self.project, self.root / 'run')
        self.firmware = Firmware(self.files, lambda kind, **data: self.events.append(kind))
        self.firmware.built = {'sources': self.files.fingerprint(), 'artifacts': self.firmware.artifact_hashes()}
        self.firmware.save_build()  # Synthetic compiler output; not a real build.

    def tearDown(self):
        self.patcher.stop()
        self.temporary.cleanup()

    def test_fresh_process_reuses_firmware_without_compiler(self):
        firmware = Firmware(self.files, lambda *args, **kw: None)
        with patch('claw2.firmware.run_process') as compiler:
            firmware.restore_build()
            request = Path(firmware.prepare_preview())
        self.assertTrue(request.is_file())
        compiler.assert_not_called()

    def test_layout_change_reuses_binary_with_fresh_simulator_hashes(self):
        (self.project / 'diagram.json').write_text('{"version":1}', 'utf-8')
        self.firmware.restore_build()
        request = Path(self.firmware.prepare_preview())
        hashes = json.loads(request.read_text())['hashes']
        self.assertEqual(hashes['diagram.json'], hashlib.sha256(b'{"version":1}').hexdigest())
        self.assertEqual(hashes['build/app.bin'], hashlib.sha256(b'binary').hexdigest())

    def test_input_and_artifact_changes_reject_reuse(self):
        for name in ('main.c', 'CMakeLists.txt', 'sdkconfig', 'build/app.bin'):
            with self.subTest(name=name):
                path = self.project / name
                before = path.read_bytes()
                path.write_bytes(before + b'changed')
                with self.assertRaisesRegex(ValueError, '先点击仅编译'):
                    self.firmware.restore_build()
                path.write_bytes(before)

    def test_managed_dependency_and_toolchain_changes_reject_reuse(self):
        dependency = self.project / 'managed_components/example'
        dependency.mkdir(parents=True)
        (dependency / 'driver.c').write_text('new', 'utf-8')
        with self.assertRaises(ValueError):
            self.firmware.restore_build()
        (dependency / 'driver.c').unlink()
        with patch.object(self.firmware, 'toolchain_signature', return_value={'version': 'changed'}):
            with self.assertRaises(ValueError):
                self.firmware.restore_build()


class BuildProfileTests(unittest.TestCase):
    def test_existing_managed_profile_migrates_with_backup_and_contract(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            with approved_design(root, root) as store:
                state = store.apply()
                cmake = root / 'CMakeLists.txt'
                cmake.write_text(LEGACY_PROJECT, 'utf-8')
                state['applied'].pop('build_backend', None)
                state['applied']['hashes']['CMakeLists.txt'] = hashlib.sha256(cmake.read_bytes()).hexdigest()
                store.save(state, 'legacy_test_fixture')
                store.apply()
                self.assertEqual(cmake.read_text(), MINIMAL_PROJECT)
                self.assertTrue(list(store.directory.glob('before-apply/*/CMakeLists.txt')))
                store.assert_contract()
                before = cmake.stat().st_mtime_ns
                store.apply()
                self.assertEqual(cmake.stat().st_mtime_ns, before)

    def test_reconfirm_layout_does_not_touch_unchanged_compile_files(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            with approved_design(root, root) as store:
                store.apply()
                before = (root / 'CMakeLists.txt').stat().st_mtime_ns
                state = store.propose_wiring([], 'Layout review')
                store.confirm_wiring(state['revision'])
                store.apply()
                self.assertEqual((root / 'CMakeLists.txt').stat().st_mtime_ns, before)

    def test_bootstrap_declares_only_found_headers_and_preserves_custom_cmake(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            (root / 'main').mkdir()
            (root / 'main/main.c').write_text('#include "driver/gpio.h"', 'utf-8')
            cmake = root / 'main/CMakeLists.txt'
            cmake.write_text(DEFAULT_MAIN, 'utf-8')
            header = root / 'idf/components/esp_driver_gpio/include/driver/gpio.h'
            header.parent.mkdir(parents=True)
            header.write_text('// official fixture', 'utf-8')
            result = bootstrap_requirements(root, root / 'idf')
            self.assertIn('PRIV_REQUIRES esp_driver_gpio', result)
            cmake.write_text('idf_component_register(SRCS "custom.c" PRIV_REQUIRES driver)', 'utf-8')
            self.assertIsNone(bootstrap_requirements(root, root / 'idf'))


if __name__ == '__main__':
    unittest.main()
