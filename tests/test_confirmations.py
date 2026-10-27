"""Consent receipt regressions. All transcript/form replies here are fixtures."""
from contextlib import ExitStack, closing
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from mcp import ClientSession, StdioServerParameters, types
from mcp.client.stdio import stdio_client

from claw2 import confirmations
from scripts.environment import ROOT
from support import project_context, BOARD

THREAD = '11111111-2222-3333-4444-555555555555'


class ChatConfirmationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name).resolve()
        self.project = self.root / 'workspace/test'
        self.project.mkdir(parents=True)
        self.home = self.root / '.codex'
        self.session = self.home / 'sessions' / ('rollout-' + THREAD + '.jsonl')
        self.session.parent.mkdir(parents=True)
        self.session.write_text(json.dumps({'type': 'session_meta', 'payload': {'id': THREAD}}) + '\n', 'utf-8')
        with closing(sqlite3.connect(self.home / 'state_5.sqlite')) as db:
            db.execute('CREATE TABLE threads (id TEXT PRIMARY KEY, rollout_path TEXT)')
            db.execute('INSERT INTO threads VALUES (?,?)', (THREAD, str(self.session)))
            db.commit()
        self.stack = ExitStack()
        self.store = self.stack.enter_context(project_context(self.root, self.project))
        self.stack.enter_context(patch.dict('os.environ', {'CODEX_HOME': str(self.home)}))
        self.store.record_message('user', 'Synthetic requirement')
        state = self.store.propose_hardware(BOARD, [], 'Synthetic hardware')
        self.proposal = confirmations.prepare('test', 'hardware', state['revision'])
        self.pending = confirmations.load(self.proposal['confirmation_id'])

    def tearDown(self):
        self.stack.close()
        self.temp.cleanup()

    def reply(self, answer=None, role='user', stamp=None, token=None):
        text = '<send_user_message_question_reply>\n' + json.dumps([{
            'question': self.proposal['question'] if token is None else token,
            'answer': answer or '确认硬件'}], ensure_ascii=False) + '\n</send_user_message_question_reply>'
        item = {'timestamp': datetime.fromtimestamp(stamp or time.time(), timezone.utc).isoformat(),
                'type': 'response_item', 'payload': {'type': 'message', 'role': role,
                'id': 'fixture-user-message', 'content': [{'type': 'input_text', 'text': text}]}}
        with self.session.open('a', encoding='utf-8') as file:
            file.write(json.dumps(item, ensure_ascii=False) + '\n')

    def test_request_is_pending_not_a_rejection_and_deduplicates(self):
        self.assertEqual(self.proposal['status'], 'awaiting_user')
        self.assertFalse(self.store.load()['hardware_confirmed'])
        again = confirmations.prepare('test', 'hardware', self.pending['revision'])
        self.assertEqual(again['confirmation_id'], self.proposal['confirmation_id'])

    def test_only_new_exact_user_reply_approves_and_receipt_is_audited(self):
        self.reply(role='assistant')
        result = confirmations.complete(self.pending['id'], THREAD)
        self.assertEqual(result['status'], 'awaiting_user_reply')
        self.reply()
        result = confirmations.complete(self.pending['id'], THREAD)
        self.assertTrue(result['accepted'])
        self.assertTrue(self.store.load()['hardware_confirmed'])
        self.assertEqual(result['receipt']['role'], 'user')
        self.assertEqual(len(result['receipt']['line_sha256']), 64)
        revision = self.store.load()['revision']
        self.assertTrue(confirmations.complete(self.pending['id'], THREAD)['accepted'])
        self.assertEqual(self.store.load()['revision'], revision)

    def test_old_wrong_question_and_tool_replies_cannot_approve(self):
        self.reply(stamp=self.pending['created_at'] - 100)
        self.reply(token='a different question')
        self.reply(role='tool')
        result = confirmations.complete(self.pending['id'], THREAD)
        self.assertFalse(result['accepted'])
        self.assertFalse(self.store.load()['hardware_confirmed'])

    def test_decline_and_stale_plan_do_not_approve(self):
        self.reply(answer='暂不确认')
        self.assertEqual(confirmations.complete(self.pending['id'], THREAD)['status'], 'declined')
        state = self.store.propose_hardware(BOARD, [], 'Changed proposal')
        with self.assertRaisesRegex(ValueError, '方案已变化'):
            confirmations.complete(self.pending['id'], THREAD)
        proposal = confirmations.prepare('test', 'hardware', state['revision'])
        self.store.record_message('user', 'Changed requirement')
        with self.assertRaisesRegex(ValueError, '方案已变化'):
            confirmations.complete(proposal['confirmation_id'], THREAD)

    def test_expired_requests_and_foreign_source_paths_are_rejected(self):
        pending = confirmations.load(self.pending['id'])
        pending['expires_at'] = time.time() - 1
        confirmations.save(pending)
        with self.assertRaisesRegex(ValueError, '过期'):
            confirmations.complete(pending['id'], THREAD)
        with closing(sqlite3.connect(self.home / 'state_5.sqlite')) as db:
            db.execute('UPDATE threads SET rollout_path=?', (str(self.root / 'outside.jsonl'),))
            db.commit()
        with self.assertRaisesRegex(ValueError, '不是允许'):
            confirmations.user_receipt(self.pending, THREAD)

    def test_free_text_only_matches_exact_nonce_phrase(self):
        phrase = self.proposal['typed_reply']
        self.assertIs(confirmations.decision(phrase, self.pending), True)
        self.assertIsNone(confirmations.decision('我不' + phrase, self.pending))
        self.assertIsNone(confirmations.decision('确认', self.pending))
        self.assertIsNone(confirmations.decision('示例：' + phrase, self.pending))

    @unittest.skipUnless(os.name == 'nt', 'Windows extended path representation')
    def test_windows_extended_path_in_native_index_is_supported(self):
        with closing(sqlite3.connect(self.home / 'state_5.sqlite')) as db:
            db.execute('UPDATE threads SET rollout_path=?', ('\\\\?\\' + str(self.session),))
            db.commit()
        self.reply()
        self.assertTrue(confirmations.complete(self.pending['id'], THREAD)['accepted'])


