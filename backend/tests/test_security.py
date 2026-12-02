"""Production authentication/device boundaries and central synchronization tests."""
import json
import asyncio
from pathlib import Path
import tempfile
import time
import unittest
from uuid import uuid4

from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect
from backend.config import Settings
from backend.main import create_app
from backend.security.store import AccessStore, digest, csrf_for
from backend.security.transport import RemoteSettings
from backend.security.conversations import ConversationStore
from backend.security.middleware import AccessMiddleware
from backend.memory.manager import MemoryManager
from backend.tests.test_chat import TestProvider
from backend.tools.registry import ToolError, ToolRegistry


PASSWORD = 'synthetic-owner-password-for-tests'


class SecurityTests(unittest.TestCase):
    def setUp(self):
        self.temp = self.enterContext(tempfile.TemporaryDirectory())
        self.base = Path(self.temp)
        self.access = AccessStore(self.base / 'access.sqlite3')
        self.code = self.access.setup('owner', PASSWORD)
        self.conversations = ConversationStore(self.base / 'conversations.sqlite3')
        self.memory = MemoryManager(self.base / 'memory.sqlite3')
        self.provider = TestProvider()
        self.app = create_app(Settings(), self.provider, self.memory, ToolRegistry(self.base / 'audit.jsonl'),
                              access=self.access, conversations=self.conversations)
        self.owner = self.enterContext(TestClient(self.app, base_url='http://127.0.0.1:8000'))

    def login(self, client, name='Owner laptop', code=''):
        response = client.post('/auth/login', json={'username': 'owner', 'password': PASSWORD, 'device_name': name, 'authorization_code': code})
        self.assertEqual(response.status_code, 200, response.text)
        status = client.get('/auth/session').json()
        return {'X-Jarvis-CSRF': status['csrf']}, status

    def test_every_api_family_rejects_anonymous_and_setup_is_not_remote(self):
        for path in ['/health', '/system/status', '/docs', '/openapi.json', '/tools/session', '/memory/settings', '/productivity/settings',
                     '/integrations/google/status', '/automation/policy', '/shared/settings', '/auth/devices']:
            with self.subTest(path=path):
                self.assertEqual(self.owner.get(path).status_code, 401)
        self.assertEqual(self.owner.post('/auth/setup', json={}).status_code, 401)
        with self.assertRaises(WebSocketDisconnect):
            with self.owner.websocket_connect('/voice/listen', headers={'origin': 'http://127.0.0.1:5173'}):
                pass

    def test_first_device_bootstrap_and_password_alone_does_not_authorize_phone(self):
        owner_headers, owner_state = self.login(self.owner, code=self.code)
        self.assertTrue(owner_state['authenticated'])
        phone = self.enterContext(TestClient(self.app, base_url='http://127.0.0.1:8000'))
        _, phone_state = self.login(phone, 'My phone')
        self.assertFalse(phone_state['authenticated'])
        self.assertEqual(phone_state['device']['status'], 'pending')
        self.assertEqual(phone.get('/memory/settings').status_code, 403)
        identifier = phone_state['device']['id']
        response = self.owner.put('/auth/devices/' + identifier, headers=owner_headers, json={'approved': True})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(phone.get('/auth/session').json()['authenticated'])
        self.assertEqual(phone.get('/memory/settings').status_code, 200)
        self.owner.put('/auth/devices/' + identifier, headers=owner_headers, json={'approved': False})
        self.assertEqual(phone.get('/memory/settings').status_code, 401)
        self.assertEqual(self.owner.get('/memory/settings').status_code, 200)

    def test_csrf_and_cross_site_hosts_are_rejected(self):
        headers, _ = self.login(self.owner, code=self.code)
        self.assertEqual(self.owner.put('/shared/settings', json={'enabled': True, 'approved': True}).status_code, 403)
        self.assertEqual(self.owner.put('/shared/settings', headers={**headers, 'Origin': 'https://evil.example'}, json={'enabled': True, 'approved': True}).status_code, 403)
        self.assertEqual(self.owner.get('/health', headers={'Host': 'evil.example'}).status_code, 403)
        self.assertEqual(self.owner.get('/health', headers={'Sec-Fetch-Site': 'cross-site'}).status_code, 403)
        self.assertEqual(self.owner.put('/shared/settings', headers=headers, json={'enabled': True, 'approved': True}).status_code, 200)

    def test_password_bootstrap_and_tokens_never_stored_as_plaintext(self):
        _, state = self.login(self.owner, code=self.code)
        data = self.access.path.read_bytes()
        for secret in [PASSWORD, self.code, self.owner.cookies['jarvis_session'], self.owner.cookies['jarvis_device']]:
            self.assertNotIn(secret.encode(), data)
        self.assertNotIn('password', json.dumps(state))
        self.assertNotIn('proof', json.dumps(self.access.devices()))

    def test_cookie_pair_bound_to_session_and_expiry_enforced(self):
        self.login(self.owner, code=self.code)
        session, proof = self.owner.cookies['jarvis_session'], self.owner.cookies['jarvis_device']
        self.assertIsNone(self.access.identity(session, 'forged-proof'))
        with self.access.db(True) as db:
            db.execute('UPDATE sessions SET expires=?', (time.time() - 1,))
        self.assertIsNone(self.access.identity(session, proof))
        self.assertFalse(self.owner.get('/auth/session').json()['authenticated'])

    def test_approval_code_single_use_and_login_throttled(self):
        self.login(self.owner, code=self.code)
        other = self.enterContext(TestClient(self.app, base_url='http://127.0.0.1:8000'))
        response = other.post('/auth/login', json={'username': 'owner', 'password': PASSWORD, 'device_name': 'Other', 'authorization_code': self.code})
        self.assertEqual(response.status_code, 403)
        with self.access.db(True) as db:
            db.executemany('INSERT INTO attempts VALUES(?)', [(time.time(),)] * 10)
        response = other.post('/auth/login', json={'username': 'owner', 'password': PASSWORD, 'device_name': 'Other'})
        self.assertEqual(response.status_code, 429)

    def test_shared_chat_is_authoritative_syncs_context_and_conflicts(self):
        headers, _ = self.login(self.owner, code=self.code)
        self.owner.put('/shared/settings', headers=headers, json={'enabled': True, 'approved': True})
        conversation = self.owner.post('/shared/conversations', headers=headers, json={'title': 'Synthetic shared project'}).json()
        request_id = str(uuid4())
        body = {'messages': [{'role': 'user', 'content': 'My synthetic project is Beacon'}], 'shared_id': conversation['id'], 'shared_revision': 0, 'shared_request_id': request_id}
        response = self.owner.post('/chat', headers=headers, json=body)
        self.assertEqual(response.status_code, 200)
        self.assertIn('"status": "saved"', response.text)
        self.assertEqual(self.owner.post('/chat', headers=headers, json=body).status_code, 409)
        phone = self.enterContext(TestClient(self.app, base_url='http://127.0.0.1:8000'))
        phone_headers, pending = self.login(phone, 'Phone')
        self.owner.put('/auth/devices/' + pending['device']['id'], headers=headers, json={'approved': True})
        history = phone.get('/shared/conversations/' + conversation['id']).json()
        self.assertEqual(history['revision'], 1)
        self.assertEqual(history['exchanges'][0]['user_text'], 'My synthetic project is Beacon')
        body.update(messages=[{'role': 'user', 'content': 'What is my project?'}], shared_revision=1, shared_request_id=str(uuid4()))
        self.assertEqual(phone.post('/chat', headers=phone_headers, json=body).status_code, 200)
        self.assertIn('My synthetic project is Beacon', json.dumps(self.provider.requests[-1]))
        self.assertEqual(self.owner.get('/shared/conversations/' + conversation['id']).json()['revision'], 2)
        self.assertFalse(self.memory.path.exists())
        self.assertEqual(ConversationStore(self.conversations.path).view(conversation['id'])['revision'], 2)

    def test_shared_privacy_and_disabled_defaults(self):
        headers, _ = self.login(self.owner, code=self.code)
        self.assertFalse(self.conversations.enabled())
        self.assertFalse(self.conversations.path.exists())
        self.owner.put('/shared/settings', headers=headers, json={'enabled': True, 'approved': True})
        conversation = self.owner.post('/shared/conversations', headers=headers, json={'title': 'Synthetic'}).json()
        body = {'messages': [{'role': 'user', 'content': 'password: synthetic-value'}], 'shared_id': conversation['id'], 'shared_revision': 0, 'shared_request_id': str(uuid4())}
        self.assertEqual(self.owner.post('/chat', headers=headers, json=body).status_code, 422)
        self.assertFalse(self.provider.requests)
        self.assertFalse(self.conversations.view(conversation['id'])['exchanges'])
        self.owner.put('/shared/settings', headers=headers, json={'enabled': False, 'approved': True})
        self.assertEqual(self.owner.get('/shared/conversations').status_code, 403)

    def test_approved_memory_is_same_central_store_for_devices(self):
        headers, _ = self.login(self.owner, code=self.code)
        self.owner.put('/memory/settings', headers=headers, json={'enabled': True, 'approved': True})
        saved = self.owner.post('/memory/entries', headers=headers, json={'kind': 'project', 'content': 'Synthetic shared memory project', 'approved': True}).json()
        phone = self.enterContext(TestClient(self.app, base_url='http://127.0.0.1:8000'))
        _, pending = self.login(phone, 'Phone')
        self.owner.put('/auth/devices/' + pending['device']['id'], headers=headers, json={'approved': True})
        self.assertEqual(phone.get('/memory/entries').json()[0]['id'], saved['id'])

    def test_private_https_transport_cookie_flags_and_no_direct_remote_http(self):
        origin = 'https://central.example-tailnet.ts.net'
        app = create_app(Settings(), TestProvider(), access=self.access, remote=RemoteSettings(origin), conversations=self.conversations)
        with TestClient(app, base_url=origin, client=('127.0.0.1', 50000)) as remote:
            response = remote.post('/auth/login', json={'username': 'owner', 'password': PASSWORD, 'device_name': 'Private phone', 'authorization_code': self.code})
            self.assertEqual(response.status_code, 200)
            cookies = response.headers.get_list('set-cookie')
            self.assertTrue(all('Secure' in item and 'HttpOnly' in item and 'SameSite=strict' in item for item in cookies))
            self.assertTrue(remote.get('/auth/session').json()['authenticated'])
            self.assertIn('strict-transport-security', response.headers)
        with TestClient(app, base_url=origin.replace('https:', 'http:'), client=('127.0.0.1', 50000)) as plain:
            self.assertEqual(plain.get('/auth/session').status_code, 403)
        with self.assertRaises(ValueError):
            RemoteSettings('https://public.example.com')
        with self.assertRaises(ValueError):
            Settings(host='0.0.0.0')

    def test_api_prefix_serving_and_logout(self):
        headers, _ = self.login(self.owner, code=self.code)
        self.assertEqual(self.owner.get('/api/health').status_code, 200)
        self.assertEqual(self.owner.post('/api/auth/logout', headers=headers).status_code, 200)
        self.assertEqual(self.owner.get('/api/health').status_code, 401)

    def test_revocation_stops_streaming_private_chunks(self):
        result = self.access.login('owner', PASSWORD, 'Stream device', bootstrap=self.code)
        identity = self.access.identity(result['session'], result['proof'])
        sent = []
        async def application(scope, receive, send):
            await send({'type': 'http.response.start', 'status': 200, 'headers': [(b'content-length', b'100')]})
            await send({'type': 'http.response.body', 'body': b'authorized-first-chunk', 'more_body': True})
            self.access.change_device(identity['id'], False)
            await send({'type': 'http.response.body', 'body': b'never-deliver-after-revocation', 'more_body': False})
        async def output(message):
            sent.append(message)
        async def receive():
            return {'type': 'http.request', 'body': b''}
        scope = {'type': 'http', 'method': 'POST', 'path': '/chat', 'raw_path': b'/chat', 'query_string': b'',
                 'scheme': 'http', 'server': ('127.0.0.1', 8000), 'client': ('127.0.0.1', 60000),
                 'headers': [(b'host', b'127.0.0.1:8000'), (b'cookie', f"jarvis_session={result['session']}; jarvis_device={result['proof']}".encode()),
                             (b'x-jarvis-csrf', csrf_for(result['session']).encode())]}
        asyncio.run(AccessMiddleware(application, self.access, RemoteSettings(), 8000)(scope, receive, output))
        self.assertNotIn(b'never-deliver-after-revocation', b''.join(item.get('body', b'') for item in sent))
        self.assertNotIn(b'content-length', dict(sent[0]['headers']))
        self.assertEqual(sent[-1], {'type': 'http.response.body', 'body': b'', 'more_body': False})


if __name__ == '__main__':
    unittest.main()
