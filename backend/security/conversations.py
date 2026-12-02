"""Opt-in central completed chat history, separate from approved long-term memories."""

from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path
import sqlite3
from uuid import uuid4
from backend.memory.privacy import sensitive
from backend.tools.registry import ToolError

SCHEMA = '''
CREATE TABLE IF NOT EXISTS sync_settings(id INTEGER PRIMARY KEY CHECK(id=1), enabled INTEGER NOT NULL);
INSERT OR IGNORE INTO sync_settings VALUES(1,0);
CREATE TABLE IF NOT EXISTS conversations(id TEXT PRIMARY KEY, title TEXT NOT NULL, revision INTEGER NOT NULL DEFAULT 0, created TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS exchanges(id INTEGER PRIMARY KEY, conversation_id TEXT NOT NULL REFERENCES conversations(id),
 request_id TEXT NOT NULL UNIQUE, user_text TEXT NOT NULL, assistant_text TEXT NOT NULL, created TEXT NOT NULL);
'''


class ConversationStore:
    def __init__(self, path: Path):
        self.path = path

    @contextmanager
    def db(self, write=False):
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

    def enabled(self):
        with self.db() as db:
            return bool(db and db.execute('SELECT enabled FROM sync_settings WHERE id=1').fetchone()[0])

    def configure(self, enabled, approved):
        if not approved:
            raise ToolError('Approve central conversation storage first.', 403)
        with self.db(True) as db:
            db.execute('UPDATE sync_settings SET enabled=? WHERE id=1', (enabled,))
        return {'enabled': enabled}

    def require(self):
        if not self.enabled():
            raise ToolError('Shared conversation storage is disabled.', 403)

    def create(self, title):
        self.require()
        if not title.strip() or sensitive(title):
            raise ToolError('Use a nonblank, nonsensitive conversation title.', 422)
        identifier = str(uuid4())
        with self.db(True) as db:
            if db.execute('SELECT count(*) FROM conversations').fetchone()[0] >= 100:
                raise ToolError('Shared conversation limit reached (100).', 409)
            db.execute('INSERT INTO conversations VALUES(?,?,0,?)', (identifier, title.strip(), datetime.now(timezone.utc).isoformat()))
        return self.view(identifier)

    def list(self):
        self.require()
        with self.db() as db:
            return [dict(row) for row in db.execute('SELECT * FROM conversations ORDER BY created DESC')]

    def view(self, identifier):
        self.require()
        with self.db() as db:
            row = db.execute('SELECT * FROM conversations WHERE id=?', (identifier,)).fetchone()
            if row is None:
                raise ToolError('Shared conversation not found.', 404)
            turns = db.execute('SELECT id,user_text,assistant_text,created FROM exchanges WHERE conversation_id=? ORDER BY id DESC LIMIT 100', (identifier,)).fetchall()
            return dict(row) | {'exchanges': [dict(item) for item in reversed(turns)], 'truncated': row['revision'] > 100}

    def context(self, identifier, revision, request_id, question):
        value = self.view(identifier)
        if value['revision'] != revision:
            raise ToolError('Conversation changed on another device. Refresh and review before sending again.', 409)
        if sensitive(question):
            raise ToolError('Potentially sensitive text cannot be sent into persistent shared history. Use a session-only conversation.', 422)
        with self.db() as db:
            if db.execute('SELECT 1 FROM exchanges WHERE request_id=?', (request_id,)).fetchone():
                raise ToolError('This shared request was already completed. Refresh instead of replaying it.', 409)
        selected = []
        size = len(question)
        for item in reversed(value['exchanges'][-10:]):
            if size + len(item['user_text']) + len(item['assistant_text']) > 30000:
                break
            selected = [{'role': 'user', 'content': item['user_text']}, {'role': 'assistant', 'content': item['assistant_text']}] + selected
            size += len(item['user_text']) + len(item['assistant_text'])
        return selected + [{'role': 'user', 'content': question}]

    def append(self, identifier, revision, request_id, question, answer):
        self.require()
        if sensitive(question) or sensitive(answer):
            return 'skipped_sensitive'
        if len(answer) > 16000:
            return 'skipped_oversized'
        with self.db(True) as db:
            if not db.execute('SELECT enabled FROM sync_settings').fetchone()[0]:
                return 'disabled'
            changed = db.execute('UPDATE conversations SET revision=revision+1 WHERE id=? AND revision=?', (identifier, revision)).rowcount
            if not changed:
                raise ToolError('Shared conversation changed. Refresh before retrying.', 409)
            if db.execute('SELECT count(*) FROM exchanges WHERE conversation_id=?', (identifier,)).fetchone()[0] >= 2000:
                raise ToolError('This shared conversation reached its 2000-exchange limit.', 409)
            db.execute('INSERT INTO exchanges(conversation_id,request_id,user_text,assistant_text,created) VALUES(?,?,?,?,?)',
                       (identifier, request_id, question, answer, datetime.now(timezone.utc).isoformat()))
        return 'saved'
