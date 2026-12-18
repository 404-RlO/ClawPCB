import asyncio
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch, AsyncMock

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from claw2.agent import run_task, run_build_task
from claw2.firmware import Firmware
from claw2.model import ThinkingDeepSeek
from claw2.processes import child_environment, run_process, stop_tree
from claw2.projects import ProjectFiles
from support import approved_design


class ToolModel(BaseChatModel):
    """Deterministic tool loop for testing the real LangChain graph, no API."""
    @property
    def _llm_type(self):
        return "test-tool-model"

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        last = messages[-1]
        usage = {"input_tokens": 10, "output_tokens": 3, "total_tokens": 13}
        if not isinstance(last, ToolMessage):
            message = AIMessage(content="", tool_calls=[{"name": "read_file", "args": {"path": "main.c"}, "id": "read"}],
                                usage_metadata=usage)
        elif last.name == "read_file":
            source = json.loads(last.content)
            message = AIMessage(content="", tool_calls=[{"name": "write_file", "args": {
                "path": "main.c", "content": source["content"] + "// tested\n", "expected_sha256": source["sha256"]}, "id": "write"}],
                                usage_metadata=usage)
        else:
            message = AIMessage(content="已修改，未编译", usage_metadata=usage)
        return ChatResult(generations=[ChatGeneration(message=message)])


class FileTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.base = Path(self.temporary.name).resolve()
        self.project = self.base / "project"
        self.project.mkdir()
        self.files = ProjectFiles(self.project, self.base / "run")
        (self.project / "main.c").write_text("initial", "utf-8")

    def tearDown(self):
        self.temporary.cleanup()

    def test_path_boundaries(self):
        for path in ["../other.c", str(self.base / "outside.c"), "C:/outside.c", ".env", "build/a.json",
                     "secrets/key.json", "main.c:stream", "main\\x.c", "script.ps1"]:
            with self.subTest(path=path), self.assertRaises(ValueError):
                self.files.path(path)

    def test_conflict_detection_and_backup(self):
        digest = self.files.read("main.c")["sha256"]
        self.files.write("main.c", "updated", digest)
        with self.assertRaises(ValueError):
            self.files.write("main.c", "overwritten", digest)
        self.assertEqual((self.base / "run/before/main.c").read_text(), "initial")
        self.assertEqual((self.project / "main.c").read_text(), "updated")

    def test_reject_secret_write(self):
        with self.assertRaises(ValueError):
            self.files.write("main.c", "sk-" + "x" * 24, self.files.read("main.c")["sha256"])

    def test_new_file_marker_survives_second_write(self):
        self.files.write("new.c", "first", "new")
        self.files.write("new.c", "second", self.files.read("new.c")["sha256"])
        self.assertTrue((self.base / "run/before/new.c.new-file").exists())
        self.assertFalse((self.base / "run/before/new.c").exists())

    def test_link_escape(self):
        outside = self.base / "outside"
        outside.mkdir()
        try:
            (self.project / "linked").symlink_to(outside, target_is_directory=True)
        except OSError:
            self.skipTest("当前Windows用户无创建符号链接权限")
        with self.assertRaises(ValueError):
            self.files.path("linked/main.c")


class ModelTests(unittest.TestCase):
    def test_reasoning_roundtrip_and_configuration(self):
        model = ThinkingDeepSeek(model="deepseek-v4-pro", api_key="sk-test", max_retries=0,
                                 reasoning_effort="high", extra_body={"thinking": {"type": "enabled"}})
        message = AIMessage(content="", additional_kwargs={"reasoning_content": "synthetic reasoning"},
                            tool_calls=[{"name": "read_file", "args": {"path": "main.c"}, "id": "t1"}])
        payload = model._get_request_payload([HumanMessage(content="read"), message, ToolMessage(content="ok", tool_call_id="t1")])
        self.assertEqual(payload["messages"][1]["reasoning_content"], "synthetic reasoning")
        self.assertEqual(payload["reasoning_effort"], "high")
        self.assertEqual(payload["extra_body"]["thinking"]["type"], "enabled")
        self.assertEqual(model.max_retries, 0)
        self.assertNotIn("max_tokens", payload)
        self.assertNotIn("max_completion_tokens", payload)

    def test_missing_reasoning_fails_closed(self):
        model = ThinkingDeepSeek(model="deepseek-v4-pro", api_key="sk-test")
        with self.assertRaises(RuntimeError):
            model._get_request_payload([AIMessage(content="", tool_calls=[{"name": "read_file", "args": {}, "id": "t1"}])])

    def test_zero_reasoning_tool_turn_returns_empty_field(self):
        model = ThinkingDeepSeek(model="deepseek-v4-pro", api_key="sk-test")
        message = AIMessage(content="", tool_calls=[{"name": "read_file", "args": {}, "id": "t1"}],
                            usage_metadata={"input_tokens": 10, "output_tokens": 4, "total_tokens": 14,
                                            "output_token_details": {"reasoning": 0}})
        self.assertEqual(model._get_request_payload([message])["messages"][0]["reasoning_content"], "")

    def test_child_environment_strips_credentials(self):
        with patch.dict(os.environ, {"DEEPSEEK_API_KEY": "do-not-inherit", "LANGSMITH_API_KEY": "private"}):
            self.assertNotIn("DEEPSEEK_API_KEY", child_environment())
            self.assertNotIn("LANGSMITH_API_KEY", child_environment())


