"""End-to-end local productivity tests with synthetic, explicitly attributed sources."""

import asyncio
from datetime import datetime, timezone
from pathlib import Path
import tempfile
import unittest

from fastapi.testclient import TestClient

from backend.config import Settings
from backend.tests.support import create_test_app as create_app
from backend.memory.manager import MemoryManager
from backend.productivity.commands import interpret
from backend.productivity.models import DayRequest, ProductivitySettings, TaskInput
from backend.productivity.service import ProductivityService
from backend.productivity.store import ProductivityStore
from backend.tests.test_google_integrations import MemoryStore
from backend.tests.test_tools import SelectionProvider
from backend.tools.registry import ToolRegistry, ToolError


class SourceAuth:
    def __init__(self):
        self.settings = {name: {'revision': 1, 'enabled': True} for name in ['calendar', 'classroom', 'gmail']}


class CalendarSource:
    def __init__(self):
        self.fail = False
        self.events = [{'id': 'meeting', 'summary': 'Synthetic class meeting', 'start': {'dateTime': '2026-12-01T10:00:00-07:00'}, 'end': {'dateTime': '2026-12-01T11:00:00-07:00'}}]
        self.calls = []

    async def range_events(self, start, end, page=None):
        self.calls.append((start, end, page))
        if self.fail:
            raise ToolError('Calendar service unavailable.', 503)
        return {'events': self.events, 'next_page_token': None}


class ClassroomSource:
    async def courses(self):
        return {'courses': [{'id': 'robotics', 'name': 'Synthetic Robotics'}, {'id': 'science', 'name': 'Synthetic Science'}]}

    async def assignments(self, course_id, page=None):
        if course_id == 'science':
            return {'assignments': [{'id': 'lab', 'title': 'Synthetic lab observation'}]}
        return {'assignments': [{'id': 'design', 'title': 'Synthetic robot design', 'dueDate': {'year': 2026, 'month': 12, 'day': 1}, 'dueTime': {'hours': 23}}]}


class GoogleSources:
    def __init__(self):
        self.auth = SourceAuth()
        self.adapters = {'calendar': CalendarSource(), 'classroom': ClassroomSource()}


class ProductivityTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.base = Path(self.temp.name)
        self.store = ProductivityStore(self.base / 'productivity.sqlite3')
        self.memory = MemoryManager(self.base / 'memory.sqlite3')
        self.google = GoogleSources()
        self.service = ProductivityService(self.store, self.google, self.memory, datetime(2026, 12, 1, 15, tzinfo=timezone.utc))
        self.store.configure(ProductivitySettings(enabled=True, use_calendar=True, use_classroom=True, use_memory=True, approved=True))
        self.day = DayRequest(day='2026-12-01', utc_offset_minutes=-420)

    async def asyncTearDown(self):
        self.temp.cleanup()

    async def test_full_task_project_source_schedule_completion_and_restart(self):
        self.memory.configure(True, False, True)
        memory = self.memory.save('project', 'Synthetic research project', True)
        project = self.service.import_project(memory['id'], True)
        task = self.store.add_task(TaskInput(title='Review source notes', due_at='2026-12-01', project_id=project['id'], estimated_minutes=60, approved=True))
        overview = await self.service.overview(self.day)
        self.assertEqual(overview['sources']['calendar']['status'], 'available')
        self.assertEqual(overview['classes'][0]['name'], 'Synthetic Robotics')
        self.assertIsNone(overview['classes'][1]['assignments'][0]['due_at'])
        self.assertEqual(overview['projects'][0]['progress_percent'], 0)
        self.assertIn('Classroom completion is unknown', overview['summary'])
        for block in overview['schedule']['blocks']:
            a = datetime.fromisoformat(block['start'])
            b = datetime.fromisoformat(block['end'])
            self.assertFalse(a.hour < 11 and b.hour > 10)
        self.store.complete(task['id'], True, True)
        reopened = ProductivityStore(self.store.path)
        self.assertTrue(reopened.tasks()[0]['completed'])
        self.assertEqual(reopened.projects()[0]['progress_percent'], 100)
        self.assertEqual(self.memory.list_memories()[0]['content'], 'Synthetic research project')

    async def test_defaults_do_not_create_database_or_fetch_sources(self):
        store = ProductivityStore(self.base / 'missing.sqlite3')
        self.assertFalse(store.settings()['enabled'])
        self.assertFalse(store.path.exists())
        with self.assertRaises(ToolError):
            await ProductivityService(store, self.google, self.memory).overview(self.day)
        self.assertFalse(self.google.adapters['calendar'].calls)

    async def test_missing_sources_are_explicit_and_schedule_provisional(self):
        self.google.adapters['calendar'].fail = True
        value = await self.service.overview(self.day)
        self.assertEqual(value['sources']['calendar']['status'], 'unavailable')
        self.assertFalse(value['events'])
        self.assertTrue(value['schedule']['provisional'])
        self.assertEqual(value['sources']['memory']['status'], 'unavailable')
        self.assertEqual(value['sources']['gmail']['status'], 'not_used')

    async def test_approval_sensitive_guard_duplicates_and_unknown_progress(self):
        with self.assertRaises(ToolError):
            self.store.add_task(TaskInput(title='Synthetic task', approved=False))
        with self.assertRaises(ToolError):
            self.store.add_task(TaskInput(title='password: synthetic-private-value', approved=True))
        first = self.store.add_task(TaskInput(title='Synthetic task', approved=True))
        second = self.store.add_task(TaskInput(title='synthetic task.', approved=True))
        self.assertEqual(first['id'], second['id'])
        self.store.add_project('Empty project', True)
        self.assertIsNone(self.store.projects()[0]['progress_percent'])

    async def test_assignment_import_preserves_source_deduplicates_and_never_submits(self):
        overview = await self.service.overview(self.day)
        assignment = overview['classes'][0]['assignments'][0]
        first = self.service.import_assignment(overview['id'], assignment['id'], True)
        second = self.service.import_assignment(overview['id'], assignment['id'], True)
        self.assertEqual(first['id'], second['id'])
        self.assertEqual(first['due_at'], assignment['due_at'])
        self.store.complete(first['id'], True, True)
        refreshed = await self.service.overview(self.day)
        self.assertFalse(any(item['id'] == assignment['id'] for item in refreshed['prioritized']))
        self.assertEqual(refreshed['classes'][0]['assignments'][0]['completion'], 'unknown')
        with self.assertRaises(ToolError):
            self.service.import_assignment(overview['id'], 'invented-assignment', True)

    async def test_source_revocation_blocks_cached_import(self):
        overview = await self.service.overview(self.day)
        self.google.auth.settings['classroom']['revision'] += 1
        with self.assertRaises(ToolError):
            self.service.import_assignment(overview['id'], overview['classes'][0]['assignments'][0]['id'], True)

    async def test_long_source_title_is_rejected_without_silent_truncation(self):
        overview = await self.service.overview(self.day)
        item = overview['classes'][0]['assignments'][0]
        item['title'] = 'x' * 301
        with self.assertRaises(ToolError) as error:
            self.service.import_assignment(overview['id'], item['id'], True)
        self.assertEqual(error.exception.status, 422)
        self.assertFalse(self.store.tasks())

    async def test_disabled_source_selection_does_not_fetch(self):
        self.store.configure(ProductivitySettings(enabled=True, approved=True))
        value = await self.service.overview(self.day)
        self.assertEqual(value['sources']['calendar']['status'], 'not_selected')
        self.assertFalse(self.google.adapters['calendar'].calls)
        self.assertFalse(value['events'])
        self.assertFalse(value['classes'])

    async def test_all_day_event_blocks_suggested_work_without_fabricated_slots(self):
        self.google.adapters['calendar'].events = [{'id': 'all-day', 'start': {'date': '2026-12-01'}, 'end': {'date': '2026-12-02'}}]
        self.store.add_task(TaskInput(title='Read chapter', approved=True))
        value = await self.service.overview(self.day)
        self.assertFalse(value['schedule']['blocks'])
        self.assertTrue(value['schedule']['unscheduled'])

    async def test_date_only_deadline_stays_unknown_time_and_offsets_respected(self):
        self.store.add_task(TaskInput(title='Local midnight task', due_at='2026-12-02T02:00:00Z', approved=True))
        value = await self.service.overview(self.day)
        entry = next(item for item in value['prioritized'] if item['source'] == 'local')
        self.assertIn('Due on selected day', entry['priority_reason'])
        self.assertEqual(self.google.adapters['calendar'].calls[0][0], '2026-12-01T00:00:00-07:00')

    async def test_disable_blocks_writes_and_preserves_existing_data(self):
        self.store.add_task(TaskInput(title='Saved task', approved=True))
        self.store.configure(ProductivitySettings(enabled=False, approved=True))
        with self.assertRaises(ToolError):
            self.store.add_task(TaskInput(title='Must not be saved', approved=True))
        self.store.configure(ProductivitySettings(enabled=True, approved=True))
        self.assertEqual(len(self.store.tasks()), 1)

    async def test_productivity_runs_inside_existing_automation_with_verification(self):
        from backend.automation.engine import AutomationEngine
        from backend.automation.models import WorkflowPlan
        registry = ToolRegistry(self.base / 'audit.jsonl')
        registry.productivity_handler = self.service.overview
        registry.configure(True, [], [], [])
        engine = AutomationEngine(registry, self.base / 'history.jsonl')
        engine.configure(True, ['productivity_overview'], True)
        plan = engine.create(WorkflowPlan(outcome='Read actual productivity data', steps=[{'tool': 'productivity_overview', 'arguments': self.day.model_dump()}]))
        await engine.start(plan['id'])
        await asyncio.gather(*list(engine.tasks))
        result = engine.view(plan['id'])
        self.assertEqual(result['status'], 'completed')
        self.assertTrue(result['steps'][0]['verification']['passed'])
        self.assertNotIn('Synthetic Robotics', (self.base / 'history.jsonl').read_text())
        await engine.close()

    def test_voice_intents_do_not_guess_or_write(self):
        cases = {'JARVIS, what do I have to do today?': 'overview', 'Show me my upcoming assignments.': 'assignments',
                 'Organize my schedule for tomorrow.': 'schedule', 'Give me an overview of my projects.': 'projects',
                 'Add this to my task list.': 'clarify', 'Add Read chapter three to my task list.': 'add_task', 'Hello': 'unhandled'}
        for text, intent in cases.items():
            self.assertEqual(interpret(text)['intent'], intent)
        self.assertEqual(self.store.tasks(), [])


