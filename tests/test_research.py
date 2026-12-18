"""Bounded public research tools; mocked HTTP is never called real web evidence."""
import asyncio
import json
import unittest
from unittest.mock import Mock, patch

import httpx
from claw2.research import ResearchSession, public_url, MAX_RESPONSE_BYTES

URL = 'https://docs.espressif.com/projects/esp-idf/en/stable/esp32s3/hw-reference/index.html'


class ResearchTests(unittest.IsolatedAsyncioTestCase):
    def session(self, handler, **kwargs):
        self.events, self.requests = [], []
        def emit(kind, **data):
            self.events.append({'event': kind, **data})
        async def dispatch(request):
            self.requests.append(request)
            response = handler(request)
            return await response if hasattr(response, '__await__') else response
        self.key = Mock(return_value='sk-private-test-key')
        return ResearchSession(emit, 'test', key_loader=self.key,
                               transport=httpx.MockTransport(dispatch), **kwargs)

    async def test_search_uses_only_official_endpoint_with_bounded_public_results(self):
        def handler(request):
            self.assertEqual(str(request.url), 'https://api.deepseek.com/v1/tools/search')
            self.assertEqual(request.headers['authorization'], 'Bearer sk-private-test-key')
            self.assertEqual(json.loads(request.content), {'query': 'ESP32-S3 datasheet', 'count': 2, 'need_content': False})
            return httpx.Response(200, json={'results': [
                {'title': 'Official guide', 'url': URL, 'summary': 'a' * 3000, 'snippet': 'b' * 700},
                {'title': 'Private', 'url': 'http://localhost/admin'}]})
        session = self.session(handler)
        result = await session.search('ESP32-S3 datasheet', 2)
        self.assertTrue(result['ok'])
        self.assertEqual(len(result['results']), 1)
        self.assertEqual(len(result['results'][0]['summary']), 1800)
        self.assertEqual(len(result['results'][0]['snippet']), 500)
        self.assertEqual(session.snapshot()['calls'][0]['result_count'], 1)
        self.assertNotIn('sk-private', json.dumps(session.snapshot()))
        self.assertTrue(all(e['project'] == 'test' for e in self.events))

    async def test_fetch_pages_are_cached_and_only_metadata_is_emitted(self):
        session = self.session(lambda r: httpx.Response(200, json={'title': 'Reference', 'content': 'BODY_MARKER-' * 1800}))
        first = await session.read(URL)
        second = await session.read(URL, first['next_start'])
        self.assertEqual(len(first['content']), 12000)
        self.assertTrue(second['cached'])
        self.assertEqual(len(self.requests), 1)
        self.assertEqual(first['source']['id'], second['source']['id'])
        self.assertNotIn('BODY_MARKER', json.dumps(self.events) + json.dumps(session.snapshot()))

    async def test_empty_search_is_not_a_network_error(self):
        session = self.session(lambda r: httpx.Response(200, json={'results': []}))
        result = await session.search('nonexistent part')
        self.assertTrue(result['ok'])
        self.assertEqual(result['results'], [])
        self.assertEqual(session.snapshot()['sources'], [])

    async def test_bad_queries_never_load_credentials_or_call_provider(self):
        for query,count in [('', 1), ('x' * 129, 1), ('sk-private-test-key', 1), ('ESP32', 6), ('ESP32', True)]:
            session = self.session(lambda r: self.fail('Unexpected HTTP request'))
            result = await session.search(query, count)
            self.assertEqual(result['error']['code'], 'invalid_input')
            self.key.assert_not_called()

    async def test_public_url_rejects_local_addresses_credentials_and_other_schemes(self):
        for url in ['file:///tmp/a', 'javascript:alert(1)', 'https://user:pass@example.com', 'http://localhost',
                    'http://127.0.0.1', 'http://2130706433', 'http://0x7f.0.0.1', 'http://[::1]',
                    'http://box.local', 'https://example.com:8443', 'https://example.com/?api_key=private',
                    'https://example.com/%0aX', 'https://example.com/sk-private', 'https://example.com/%73k-private']:
            with self.subTest(url=url):
                with self.assertRaises(ValueError):
                    public_url(url)
        self.assertEqual(public_url('https://DOCS.espressif.com/file%20name.html'), 'https://docs.espressif.com/file%20name.html')

    async def test_budget_and_disabled_mode_make_no_extra_requests(self):
        session = self.session(lambda r: httpx.Response(200, json={'results': []}))
        for _ in range(6):
            self.assertTrue((await session.search('ESP32'))['ok'])
        self.assertEqual((await session.search('ESP32'))['error']['code'], 'budget_exhausted')
        self.assertEqual(len(self.requests), 6)
        session = self.session(lambda r: self.fail('disabled'), enabled=False)
        self.assertEqual(session.tools(), [])
        self.assertEqual((await session.read(URL))['error']['code'], 'disabled')
        self.key.assert_not_called()

    async def test_http_failures_do_not_retry_or_expose_response_body(self):
        for status in [401, 402, 429, 500]:
            session = self.session(lambda r: httpx.Response(status, text='PRIVATE_BODY sk-private-test-key'))
            result = await session.search('ESP32')
            self.assertEqual(result['error']['code'], 'http_' + str(status))
            self.assertEqual(len(self.requests), 1)
            self.assertNotIn('PRIVATE_BODY', json.dumps(result) + json.dumps(session.snapshot()))

    async def test_timeout_and_transport_failures_are_structured_and_redacted(self):
        for error in [httpx.ReadTimeout('sk-private-test-key'), httpx.ConnectError('sk-private-test-key')]:
            def handler(request):
                raise error
            session = self.session(handler)
            result = await session.read(URL)
            self.assertIn(result['error']['code'], {'timeout', 'network_error'})
            self.assertNotIn('sk-private', json.dumps(result) + json.dumps(self.events))
            self.assertEqual(len(self.requests), 1)

    async def test_malformed_oversized_and_empty_responses_cannot_claim_success(self):
        responses = [httpx.Response(200, content=b'not JSON'), httpx.Response(200, json=[]),
                     httpx.Response(200, json={'results': {}}), httpx.Response(200, json={'error': {'message': 'secret'}})]
        for response in responses:
            session = self.session(lambda r: response)
            self.assertEqual((await session.search('ESP32'))['error']['code'], 'invalid_response')
        session = self.session(lambda r: httpx.Response(200, content=b'x' * 40))
        with patch('claw2.research.MAX_RESPONSE_BYTES', 32):
            self.assertEqual((await session.search('ESP32'))['error']['code'], 'response_too_large')
        session = self.session(lambda r: httpx.Response(200, json={'title': '', 'content': ''}))
        self.assertEqual((await session.read(URL))['error']['code'], 'empty_page')

    async def test_credential_load_error_does_not_expose_exception_or_call_provider(self):
        session = self.session(lambda r: self.fail('Unexpected provider call'))
        self.key.side_effect = ValueError('secret key or DPAPI details')
        result = await session.search('ESP32')
        self.assertEqual(result['error']['code'], 'credentials_unavailable')
        self.assertNotIn('DPAPI', json.dumps(result))

    async def test_cancellation_propagates_without_retry(self):
        started = asyncio.Event()
        async def handler(request):
            started.set()
            await asyncio.Event().wait()
        session = self.session(handler)
        task = asyncio.create_task(session.read(URL))
        await asyncio.wait_for(started.wait(), timeout=2)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertEqual(session.snapshot()['calls'][0]['status'], 'cancelled')
        self.assertEqual(len(self.requests), 1)

    async def test_tools_execute_actual_transport_and_close_response(self):
        response = httpx.Response(200, json={'title': 'Official', 'content': 'public data'})
        session = self.session(lambda r: response)
        tools = {t.name: t for t in session.tools()}
        result = json.loads(await tools['web_read_url'].ainvoke({'url': URL}))
        self.assertTrue(result['ok'])
        self.assertTrue(response.is_closed)
        self.assertEqual((await session.read(URL, 500))['error']['code'], 'invalid_offset')
