"""Bounded, permission-aware snapshots. No fabricated records or automatic imports."""

import asyncio
from datetime import datetime, time, timedelta, timezone
import sqlite3
import time as clock
from uuid import uuid4
from pydantic import ValidationError

from backend.memory.manager import MemoryError
from backend.productivity.models import TaskInput
from backend.productivity.planner import due_date, prioritize, schedule
from backend.tools.registry import ToolError


class ProductivityService:
    def __init__(self, store, google, memory, now=None):
        self.store, self.google, self.memory, self.now = store, google, memory, now
        self.snapshots = {}

    async def overview(self, request):
        self.store.require()
        settings = self.store.settings()
        day, tz, current = request.dates(self.now)
        if abs((day - current.date()).days) > 90:
            raise ToolError('Choose a date within 90 days of today.', 422)
        revisions = {name: value['revision'] for name, value in self.google.auth.settings.items()}
        sources = {'local': {'status': 'available', 'detail': 'Explicitly saved local tasks and projects'},
                   'gmail': {'status': 'not_used', 'detail': 'Email is not automatically scanned for deadlines.'}}
        events, classes, saved_projects = [], [], []

        async def calendar():
            if not settings['use_calendar']:
                sources['calendar'] = {'status': 'not_selected', 'detail': 'Calendar overview access not selected.'}
                return
            try:
                start = datetime.combine(day, time.min, tz)
                end = start + timedelta(days=8)
                page = None
                for _ in range(3):
                    data = await self.google.adapters['calendar'].range_events(start.isoformat(), end.isoformat(), page)
                    events.extend(data['events'])
                    page = data.get('next_page_token')
                    if not page:
                        break
                sources['calendar'] = {'status': 'partial' if page else 'available', 'detail': 'Primary calendar: selected day plus seven days; at most 150 events.'}
            except ToolError as exc:
                events.clear()
                sources['calendar'] = {'status': 'unavailable', 'detail': str(exc)}

        async def classroom():
            if not settings['use_classroom']:
                sources['classroom'] = {'status': 'not_selected', 'detail': 'Classroom overview access not selected.'}
                return
            try:
                data = await self.google.adapters['classroom'].courses()
                courses = data['courses'][:20]
                partial = bool(data.get('next_page_token')) or len(data['courses']) > 20
                semaphore = asyncio.Semaphore(4)
                async def course(record):
                    async with semaphore:
                        try:
                            assignments, page = [], None
                            for _ in range(2):
                                work = await self.google.adapters['classroom'].assignments(record['id'], page)
                                assignments.extend(work['assignments'])
                                page = work.get('next_page_token')
                                if not page:
                                    break
                            return {'id': record['id'], 'name': record['name'], 'assignments': [self.assignment(item, record) for item in assignments],
                                    'status': 'partial' if page else 'available', 'detail': 'Completion/submission status is not available from these scopes.'}
                        except ToolError as exc:
                            return {'id': record['id'], 'name': record['name'], 'assignments': [], 'status': 'unavailable', 'detail': str(exc)}
                classes.extend(await asyncio.gather(*(course(record) for record in courses)))
                sources['classroom'] = {'status': 'partial' if partial or any(item['status'] != 'available' for item in classes) else 'available',
                    'detail': 'At most 20 courses and 100 published coursework items per class; completion is unknown.'}
            except ToolError as exc:
                classes.clear()
                sources['classroom'] = {'status': 'unavailable', 'detail': str(exc)}

        async def bounded(name, action):
            try:
                async with asyncio.timeout(15):
                    await action()
            except TimeoutError:
                if name == 'calendar':
                    events.clear()
                else:
                    classes.clear()
                sources[name] = {'status': 'unavailable', 'detail': 'Source query timed out; no complete result is available.'}
            except Exception:
                if name == 'calendar':
                    events.clear()
                else:
                    classes.clear()
                sources[name] = {'status': 'unavailable', 'detail': 'Source returned invalid or unavailable data.'}
        await asyncio.gather(bounded('calendar', calendar), bounded('classroom', classroom))
        if settings['use_memory']:
            try:
                if not self.memory.settings()['enabled']:
                    raise ToolError('Saved memory is disabled.')
                saved_projects = [item for item in self.memory.list_memories() if item['kind'] == 'project'][:100]
                sources['memory'] = {'status': 'available', 'detail': 'Approved saved project references; no progress inferred from text.'}
            except (ToolError, MemoryError, sqlite3.Error):
                sources['memory'] = {'status': 'unavailable', 'detail': 'Saved project memory is disabled or unavailable.'}
        else:
            sources['memory'] = {'status': 'not_selected', 'detail': 'Approved project-memory access not selected.'}
        if self.store.settings() != settings:
            raise ToolError('Productivity permissions changed during refresh. Request a fresh overview.', 409)
        for name in ('calendar', 'classroom'):
            if self.google.auth.settings[name]['revision'] != revisions[name]:
                if name == 'calendar':
                    events.clear()
                else:
                    classes.clear()
                sources[name] = {'status': 'unavailable', 'detail': 'Integration permissions changed; refresh again.'}
        if settings['use_memory'] and not self.memory.settings()['enabled']:
            saved_projects = []
            sources['memory'] = {'status': 'unavailable', 'detail': 'Memory was disabled during refresh.'}
        tasks, projects = self.store.tasks(), self.store.projects()
        linked = {item['source_key'] for item in tasks if item['source_key']}
        candidates = [{'id': f"local:{item['id']}", 'local_id': item['id'], 'title': item['title'], 'due_at': item['due_at'],
                       'priority': item['priority'], 'estimated_minutes': item['estimated_minutes'], 'source': 'local'} for item in tasks if not item['completed']]
        assignments = [item for group in classes for item in group['assignments']]
        candidates += [item for item in assignments if item['id'] not in linked]
        ranked = prioritize(candidates, day, tz)
        deadline_items = [item for item in ranked if due_date(item.get('due_at'), tz) and due_date(item['due_at'], tz) <= day + timedelta(days=7)]
        relevant = [item for item in ranked if not due_date(item.get('due_at'), tz) or due_date(item['due_at'], tz) <= day + timedelta(days=7)]
        snapshot = {'id': str(uuid4()), 'day': day.isoformat(), 'generated_at': current.isoformat(), 'sources': sources,
                    'tasks': tasks, 'projects': projects, 'saved_projects': saved_projects, 'classes': classes,
                    'events': events, 'prioritized': ranked[:200], 'deadlines': deadline_items[:200],
                    'schedule': schedule(relevant, events, request, sources['calendar']['status'] == 'available', self.now)}
        unavailable = [name for name, source in sources.items() if name != 'gmail' and source['status'] != 'available']
        due_today = sum(due_date(item.get('due_at'), tz) == day for item in ranked)
        snapshot['summary'] = (f"Overview for {day.isoformat()}: {sum(not item['completed'] for item in tasks)} open local tasks, "
            f"{due_today} retrieved responsibilities with a due date on this day, {len(events)} calendar events in the eight-day view, "
            f"and {len(projects)} tracked projects. Classroom completion is unknown. "
            + ('Unavailable, partial or unselected sources: ' + ', '.join(unavailable) + '.' if unavailable else 'All selected overview sources returned data.'))
        if ranked:
            snapshot['summary'] += ' First retrieved candidates: ' + '; '.join(item['title'][:160] + ' (' + item['source'] + ', due ' + (item.get('due_at') or 'unknown') + ')' for item in ranked[:5]) + '.'
        # Cache only short-lived snapshots for explicit, provenance-preserving assignment imports.
        self.snapshots = {key: value for key, value in self.snapshots.items() if clock.monotonic() - value[0] < 300}
        if len(self.snapshots) >= 5:
            self.snapshots.pop(next(iter(self.snapshots)))
        self.snapshots[snapshot['id']] = (clock.monotonic(), snapshot, revisions)
        return snapshot

    @staticmethod
    def assignment(item, course):
        due = None
        try:
            if item.get('dueDate'):
                d, t = item['dueDate'], item.get('dueTime')
                value = datetime(d['year'], d['month'], d['day'], tzinfo=timezone.utc)
                due = value.replace(hour=t.get('hours', 0), minute=t.get('minutes', 0), second=t.get('seconds', 0)).isoformat() if t is not None else value.date().isoformat()
        except (ValueError, KeyError, TypeError):
            due = None
        return {'id': f"classroom:{course['id']}:{item['id']}", 'title': item['title'], 'course': course['name'],
                'due_at': due, 'source': 'classroom', 'completion': 'unknown', 'priority': 'normal', 'estimated_minutes': 30}

    def import_assignment(self, snapshot_id, assignment_id, approved):
        self.store.require()
        cached = self.snapshots.get(snapshot_id)
        if not cached or clock.monotonic() - cached[0] > 300:
            raise ToolError('Overview expired. Refresh before saving a source assignment.', 409)
        if not self.store.settings()['use_classroom'] or not self.google.auth.settings['classroom']['enabled'] or self.google.auth.settings['classroom']['revision'] != cached[2]['classroom']:
            raise ToolError('Classroom permission changed. Refresh before importing.', 409)
        item = next((item for group in cached[1]['classes'] for item in group['assignments'] if item['id'] == assignment_id), None)
        if item is None:
            raise ToolError('Assignment is not present in this actual source snapshot.', 404)
        try:
            value = TaskInput(title=item['title'], due_at=item['due_at'], approved=approved)
        except ValidationError:
            raise ToolError('This source record exceeds local task limits. Create a shorter manual task (300-character title maximum); no task was saved.', 422)
        return self.store.add_task(value, item['id'])

    def import_project(self, memory_id, approved):
        self.store.require()
        if not self.store.settings()['use_memory'] or not self.memory.settings()['enabled']:
            raise ToolError('Approved project memory is not enabled for productivity.', 403)
        item = next((item for item in self.memory.list_memories() if item['id'] == memory_id and item['kind'] == 'project'), None)
        if item is None:
            raise ToolError('Approved saved project not found.', 404)
        return self.store.add_project(item['content'], approved, memory_id)