class ProductivityAPITests(unittest.TestCase):
    def setUp(self):
        self.temp = self.enterContext(tempfile.TemporaryDirectory())
        base = Path(self.temp)
        self.store = ProductivityStore(base / 'productivity.sqlite3')
        self.memory = MemoryManager(base / 'memory.sqlite3')
        self.client = self.enterContext(TestClient(create_app(Settings(), SelectionProvider(), memory=self.memory, productivity=self.store), base_url='http://127.0.0.1:8000'))
        self.headers = {'X-Jarvis-Tool-Token': self.client.get('/tools/session').json()['token']}

    def test_api_approval_completion_no_store_and_restart(self):
        self.assertEqual(self.client.get('/productivity/settings').status_code, 403)
        response = self.client.get('/productivity/settings', headers=self.headers)
        self.assertEqual(response.headers['cache-control'], 'no-store')
        self.assertFalse(response.json()['enabled'])
        self.client.put('/productivity/settings', headers=self.headers, json={'enabled': True, 'approved': True})
        self.assertEqual(self.client.post('/productivity/tasks', headers=self.headers, json={'title': 'Test', 'approved': False}).status_code, 403)
        response = self.client.post('/productivity/tasks', headers=self.headers, json={'title': 'Synthetic API task', 'approved': True})
        task_id = response.json()['id']
        self.assertEqual(self.client.put(f'/productivity/tasks/{task_id}/completion', headers=self.headers, json={'completed': True, 'approved': True}).status_code, 200)
        overview = self.client.post('/productivity/overview', headers=self.headers, json={}).json()
        self.assertTrue(overview['tasks'][0]['completed'])
        self.assertTrue(ProductivityStore(self.store.path).tasks()[0]['completed'])
        self.assertFalse(self.memory.path.exists())

    def test_voice_add_command_returns_draft_and_ambiguous_this_clarifies(self):
        for text in ['Add Read chapter three to my task list', 'Add this to my task list']:
            response = self.client.post('/productivity/command', headers=self.headers, json={'text': text})
            self.assertEqual(response.status_code, 200)
        self.assertFalse(self.store.path.exists())

    def test_actual_unconnected_google_sources_report_unavailable(self):
        self.client.put('/productivity/settings', headers=self.headers, json={'enabled': True, 'use_calendar': True, 'use_classroom': True, 'use_memory': True, 'approved': True})
        data = self.client.post('/productivity/overview', headers=self.headers, json={}).json()
        self.assertEqual(data['sources']['calendar']['status'], 'unavailable')
        self.assertEqual(data['sources']['classroom']['status'], 'unavailable')
        self.assertEqual(data['sources']['memory']['status'], 'unavailable')
        self.assertFalse(data['events'])
        self.assertFalse(data['classes'])
        self.assertFalse(data['prioritized'])


if __name__ == '__main__':
    unittest.main()
