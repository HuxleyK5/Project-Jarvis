"""Real host sampling and deterministic resource/cancellation regressions."""
import asyncio
import logging
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace

from fastapi.testclient import TestClient
from backend.core.telemetry import SystemMonitor
from backend.tests.support import create_test_app
from backend.tools.registry import ToolRegistry
from backend.tools.registry import ToolError
from backend.security.api import login, Login
from backend.integrations.google.privacy import GoogleAccessFilter


class TelemetryTests(unittest.TestCase):
    def test_access_logs_redact_api_aliases_and_private_search_queries(self):
        for path in ['/api/integrations/google/gmail/messages?q=private-text',
                     '/integrations/google/gmail/messages/secret-message-id',
                     '/api/memory/conversations?q=private-text']:
            record = logging.LogRecord('uvicorn.access', logging.INFO, '', 1,
                '%s - "%s %s HTTP/%s" %d', ('client', 'GET', path, '1.1', 200), None)
            GoogleAccessFilter().filter(record)
            self.assertNotIn('private-text', record.getMessage())
            self.assertNotIn('secret-message-id', record.getMessage())

    def test_actual_host_sample_is_bounded_and_cached(self):
        monitor = SystemMonitor()
        sample = monitor.snapshot()
        self.assertGreater(sample['disk_total_bytes'], 0)
        self.assertGreaterEqual(sample['disk_free_bytes'], 0)
        self.assertIsNone(sample['gpu_percent'])
        self.assertEqual(sample, monitor.snapshot())
        sample['disk_total_bytes'] = -1
        self.assertGreater(monitor.snapshot()['disk_total_bytes'], 0)

    def test_windows_cpu_delta_and_failures_are_honest(self):
        monitor = SystemMonitor()
        with patch('backend.core.telemetry.os.name', 'nt'), patch.object(monitor, '_windows', side_effect=[
                (1000, 400, 60, (100, 1000)), (1000, 300, 65, (120, 1100)), OSError('unavailable')]), \
                patch('backend.core.telemetry.shutil.disk_usage', side_effect=OSError()):
            self.assertIsNone(monitor.snapshot()['cpu_percent'])
            monitor._sampled -= 3
            self.assertEqual(monitor.snapshot()['cpu_percent'], 80.0)
            monitor._sampled -= 3
            failed = monitor.snapshot()
            self.assertIsNone(failed['memory_total_bytes'])
            self.assertIsNone(failed['cpu_percent'])
            self.assertIsNone(failed['disk_total_bytes'])

    def test_api_is_cached_private_and_has_no_paths(self):
        with TestClient(create_test_app()) as client:
            response = client.get('/system/status')
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.headers['cache-control'], 'no-store')
            self.assertNotIn('path', response.text)
            self.assertIn('sampled_at', response.json())

    def test_invalid_optional_configuration_fails_before_clients_are_allocated(self):
        with patch.dict('os.environ', {'JARVIS_PIPER_LENGTH_SCALE': 'invalid'}), \
                patch('backend.main.GoogleIntegrations') as google:
            with self.assertRaises(ValueError), TestClient(create_test_app()):
                pass
            google.assert_not_called()


class CancellationTests(unittest.IsolatedAsyncioTestCase):
    async def test_password_check_does_not_block_event_loop_or_queue_logins(self):
        entered, release = threading.Event(), threading.Event()

        def check(*_):
            entered.set()
            release.wait(2)
            return {'session': 'synthetic-session', 'proof': 'synthetic-proof'}

        request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(
            login_lock=asyncio.Lock(), access=SimpleNamespace(login=check))), cookies={},
            state=SimpleNamespace(secure_remote=False))
        body = Login(username='owner', password='synthetic-password', device_name='Test')
        task = asyncio.create_task(login(body, request))
        try:
            for _ in range(100):
                if entered.is_set():
                    break
                await asyncio.sleep(.001)
            self.assertTrue(entered.is_set())
            self.assertFalse(task.done())
            with self.assertRaises(ToolError) as error:
                await login(body, request)
            self.assertEqual(error.exception.status, 429)
        finally:
            release.set()
            await task

    async def test_policy_revocation_and_shutdown_cancel_async_workers(self):
        with tempfile.TemporaryDirectory() as directory:
            registry = ToolRegistry(Path(directory) / 'audit.jsonl')
            entered = asyncio.Event()
            stopped = asyncio.Event()

            async def handler(_):
                entered.set()
                try:
                    await asyncio.Event().wait()
                finally:
                    stopped.set()

            registry.productivity_handler = handler
            for shutdown in (False, True):
                entered.clear(); stopped.clear()
                registry.configure(True, [], [], [])
                job = registry.propose('productivity_overview', {'day': '2026-12-02', 'utc_offset_minutes': 0})
                await registry.execute(job['id'])
                await asyncio.wait_for(entered.wait(), 1)
                registry.close() if shutdown else registry.configure(False, [], [], [])
                await asyncio.wait_for(stopped.wait(), 1)
                await asyncio.gather(*list(registry.tasks), return_exceptions=True)
                self.assertEqual(registry.view(job['id'])['status'], 'cancelled')
                self.assertTrue(any(item['status'] == 'cancelled' for item in registry.events))
