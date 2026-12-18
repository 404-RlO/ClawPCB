"""Exercise the real LangChain tool loop with a local deterministic model."""
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from pydantic import PrivateAttr
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from claw2.specialists import discuss
from support import CATALOG, BOARD, project_context

ROOT = Path(__file__).resolve().parents[1]


class ValidationToolModel(BaseChatModel):
    query_only: bool = False
    _results: list = PrivateAttr(default_factory=list)
    _names: set = PrivateAttr(default_factory=set)

    @property
    def _llm_type(self):
        return "validation-tool-fixture"

    def bind_tools(self, tools, **kwargs):
        self._names = {tool.name for tool in tools}
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        last = messages[-1]
        usage = {"input_tokens": 1, "output_tokens": 1, "total_tokens": 2}
        if not isinstance(last, ToolMessage):
            name = "preflight_validation" if self.query_only else "propose_hardware"
            args = {"part_ids": [BOARD], "domain": "firmware"} if self.query_only else {
                "board_id": BOARD, "parts": [], "explanation": "Synthetic proposal, never approved"}
            message = AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": "test-call"}], usage_metadata=usage)
        else:
            self._results.append(json.loads(last.content))
            message = AIMessage(content="只记录能力与候选，尚未执行或确认硬件。", usage_metadata=usage)
        return ChatResult(generations=[ChatGeneration(message=message)])


class ValidationAgentTests(unittest.IsolatedAsyncioTestCase):
    async def check_flow(self, query_only, metadata_available=True):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            project = root / "workspace/test"
            project.mkdir(parents=True)
            (root / "configs").mkdir()
            (root / "configs/hardware_catalog.json").write_text(json.dumps(CATALOG), encoding="utf-8")
            shutil.copytree(ROOT / "component_database/schemas", root / "component_database/schemas")
            if not metadata_available:
                (root / "configs/hardware_catalog.json").unlink()
            model = ValidationToolModel(query_only=query_only)
            with project_context(root, project) as store, patch("claw2.specialists.configuration", return_value={"deepseek": {"model": "test"}}):
                report = await discuss("test", "Test capability preflight only", model=model)
                self.assertEqual(report["status"], "completed", report)
                self.assertEqual(report["tool_errors"], [])
                self.assertIn("preflight_validation", model._names)
                result = model._results[0]
                capability = result if query_only else result["validation_preflight"]
                self.assertEqual(capability["eligible_to_attempt"], metadata_available)
                self.assertFalse(capability["behavior_verified"])
                self.assertFalse(store.load()["hardware_confirmed"])
                self.assertFalse(store.load()["wiring_confirmed"])
                self.assertFalse(list(project.rglob("*.c")))
                return store.load()

    async def test_read_only_capability_tool_preserves_empty_hardware(self):
        state = await self.check_flow(True)
        self.assertIsNone(state["hardware"])

    async def test_hardware_proposal_automatically_includes_preflight(self):
        state = await self.check_flow(False)
        self.assertEqual(state["hardware"]["board"], BOARD)

    async def test_missing_metadata_preserves_proposal_but_never_claims_validation(self):
        state = await self.check_flow(False, metadata_available=False)
        self.assertEqual(state["hardware"]["board"], BOARD)
