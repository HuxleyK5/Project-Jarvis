"""Separate opt-in SQLite task store. Never silently saves fetched Google content."""

from contextlib import closing, contextmanager
from datetime import datetime, timezone
import sqlite3
from pathlib import Path

from backend.memory.privacy import normalize, sensitive
from backend.tools.registry import ToolError

SCHEMA = '''
CREATE TABLE IF NOT EXISTS settings(id INTEGER PRIMARY KEY CHECK(id=1), enabled INTEGER NOT NULL,
 use_calendar INTEGER NOT NULL, use_classroom INTEGER NOT NULL, use_memory INTEGER NOT NULL);
INSERT OR IGNORE INTO settings VALUES(1,0,0,0,0);
CREATE TABLE IF NOT EXISTS projects(id INTEGER PRIMARY KEY, name TEXT NOT NULL, normalized TEXT NOT NULL UNIQUE,
 memory_id INTEGER UNIQUE, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS tasks(id INTEGER PRIMARY KEY, title TEXT NOT NULL, due_at TEXT, priority TEXT NOT NULL,
 estimated_minutes INTEGER NOT NULL, project_id INTEGER REFERENCES projects(id), completed INTEGER NOT NULL DEFAULT 0,
 source_key TEXT UNIQUE, fingerprint TEXT NOT NULL UNIQUE, created_at TEXT NOT NULL);
'''


class ProductivityStore:
    def __init__(self, path: Path, allowed=True):
        self.path, self.allowed = Path(path), allowed

    @contextmanager
    def database(self, write=False):
        if not self.path.exists() and not write:
            yield None
            return
        if write:
            self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path, timeout=5)) as db:
            db.row_factory = sqlite3.Row
            db.execute('PRAGMA foreign_keys=ON')
            if write:
                db.executescript(SCHEMA)
                db.execute('BEGIN IMMEDIATE')
            with db:
                yield db

    def settings(self):
        with self.database() as db:
            row = db.execute('SELECT * FROM settings WHERE id=1').fetchone() if db else None
            return {key: bool(row and row[key]) and self.allowed for key in ['enabled', 'use_calendar', 'use_classroom', 'use_memory']} | {'allowed': self.allowed}

    def configure(self, value):
        if not value.approved:
            raise ToolError('Approve local productivity storage and selected data sources first.', 403)
        if value.enabled and not self.allowed:
            raise ToolError('Productivity storage is disabled by backend policy.', 403)
        with self.database(True) as db:
            db.execute('UPDATE settings SET enabled=?,use_calendar=?,use_classroom=?,use_memory=? WHERE id=1',
                       (value.enabled, value.use_calendar, value.use_classroom, value.use_memory))
        return self.settings()

    def require(self):
        if not self.settings()['enabled']:
            raise ToolError('Productivity is disabled. Approve local storage in its controls first.', 403)

    @staticmethod
    def safe(text):
        if not text.strip() or sensitive(text):
            raise ToolError('Blank or potentially sensitive/authentication text cannot be saved as a productivity item.', 422)

    def tasks(self):
        self.require()
        with self.database() as db:
            return [dict(row) | {'completed': bool(row['completed'])} for row in db.execute('SELECT * FROM tasks ORDER BY id DESC LIMIT 1000')]

    def projects(self):
        self.require()
        with self.database() as db:
            rows = db.execute('''SELECT p.*,count(t.id) AS total,coalesce(sum(t.completed),0) AS completed
                FROM projects p LEFT JOIN tasks t ON t.project_id=p.id GROUP BY p.id ORDER BY p.id DESC LIMIT 200''').fetchall()
            return [dict(row) | {'progress_percent': round(100 * row['completed'] / row['total']) if row['total'] else None} for row in rows]

    def add_project(self, name, approved, memory_id=None):
        self.require()
        if not approved:
            raise ToolError('Approve saving this project locally.', 403)
        self.safe(name)
        with self.database(True) as db:
            if db.execute('SELECT count(*) FROM projects').fetchone()[0] >= 200:
                raise ToolError('The local project limit is 200.', 409)
            db.execute('INSERT OR IGNORE INTO projects(name,normalized,memory_id,created_at) VALUES(?,?,?,?)',
                       (name.strip()[:200], normalize(name[:200]), memory_id, datetime.now(timezone.utc).isoformat()))
            row = db.execute('SELECT * FROM projects WHERE normalized=? OR memory_id=?', (normalize(name[:200]), memory_id)).fetchone()
            return dict(row)

    def add_task(self, value, source_key=None):
        self.require()
        if not value.approved:
            raise ToolError('Approve saving this task locally.', 403)
        self.safe(value.title)
        fingerprint = normalize(value.title) + '|' + str(value.due_at) + '|' + str(value.project_id)
        with self.database(True) as db:
            if db.execute('SELECT count(*) FROM tasks').fetchone()[0] >= 1000:
                raise ToolError('The local task limit is 1000.', 409)
            if value.project_id and not db.execute('SELECT 1 FROM projects WHERE id=?', (value.project_id,)).fetchone():
                raise ToolError('Select an existing local project.', 422)
            db.execute('''INSERT OR IGNORE INTO tasks(title,due_at,priority,estimated_minutes,project_id,source_key,fingerprint,created_at)
                VALUES(?,?,?,?,?,?,?,?)''', (value.title.strip(), value.due_at, value.priority, value.estimated_minutes,
                value.project_id, source_key, fingerprint, datetime.now(timezone.utc).isoformat()))
            if source_key:
                db.execute('UPDATE tasks SET source_key=? WHERE fingerprint=? AND source_key IS NULL', (source_key, fingerprint))
            row = db.execute('SELECT * FROM tasks WHERE fingerprint=? OR source_key=?', (fingerprint, source_key)).fetchone()
            return dict(row) | {'completed': bool(row['completed'])}

    def complete(self, task_id, completed, approved):
        self.require()
        if not approved:
            raise ToolError('Confirm updating this local task.', 403)
        with self.database(True) as db:
            if not db.execute('SELECT 1 FROM tasks WHERE id=?', (task_id,)).fetchone():
                raise ToolError('Local task not found.', 404)
            db.execute('UPDATE tasks SET completed=? WHERE id=?', (completed, task_id))
        return {'id': task_id, 'completed': completed}