class ProtocolConfirmationTests(unittest.IsolatedAsyncioTestCase):
    async def test_real_stdio_native_elicitation_request_and_response(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            project = root / 'workspace/test'
            project.mkdir(parents=True)
            # Reuse production entrypoint, but patch only the fixture's paths.
            bootstrap = "\n".join([
                'import sys', 'from pathlib import Path', 'from unittest.mock import patch',
                f'sys.path.insert(0, {str(ROOT / "tests")!r})',
                'from support import project_context', 'from claw2.plugin_server import mcp',
                f'root=Path({str(root)!r}); project=Path({str(project)!r})',
                'with project_context(root, project), patch("claw2.plugin_service.ROOT",root), patch("claw2.plugin_service.project_path",return_value=project):',
                '    mcp.run(transport="stdio")'])
            seen = []
            action, accepted = 'accept', False
            async def elicit(context, params):
                seen.append(params)
                self.assertIn('confirm', params.requestedSchema['required'])
                self.assertNotIn('default', params.requestedSchema['properties']['confirm'])
                return types.ElicitResult(action=action, content={'confirm': accepted} if action == 'accept' else None)
            params = StdioServerParameters(command=sys.executable, args=['-u', '-c', bootstrap], cwd=str(ROOT))
            async with stdio_client(params) as (reader, writer):
                async with ClientSession(reader, writer, elicitation_callback=elicit) as session:
                    await session.initialize()
                    async def call(name, arguments):
                        result = await session.call_tool(name, arguments)
                        self.assertFalse(result.isError, str(result.content))
                        return json.loads(result.content[0].text)
                    await call('claw_requirement', {'project': 'test', 'text': 'Synthetic native test'})
                    state = await call('claw_propose_hardware', {'project': 'test', 'board': BOARD, 'parts': [], 'explanation': 'fixture'})
                    args = {'project': 'test', 'phase': 'hardware', 'revision': state['revision'], 'channel': 'native'}
                    for action in ('decline', 'cancel', 'accept'):
                        self.assertFalse((await call('claw_request_confirmation', args))['accepted'])
                    accepted = True
                    self.assertTrue((await call('claw_request_confirmation', args))['accepted'])
                    self.assertEqual(len(seen), 4)


if __name__ == '__main__':
    unittest.main()
