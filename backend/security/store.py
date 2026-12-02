"""Single-owner credentials, hashed browser/session secrets and revocable device records."""

from contextlib import closing, contextmanager
import hashlib
import hmac
from pathlib import Path
import secrets
import sqlite3
import threading
import time
from uuid import uuid4

from backend.tools.registry import ToolError

DEFAULT_AUTH_DB = Path(__file__).resolve().parents[2] / 'data' / 'access.sqlite3'
SCHEMA = '''
CREATE TABLE IF NOT EXISTS owner(id INTEGER PRIMARY KEY CHECK(id=1), username TEXT NOT NULL,
 salt BLOB NOT NULL, password BLOB NOT NULL, bootstrap TEXT NOT NULL, bootstrap_expiry REAL NOT NULL);
CREATE TABLE IF NOT EXISTS devices(id TEXT PRIMARY KEY, name TEXT NOT NULL, proof TEXT NOT NULL UNIQUE,
 status TEXT NOT NULL, created REAL NOT NULL, last_seen REAL NOT NULL);
CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY, device_id TEXT NOT NULL REFERENCES devices(id), expires REAL NOT NULL);
CREATE TABLE IF NOT EXISTS attempts(created REAL NOT NULL);
'''


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def password_hash(password, salt):
    return hashlib.scrypt(password.encode('utf-8'), salt=salt, n=131072, r=8, p=1, maxmem=256 * 1024 * 1024, dklen=32)


def csrf_for(token):
    return hashlib.sha256(('jarvis-csrf:' + token).encode()).hexdigest()


class AccessStore:
    def __init__(self, path=DEFAULT_AUTH_DB):
        self.path = Path(path)
        self.lock = threading.RLock()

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
            db.execute('PRAGMA secure_delete=ON')
            if write:
                db.executescript(SCHEMA)
                db.execute('BEGIN IMMEDIATE')
            with db:
                yield db

    def configured(self):
        with self.db() as db:
            return bool(db and db.execute('SELECT 1 FROM owner WHERE id=1').fetchone())

    def setup(self, username, password):
        if not 1 <= len(username.strip()) <= 64 or not username.isascii() or not username.replace('_', '').replace('-', '').isalnum():
            raise ToolError('Use an ASCII owner name of 1–64 letters, digits, hyphens or underscores.', 422)
        if not 14 <= len(password) <= 128:
            raise ToolError('Use an owner password of 14–128 characters.', 422)
        salt, code = secrets.token_bytes(16), secrets.token_urlsafe(32)
        derived = password_hash(password, salt)
        with self.lock, self.db(True) as db:
            if db.execute('SELECT 1 FROM owner').fetchone():
                raise ToolError('An owner already exists. Setup will not overwrite credentials.', 409)
            db.execute('INSERT INTO owner VALUES(1,?,?,?,?,?)', (username, salt, derived, digest(code), time.time() + 900))
        return code

    def new_bootstrap(self):
        """Local CLI recovery: issue one short-lived approval code without changing the password."""
        code = secrets.token_urlsafe(32)
        with self.lock, self.db(True) as db:
            if not db.execute('SELECT 1 FROM owner').fetchone():
                raise ToolError('Set up the owner first.', 409)
            db.execute('UPDATE owner SET bootstrap=?,bootstrap_expiry=? WHERE id=1', (digest(code), time.time() + 900))
        return code

    def login(self, username, password, name, device_proof='', bootstrap=''):
        if not self.configured():
            raise ToolError('Owner setup is required on the central computer.', 503)
        if not 1 <= len(name.strip()) <= 80 or any(ord(c) < 32 for c in name):
            raise ToolError('Choose a device name of 1–80 printable characters.', 422)
        now = time.time()
        # Serialize memory-heavy scrypt, and persist rate limits across restarts.
        with self.lock:
            with self.db(True) as db:
                db.execute('DELETE FROM attempts WHERE created<?', (now - 300,))
                if db.execute('SELECT count(*) FROM attempts').fetchone()[0] >= 10:
                    raise ToolError('Too many login attempts. Wait five minutes and retry.', 429)
                db.execute('INSERT INTO attempts VALUES(?)', (now,))
                owner = dict(db.execute('SELECT * FROM owner WHERE id=1').fetchone())
            derived = password_hash(password, owner['salt'])
            if not hmac.compare_digest(derived, owner['password']) or not hmac.compare_digest(username, owner['username']):
                raise ToolError('Owner credentials were not accepted.', 401)
            with self.db(True) as db:
                device = db.execute('SELECT * FROM devices WHERE proof=?', (digest(device_proof),)).fetchone() if device_proof else None
                valid_code = bool(bootstrap and owner['bootstrap_expiry'] > now and hmac.compare_digest(digest(bootstrap), owner['bootstrap']))
                if bootstrap and not valid_code:
                    raise ToolError('The one-time authorization code is invalid or expired.', 403)
                if device and device['status'] == 'revoked':
                    raise ToolError('This device has been revoked. A new registration requires approval.', 403)
                if device is None:
                    if db.execute('SELECT count(*) FROM devices').fetchone()[0] >= 100:
                        raise ToolError('Device registration limit reached. Use an existing authorized device.', 409)
                    proof = secrets.token_urlsafe(32)
                    identifier = str(uuid4())
                    db.execute('INSERT INTO devices VALUES(?,?,?,?,?,?)', (identifier, name.strip(), digest(proof), 'approved' if valid_code else 'pending', now, now))
                else:
                    identifier, proof = device['id'], device_proof
                    if valid_code:
                        db.execute("UPDATE devices SET status='approved' WHERE id=?", (identifier,))
                if valid_code:
                    # Consume once, atomically, including concurrent login attempts.
                    changed = db.execute('UPDATE owner SET bootstrap=?,bootstrap_expiry=0 WHERE bootstrap=? AND bootstrap_expiry>?', ('', digest(bootstrap), now)).rowcount
                    if not changed:
                        raise ToolError('The authorization code was already used.', 403)
                session = secrets.token_urlsafe(32)
                db.execute('DELETE FROM sessions WHERE expires<? OR device_id=?', (now, identifier))
                db.execute('INSERT INTO sessions VALUES(?,?,?)', (digest(session), identifier, now + 43200))
                db.execute('UPDATE devices SET last_seen=? WHERE id=?', (now, identifier))
        return {'session': session, 'proof': proof}

    def identity(self, session, device_proof):
        if not session or not device_proof:
            return None
        with self.db() as db:
            row = db.execute('''SELECT d.id,d.name,d.status,s.expires FROM sessions s JOIN devices d ON s.device_id=d.id
                WHERE s.token=? AND d.proof=? AND s.expires>?''', (digest(session), digest(device_proof), time.time())).fetchone() if db else None
            return dict(row) if row else None

    def devices(self):
        with self.db() as db:
            return [dict(row) for row in db.execute('SELECT id,name,status,created,last_seen FROM devices ORDER BY created DESC')] if db else []

    def change_device(self, identifier, approved):
        with self.lock, self.db(True) as db:
            if not db.execute('SELECT 1 FROM devices WHERE id=?', (identifier,)).fetchone():
                raise ToolError('Device not found.', 404)
            db.execute('UPDATE devices SET status=? WHERE id=?', ('approved' if approved else 'revoked', identifier))
            if not approved:
                db.execute('DELETE FROM sessions WHERE device_id=?', (identifier,))

    def logout(self, session):
        if self.path.exists():
            with self.db(True) as db:
                db.execute('DELETE FROM sessions WHERE token=?', (digest(session),))
