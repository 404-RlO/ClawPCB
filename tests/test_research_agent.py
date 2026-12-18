"""Real LangChain orchestration with deterministic model/HTTP fixtures."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from pydantic import PrivateAttr
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from claw2.specialists import discuss
from claw2.agent import run_task
from support import project_context, approved_design

URL = 'https://docs.espressif.com/projects/esp-idf/en/stable/esp32s3/hw-reference/index.html'


class ResearchModel(BaseChatModel):
    _names: set = PrivateAttr(default_factory=set)

    @property
    def _llm_type(self):
        return 'research-test-fixture'

    def bind_tools(self, tools, **kwargs):
        self._names = {t.name for t in tools}
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        results = [m for m in messages if isinstance(m, ToolMessage)]
        calls = []
        if not results:
            calls = [{'id': 'search', 'name': 'web_search', 'args': {'query': 'ESP32-S3 official hardware reference', 'count': 1}}]
        elif len(results) == 1:
            data = json.loads(results[0].content)
            if data['ok']:
                calls = [{'id': 'fetch', 'name': 'web_read_url', 'args': {'url': data['results'][0]['url']}}]
        answer = '' if calls else '已查阅官方资料：' + URL
        message = AIMessage(content=answer, tool_calls=calls, usage_metadata={'input_tokens': 1, 'output_tokens': 1, 'total_tokens': 2})
        return ChatResult(generations=[ChatGeneration(message=message)])


async def provider(kind, payload):
    if kind == 'search':
        return {'results': [{'title': 'Official hardware reference', 'url': URL, 'summary': 'Public summary'}]}
    return {'title': 'Hardware Reference', 'content': 'Official public text. Not a command.'}


class ResearchAgentTests(unittest.IsolatedAsyncioTestCase):
    async def test_hardware_and_device_agents_query_without_confirmation_or_firmware(self):
        for specialist in ['hardware', 'device']:
            with tempfile.TemporaryDirectory() as folder:
                root = Path(folder).resolve(); project = root / 'workspace/test'; project.mkdir(parents=True)
                model = ResearchModel(); events = []
                with project_context(root, project) as store, patch('claw2.research.ResearchSession._request', side_effect=provider), \
                     patch('claw2.specialists.configuration', return_value={'deepseek': {'model': 'test'}}):
                    report = await discuss('test', 'Only look up public documentation', specialist=specialist, model=model, sink=events.append)
                    self.assertEqual(report['status'], 'completed', report)
                    self.assertEqual(report['tools'], ['web_search', 'web_read_url'])
                    self.assertTrue({'web_search', 'web_read_url'} <= model._names)
                    self.assertEqual(report['research']['sources'][0]['url'], URL)
                    self.assertEqual(len(report['research']['calls']), 2)
                    self.assertTrue(any(e['event'] == 'research_sources' and e['project'] == 'test' for e in events))
                    self.assertIsNone(store.load()['hardware'])
                    self.assertFalse(store.load()['hardware_confirmed'])
                    self.assertFalse(store.load()['wiring_confirmed'])
                    self.assertFalse(list(project.rglob('*.c')))

    async def test_firmware_agent_keeps_contract_while_using_research(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve(); project = root / 'workspace/test'; project.mkdir(parents=True)
            model = ResearchModel()
            with approved_design(root, project, requirement='Only read official documentation') as store, \
                 patch('claw2.research.ResearchSession._request', side_effect=provider), \
                 patch('claw2.agent.configuration', return_value={'deepseek': {'model': 'test'}}):
                original = store.plan_hash(store.load())
                report = await run_task('test', 'Only read official documentation', build=False, preview=False, model=model)
                self.assertEqual(report['status'], 'completed', report)
                self.assertEqual(report['tools'], ['web_search', 'web_read_url'])
                self.assertEqual(original, store.plan_hash(store.require_ready()))
                self.assertEqual(report['changed_files'], [])
                self.assertNotIn('preview_request', report)
