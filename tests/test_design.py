import base64
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, AsyncMock

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.outputs import ChatResult, ChatGeneration
from claw2.agent import run_task, run_build_task
from claw2.catalog import import_device, validate_chip, device
from claw2.projects import ProjectFiles, create_project
from claw2.specialists import discuss
from claw2.firmware import Firmware
from claw2.platformio import profile, project_configuration, LIBRARIES
from support import project_context, BOARD


PARTS = [{"id": "led", "type": "wokwi-led", "attrs": {"color": "green"}},
         {"id": "r", "type": "wokwi-resistor", "attrs": {"value": "220"}}]
WIRES = [{"from": "mcu:4", "to": "r:1", "purpose": "GPIO输出经限流电阻"},
         {"from": "r:2", "to": "led:A", "purpose": "阳极"},
         {"from": "led:C", "to": "mcu:GND.1", "purpose": "共地"}]


class DesignTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name).resolve()
        self.project = self.root / "workspace/test"
        self.project.mkdir(parents=True)
        self.context = project_context(self.root, self.project)
        self.store = self.context.__enter__()
        self.store.record_message("user", "LED blink")

    def tearDown(self):
        self.context.__exit__(None, None, None)
        self.temp.cleanup()

    def ready(self, board=BOARD, parts=None, wires=None):
        state = self.store.propose_hardware(board, PARTS if parts is None else parts, "Proposal")
        self.store.confirm_hardware(state["revision"])
        state = self.store.propose_wiring(WIRES if wires is None else wires, "Wiring")
        return self.store.confirm_wiring(state["revision"])

    def test_two_confirmations_required_and_no_early_code(self):
        with self.assertRaises(ValueError):
            self.store.require_ready()
        with self.assertRaises(ValueError):
            self.store.propose_wiring(WIRES, "too early")
        state = self.store.propose_hardware(BOARD, PARTS, "pending")
        self.assertFalse((self.project / "main/main.c").exists())
        with self.assertRaises(ValueError):
            self.store.confirm_wiring(state["revision"])
        self.store.confirm_hardware(state["revision"])
        state = self.store.propose_wiring(WIRES, "pending")
        with self.assertRaises(ValueError):
            self.store.apply()
        self.store.confirm_wiring(state["revision"])
        self.store.apply()
        self.assertTrue((self.project / "main/main.c").exists())

    def test_stale_confirmation_rejected(self):
        first = self.store.propose_hardware(BOARD, PARTS, "one")
        self.store.propose_hardware(BOARD, PARTS, "two")
        with self.assertRaisesRegex(ValueError, "方案已变化"):
            self.store.confirm_hardware(first["revision"])

    def test_unknown_wokwi_attribute_is_rejected(self):
        parts = [{"id": "r", "type": "wokwi-resistor", "attrs": {"resistance": "220"}}]
        with self.assertRaisesRegex(ValueError, "属性"):
            self.store.propose_hardware(BOARD, parts, "wrong attribute")

    def test_hardware_change_revokes_both_confirmations(self):
        self.ready()
        state = self.store.propose_hardware("board-esp32-c3-devkitm-1", PARTS, "switch")
        self.assertFalse(state["hardware_confirmed"])
        self.assertFalse(state["wiring_confirmed"])
        with self.assertRaises(ValueError):
            self.store.require_ready()

    def test_bad_pin_duplicate_and_power_short_rejected(self):
        state = self.store.propose_hardware(BOARD, PARTS, "one")
        self.store.confirm_hardware(state["revision"])
        with self.assertRaisesRegex(ValueError, "未定义"):
            self.store.propose_wiring([{**WIRES[0], "from": "mcu:999"}, *WIRES[1:]], "bad")
        with self.assertRaisesRegex(ValueError, "重复"):
            self.store.propose_wiring(WIRES + [WIRES[0]], "duplicate")
        state = self.store.propose_hardware(BOARD, [], "rails")
        self.store.confirm_hardware(state["revision"])
        with self.assertRaisesRegex(ValueError, "短接"):
            self.store.propose_wiring([{"from": "mcu:3V3.1", "to": "mcu:GND.1"}], "short")

    def test_c3_manifest_and_contract_guard(self):
        self.ready(board="board-esp32-c3-devkitm-1")
        self.store.apply()
        manifest = json.loads((self.project / "hardware.json").read_text())
        self.assertEqual(manifest["target"], "esp32c3")
        files = ProjectFiles(self.project, self.root / "run", write_policy=self.store.validate_source)
        with self.assertRaisesRegex(ValueError, "不能由代码Agent修改"):
            files.write("diagram.json", "{}", files.read("diagram.json")["sha256"])
        with self.assertRaisesRegex(ValueError, "未确认GPIO"):
            files.write("main/main.c", "void app_main(void){gpio_set_level(GPIO_NUM_18,1);}", files.read("main/main.c")["sha256"])
        self.store.validate_source("main/main.c", "void app_main(void){gpio_set_level(GPIO_NUM_4,1);}")
        (self.project / "diagram.json").write_text("{}")
        with self.assertRaisesRegex(ValueError, "已确认"):
            self.store.assert_contract()

    def test_json_only_is_not_simulatable(self):
        definition = {"name": "Test sensor", "author": "test", "pins": ["VCC", "GND", "OUT"]}
        part = import_device("test", "sensor", definition)
        self.assertEqual(part["simulator"], "json_only")
        parts = [{"id": "sensor", "type": "chip-sensor", "attrs": {}}]
        wires = [{"from": "mcu:3V3.1", "to": "sensor:VCC"}, {"from": "mcu:GND.1", "to": "sensor:GND"}, {"from": "mcu:4", "to": "sensor:OUT"}]
        self.ready(parts=parts, wires=wires)
        self.store.apply()
        self.assertTrue(self.store.preview_blockers())
        self.assertTrue((self.project / "chips/sensor.chip.json").exists())
        self.assertNotIn("[[chip]]", (self.project / "wokwi.toml").read_text())

    def test_invalid_chip_schema_and_binary(self):
        with self.assertRaises(ValueError):
            validate_chip({"name": "bad", "pins": ["VCC", "VCC"]})
        with self.assertRaises(ValueError):
            validate_chip({"name": "bad", "pins": ["A"], "controls": [{"type": "switch"}]})
        with self.assertRaises(ValueError):
            import_device("test", "../outside", {"name": "bad", "pins": ["A"]})
        with self.assertRaises(ValueError):
            import_device("test", "bad", {"name": "bad", "pins": ["A"]}, base64.b64encode(b"not wasm").decode())

    def test_new_project_does_not_copy_fixed_board_template(self):
        workspace = self.root / "new-workspace"
        with patch("claw2.projects.WORKSPACE", workspace):
            result = create_project("fresh")
        self.assertEqual(list(Path(result["path"]).iterdir()), [])