class AsyncTests(unittest.IsolatedAsyncioTestCase):
    async def test_build_only_emits_finished_without_model(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            events = []
            with approved_design(root, root), patch(
                "claw2.agent.Firmware.build", new_callable=AsyncMock, return_value={"exit_code": 0, "tail": [], "seconds": 0.1}
            ), patch("claw2.agent.load_deepseek_api_key") as credential:
                report = await run_build_task("test", preview=False, sink=events.append)
            self.assertEqual(report["status"], "completed")
            self.assertEqual(events[-1]["event"], "finished")
            self.assertEqual(events[-1]["task_type"], "build")
            self.assertEqual(report["model_calls"], 0)
            credential.assert_not_called()

    async def test_build_environment_does_not_inherit_other_ide_environments(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            firmware = Firmware(ProjectFiles(root, root / "run"), lambda *a, **k: None)
            polluted = {"MSYSTEM": "polluted", "PYTHONHOME": "wrong", "PYTHONPATH": "wrong", "VIRTUAL_ENV": "wrong",
                        "IDF_PATH": "wrong", "VSCODE_TEST": "wrong", "PATH": "C:/claw2-unwanted-path"}
            with patch.dict(os.environ, polluted), patch("claw2.firmware.run_process", new_callable=AsyncMock,
                    return_value={"exit_code": 0, "tail": ["PlatformIO Core, version 6.2.0"]}) as process:
                env = await firmware.prepare_environment()
            for key in ("MSYSTEM", "PYTHONHOME", "PYTHONPATH", "VIRTUAL_ENV", "VSCODE_TEST"):
                self.assertNotIn(key, env)
            self.assertNotIn("IDF_PATH", env)
            self.assertIn("PLATFORMIO_CORE_DIR", env)
            if os.name == "nt":
                self.assertNotIn("claw2-unwanted-path", env["PATH"])
            self.assertEqual(process.await_args.kwargs["timeout"], 30)

    async def test_truncated_model_does_not_execute_tool(self):
        class TruncatedModel(ToolModel):
            def _generate(self, *args, **kwargs):
                message = AIMessage(content="", response_metadata={"finish_reason": "length"},
                    tool_calls=[{"name": "write_file", "args": {"path": "main.c", "content": "bad", "expected_sha256": "new"}, "id": "bad"}])
                return ChatResult(generations=[ChatGeneration(message=message)])
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            with approved_design(root, root):
                report = await run_task("test", "change", build=False, preview=False, model=TruncatedModel())
            self.assertEqual(report["status"], "failed")
            self.assertEqual(report["tools"], [])
            self.assertFalse((root / "main.c").exists())

    async def test_agent_cancellation_reports_cancelled(self):
        class SlowModel(ToolModel):
            async def _agenerate(self, *args, **kwargs):
                await asyncio.sleep(30)
                return super()._generate(*args, **kwargs)
        started = asyncio.Event()
        def emit(event):
            if event["event"] == "model_start":
                started.set()
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            with approved_design(root, root):
                task = asyncio.create_task(run_task("test", "change", build=False, preview=False, model=SlowModel(), sink=emit))
                await asyncio.wait_for(started.wait(), 5)
                task.cancel()
                result = await task
            self.assertEqual(result["status"], "cancelled")
            self.assertEqual(result["changed_files"], [])
            self.assertFalse(result["usage_complete"])

    async def test_stdio_server_survives_bad_message_and_lists_projects(self):
        options = {"creationflags": 0x08000000} if os.name == "nt" else {}
        process = await asyncio.create_subprocess_exec(sys.executable, "-u", "-m", "claw2.server",
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
            env={**child_environment(), "PYTHONUTF8": "1"}, **options)
        try:
            ready = json.loads(await asyncio.wait_for(process.stdout.readline(), 15))
            self.assertEqual(ready["event"], "ready")
            process.stdin.write(b'[]\n{"command":"list","id":"list-test"}\n{"command":"cancel","id":"cancel-test"}\n')
            await process.stdin.drain()
            error = json.loads(await asyncio.wait_for(process.stdout.readline(), 5))
            self.assertEqual(error["event"], "error")
            listing = json.loads(await asyncio.wait_for(process.stdout.readline(), 5))
            self.assertEqual(listing["event"], "projects")
            self.assertEqual(listing["id"], "list-test")
            ack = json.loads(await asyncio.wait_for(process.stdout.readline(), 5))
            self.assertEqual(ack["event"], "cancel_ack")
        finally:
            process.stdin.close()
            await asyncio.wait_for(process.wait(), 10)
        self.assertEqual(process.returncode, 0)

    async def test_real_langchain_tool_loop_and_usage(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            project = root / "project"
            project.mkdir()
            (project / "main.c").write_text("// original\n", "utf-8")
            events = []
            with approved_design(root, project, requirement="add comment"):
                report = await run_task("test", "add comment", build=False, preview=False, model=ToolModel(), sink=events.append)
            self.assertEqual(report["status"], "completed")
            self.assertEqual(report["tools"], ["read_file", "write_file"])
            self.assertEqual(report["usage"]["total_tokens"], 39)
            self.assertEqual(report["model_calls"], 3)
            self.assertIn("// tested", (project / "main.c").read_text())
            self.assertEqual(events[-1]["event"], "finished")

    async def test_subprocess_timeout_reaps_process(self):
        with tempfile.TemporaryDirectory() as temp, patch("claw2.processes.stop_tree", wraps=stop_tree) as stop:
            with self.assertRaises(TimeoutError):
                await run_process([sys.executable, "-u", "-c", "import time;print('started');time.sleep(30)"],
                                  cwd=temp, env=child_environment(), emit=lambda *a, **k: None, timeout=0.3)
            self.assertEqual(stop.await_count, 1)
            self.assertIsNotNone(stop.call_args.args[0].returncode)

    async def test_explicit_cancellation_reaps_process(self):
        started = asyncio.Event()
        def receive(*args, **kwargs):
            started.set()
        with tempfile.TemporaryDirectory() as temp, patch("claw2.processes.stop_tree", wraps=stop_tree) as stop:
            task = asyncio.create_task(run_process([sys.executable, "-u", "-c", "import time;print('started');time.sleep(30)"],
                                                   cwd=temp, env=child_environment(), emit=receive))
            await asyncio.wait_for(started.wait(), timeout=5)
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task
            self.assertEqual(stop.await_count, 1)
            self.assertIsNotNone(stop.call_args.args[0].returncode)


class PreviewTests(unittest.TestCase):
    def test_hash_gate_rejects_stale_source_and_artifact(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            project = root / "project"
            (project / "build").mkdir(parents=True)
            (project / "main.c").write_text("original", "utf-8")
            (project / "wokwi.toml").write_text('[wokwi]\nfirmware="build/flasher_args.json"\nelf="build/app.elf"', "utf-8")
            (project / "diagram.json").write_text("{}", "utf-8")
            (project / "build/flasher_args.json").write_text('{"flash_files":{"0x0":"app.bin"}}', "utf-8")
            (project / "build/app.elf").write_bytes(b"elf")
            (project / "build/app.bin").write_bytes(b"binary")
            files = ProjectFiles(project, root / "run")
            firmware = Firmware(files, lambda *a, **k: None)
            with self.assertRaises(ValueError):
                firmware.prepare_preview()
            firmware.built = {"sources": files.fingerprint(), "artifacts": firmware.artifact_hashes()}
            with patch("claw2.firmware.ROOT", root):
                request = Path(firmware.prepare_preview())
                job = json.loads(request.read_text())
                self.assertIn("build/app.bin", job["hashes"])
                (project / "build/app.bin").write_bytes(b"changed")
                with self.assertRaises(ValueError):
                    firmware.prepare_preview()
                firmware.built["artifacts"] = firmware.artifact_hashes()
                (project / "main.c").write_text("new source", "utf-8")
                with self.assertRaises(ValueError):
                    firmware.prepare_preview()


if __name__ == "__main__":
    unittest.main()
