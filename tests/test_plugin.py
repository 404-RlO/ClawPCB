"""Local plugin safety/transport tests. Human form replies below are test doubles."""
import asyncio
from contextlib import ExitStack
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from claw2.plugin_service import PluginService
from claw2.plugin_server import mcp
from scripts.environment import ROOT
from support import project_context, BOARD


class PluginTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name).resolve()
        self.project = self.root / 'workspace/test'
        self.project.mkdir(parents=True)
        self.stack = ExitStack()
        self.store = self.stack.enter_context(project_context(self.root, self.project))
        self.stack.enter_context(patch('claw2.plugin_service.ROOT', self.root))
        self.stack.enter_context(patch('claw2.plugin_service.project_path', return_value=self.project))
        self.service = PluginService()

    async def asyncTearDown(self):
        await self.service.close()
        self.stack.close()
        self.temp.cleanup()

    def proposed(self):
        self.store.record_message('user', 'No external devices test fixture')
        return self.store.propose_hardware(BOARD, [], 'Synthetic proposal')

    def ready(self):
        state = self.proposed()
        self.store.confirm_hardware(state['revision'])
        state = self.store.propose_wiring([], 'Synthetic wiring')
        self.store.confirm_wiring(state['revision'])

    async def test_build_and_file_access_blocked_before_confirmation(self):
        self.proposed()
        with patch('claw2.plugin_service.run_task') as model:
            for task in ('build', 'generate', 'preview'):
                with self.assertRaisesRegex(ValueError, '先与模型沟通'):
                    await self.service.start('test', task)
            with self.assertRaises(ValueError):
                await self.service.file('test', 'write', 'main.c', 'bad', 'new')
            model.assert_not_called()
        self.assertFalse((self.project / 'main.c').exists())

    async def test_confirmation_decline_and_false_do_not_approve(self):
        state = self.proposed()
        for action, confirm in [('decline', True), ('cancel', True), ('accept', False)]:
            context = SimpleNamespace(elicit=AsyncMock(return_value=SimpleNamespace(action=action, data=SimpleNamespace(confirm=confirm))))
            result = await self.service.confirmation('test', 'hardware', state['revision'], context)
            self.assertFalse(result['accepted'])
            self.assertFalse(self.store.load()['hardware_confirmed'])

    async def test_host_form_acceptance_and_stale_revision(self):
        state = self.proposed()
        accepted = SimpleNamespace(action='accept', data=SimpleNamespace(confirm=True))
        context = SimpleNamespace(elicit=AsyncMock(return_value=accepted))
        result = await self.service.confirmation('test', 'hardware', state['revision'], context)
        self.assertTrue(result['accepted'])
        self.assertTrue(self.store.load()['hardware_confirmed'])
        state = self.store.propose_wiring([], 'test')
        async def changed_during_form(*args):
            self.store.propose_wiring([], 'new proposal')
            return accepted
        context.elicit = changed_during_form
        with self.assertRaisesRegex(ValueError, '方案已变化'):
            await self.service.confirmation('test', 'wiring', state['revision'], context)
        self.assertFalse(self.store.load()['wiring_confirmed'])

    async def test_unsupported_host_form_fails_without_approval(self):
        state = self.proposed()
        context = SimpleNamespace(elicit=AsyncMock(side_effect=RuntimeError('unsupported')))
        with self.assertRaisesRegex(ValueError, '仍未批准'):
            await self.service.confirmation('test', 'hardware', state['revision'], context)
        self.assertFalse(self.store.load()['hardware_confirmed'])

    async def test_confirmation_tool_has_no_model_approval_argument(self):
        tools = await mcp.list_tools()
        confirm = next(tool for tool in tools if tool.name == 'claw_request_confirmation')
        self.assertEqual(set(confirm.inputSchema['properties']), {'project', 'phase', 'revision', 'channel'})
        complete = next(tool for tool in tools if tool.name == 'claw_complete_confirmation')
        self.assertEqual(set(complete.inputSchema['properties']), {'confirmation_id', 'thread_id'})

    async def test_file_conflicts_and_protected_diagram(self):
        self.ready()
        await self.service.file('test', 'list')
        original = await self.service.file('test', 'read', 'main/main.c')
        await self.service.file('test', 'write', 'main/main.c', original['content'] + '// small correction\n', original['sha256'])
        with self.assertRaises(ValueError):
            await self.service.file('test', 'write', 'main/main.c', 'overwrite', original['sha256'])
        for name in ('../outside.c', 'diagram.json'):
            with self.assertRaises(ValueError):
                await self.service.file('test', 'write', name, '{}', 'new')

    async def test_job_returns_early_cancels_and_blocks_concurrent_edit(self):
        self.ready()
        started = asyncio.Event()
        async def slow(*args, **kwargs):
            started.set()
            await asyncio.sleep(30)
        with patch('claw2.plugin_service.run_build_task', side_effect=slow):
            job = await self.service.start('test', 'build')
            self.assertEqual(job['status'], 'running')
            await asyncio.wait_for(started.wait(), 2)
            with self.assertRaisesRegex(ValueError, '后台任务'):
                await self.service.requirement('test', 'different')
            result = await self.service.status(job['job_id'], cancel=True)
            self.assertEqual(result['status'], 'cancelled')

    async def test_preview_failure_not_reported_as_workflow_success(self):
        self.ready()
        with patch('claw2.plugin_service.run_build_task', new_callable=AsyncMock,
                   return_value={'status': 'completed', 'build': {'exit_code': 0}}), patch.object(
                   self.service, 'preview', new_callable=AsyncMock, return_value={'status': 'blocked'}):
            job = await self.service.start('test', 'build', preview=True)
            result = await self.service.status(job['job_id'], wait_seconds=2)
        self.assertEqual(result['status'], 'blocked')
        self.assertEqual(result['result']['build']['exit_code'], 0)

    async def test_old_running_job_reports_interrupted_after_restart(self):
        job_id = 'a' * 32
        self.service.persist({'job_id': job_id, 'status': 'running'})
        result = await self.service.status(job_id)
        self.assertEqual(result['status'], 'interrupted')

    async def test_pending_preview_refreshes_after_user_opens_uri(self):
        job_id = 'b' * 32
        directory = self.root / '.local/previews' / ('c' * 32)
        directory.mkdir(parents=True)
        request = directory / 'request.json'
        self.service.persist({'job_id': job_id, 'status': 'completed', 'result': {
            'simulation': {'status': 'pending', 'request': str(request)}}})
        (directory / 'status.json').write_text('{"status":"command_dispatched"}', 'utf-8')
        result = await self.service.status(job_id)
        self.assertEqual(result['result']['simulation']['status'], 'command_dispatched')

    async def test_preview_launches_with_cli_and_reads_receipt(self):
        self.ready()
        self.store.apply()
        directory = self.root / '.local/previews' / ('d' * 32)
        directory.mkdir(parents=True)
        request = directory / 'request.json'
        (directory / 'status.json').write_text('{"status":"command_dispatched"}', 'utf-8')
        firmware = Mock()
        firmware.prepare_preview.return_value = str(request)
        with patch('claw2.plugin_service.Firmware', return_value=firmware), patch(
                'claw2.plugin_service.vscode', return_value=SimpleNamespace(returncode=0)) as launch:
            result = await self.service.preview('test')
        calls = [item.args[0] for item in launch.call_args_list]
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0], ['--new-window', str(self.root / '.local/plugin-workspaces/test.code-workspace')])
        self.assertEqual(calls[1][0], '--open-url')
        self.assertTrue(calls[1][1].startswith('vscode://hardware-claw2.wokwi-preview/start?request='))
        self.assertEqual(result['status'], 'command_dispatched')

    async def test_development_workflow_stays_in_codex_without_launching_vscode(self):
        context = SimpleNamespace(elicit=AsyncMock(return_value=SimpleNamespace(
            action='accept', data=SimpleNamespace(confirm=True))))
        with patch('claw2.plugin_service.vscode') as launch, patch(
                'claw2.plugin_service.run_build_task', new_callable=AsyncMock,
                return_value={'status': 'completed', 'build': {'exit_code': 0}}):
            await self.service.requirement('test', 'Synthetic no external parts fixture')
            state = await self.service.hardware('test', BOARD, [], 'Synthetic board proposal')
            await self.service.confirmation('test', 'hardware', state['revision'], context)
            state = await self.service.wiring('test', [], 'Synthetic wiring proposal')
            await self.service.confirmation('test', 'wiring', state['revision'], context)
            source = await self.service.file('test', 'read', 'main/main.c')
            await self.service.file('test', 'write', 'main/main.c', source['content'] + '// correction\n', source['sha256'])
            job = await self.service.start('test', 'build')
            result = await self.service.status(job['job_id'], wait_seconds=2)
        self.assertEqual(result['status'], 'completed')
        self.assertEqual(context.elicit.await_count, 2)
        launch.assert_not_called()

    async def test_real_stdio_initialize_tool_discovery_and_health(self):
        # Real SDK/server process and schema, not an LLM/API/build simulation.
        params = StdioServerParameters(command=sys.executable,
            args=['-u', '-m', 'claw2.plugin_server'], cwd=str(ROOT), env={'PYTHONUTF8': '1'})
        async with stdio_client(params) as (reader, writer):
            async with ClientSession(reader, writer) as session:
                await session.initialize()
                tools = await session.list_tools()
                self.assertEqual(len(tools.tools), 12)
                result = await session.call_tool('claw_environment', {})
                self.assertFalse(result.isError)
                data = json.loads(result.content[0].text)
                self.assertEqual(data['build_backend'], 'platformio')
                self.assertEqual(data['core_version'], '6.2.0')
                self.assertNotIn('key', data)


if __name__ == '__main__':
    unittest.main()