class ProposalModel(BaseChatModel):
    mode: str = "hardware"
    @property
    def _llm_type(self):
        return "synthetic-proposal"
    def bind_tools(self, tools, **kwargs):
        names = {tool.name for tool in tools}
        assert "write_file" not in names and "build_firmware" not in names
        assert "confirm_hardware" not in names and "confirm_wiring" not in names
        return self
    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        if isinstance(messages[-1], ToolMessage):
            result = AIMessage(content="请核对并点击确认；JSON草稿无行为模型。")
        else:
            name = "save_device_json" if self.mode == "device" else "propose_hardware"
            args = {"chip_id": "demo", "definition": {"name": "Demo", "author": "test", "pins": ["VCC", "GND", "OUT"]}} if self.mode == "device" else {"board_id": BOARD, "parts": PARTS, "explanation": "待确认"}
            result = AIMessage(content="", tool_calls=[{"id": "proposal", "name": name, "args": args}])
        result.usage_metadata = {"input_tokens": 10, "output_tokens": 5, "total_tokens": 15}
        return ChatResult(generations=[ChatGeneration(message=result)])


class SpecialistTests(unittest.IsolatedAsyncioTestCase):
    async def test_json_only_custom_device_never_dispatches_preview(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            project = root / "project"
            project.mkdir()
            with project_context(root, project) as store:
                import_device("test", "sensor", {"name": "Sensor", "pins": ["VCC", "GND", "OUT"]})
                store.record_message("user", "Read sensor")
                state = store.propose_hardware(BOARD, [{"id": "sensor", "type": "chip-sensor", "attrs": {}}], "draft")
                store.confirm_hardware(state["revision"])
                state = store.propose_wiring([{"from": "mcu:3V3.1", "to": "sensor:VCC"},
                    {"from": "mcu:GND.1", "to": "sensor:GND"}, {"from": "mcu:4", "to": "sensor:OUT"}], "pins")
                store.confirm_wiring(state["revision"])
                with patch("claw2.agent.Firmware.build", new_callable=AsyncMock, return_value={"exit_code": 0}), patch(
                    "claw2.agent.Firmware.prepare_preview") as preview:
                    report = await run_build_task("test", preview=True)
                self.assertEqual(report["status"], "completed")
                self.assertTrue(report["preview_blocked"])
                preview.assert_not_called()

    async def test_target_switch_preserves_old_build_and_limits_parallelism(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            project = root / "workspace/test"
            (project / "build").mkdir(parents=True)
            (project / "build/old.bin").write_bytes(b"preserve")
            (project / "hardware.json").write_text('{"board":"board-esp32-c3-devkitm-1","target":"esp32c3"}')
            (project / "platformio.ini").write_text(project_configuration(profile("board-esp32-c3-devkitm-1")), "utf-8")
            (project / "claw-libraries.ini").write_text(LIBRARIES, "utf-8")
            (project / "sdkconfig").write_text('CONFIG_IDF_TARGET="esp32s3"\n')
            firmware = Firmware(ProjectFiles(project, root / "run"), lambda *a, **k: None)
            with patch("claw2.firmware.ROOT", root), patch.object(firmware, "prepare_environment", new_callable=AsyncMock, return_value={}), patch(
                "claw2.firmware.run_process", new_callable=AsyncMock, return_value={"exit_code": 1, "tail": []}
            ) as process:
                await firmware.build()
            args = process.await_args.args[0]
            self.assertEqual(args[1:4], ["-m", "platformio", "run"])
            self.assertEqual(args[-4:], ["--environment", "claw", "--jobs", "4"])
            self.assertEqual(firmware.target, "esp32c3")
            saved = list((root / ".local/build-archives/test").glob("*/build/old.bin"))
            self.assertEqual(len(saved), 1)
            self.assertEqual(saved[0].read_bytes(), b"preserve")

    async def test_hardware_agent_stops_for_user_without_source(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            project = root / "project"
            project.mkdir()
            with project_context(root, project) as store:
                report = await discuss("test", "LED blink", model=ProposalModel())
                state = store.load()
                self.assertEqual(report["status"], "completed")
                self.assertEqual(state["phase"], "hardware")
                self.assertFalse(state["hardware_confirmed"])
                self.assertFalse((project / "main/main.c").exists())
                with patch("claw2.agent.load_deepseek_api_key") as credential:
                    with self.assertRaisesRegex(ValueError, "先与模型沟通"):
                        await run_task("test", "LED blink", build=False)
                    credential.assert_not_called()

    async def test_independent_device_agent_saves_only_json(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            project = root / "project"
            project.mkdir()
            with project_context(root, project) as store:
                report = await discuss("test", "假想器件：VCC GND OUT", specialist="device", model=ProposalModel(mode="device"))
                self.assertEqual(report["status"], "completed")
                self.assertEqual(device("test", "chip-demo")["simulator"], "json_only")
                self.assertEqual(store.load()["requirement"], "")
                self.assertFalse((project / "main/main.c").exists())


if __name__ == "__main__":
    unittest.main()
