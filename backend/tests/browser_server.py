"""Isolated loopback test fixtures; never used by the normal JARVIS launcher."""
import argparse
from pathlib import Path
import tempfile
import time
import os
import uvicorn
from backend.config import Settings
from backend.main import create_app
from backend.tests.support import create_test_app
from backend.security.store import AccessStore, digest
from backend.security.transport import RemoteSettings
from backend.security.conversations import ConversationStore
from backend.memory.manager import MemoryManager
from backend.productivity.store import ProductivityStore
from backend.tools.registry import ToolRegistry
from backend.tests.test_chat import TestProvider


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--secure', action='store_true')
    args = parser.parse_args()
    port = 18001 if args.secure else int(os.environ.get('JARVIS_PORT', '18000'))
    with tempfile.TemporaryDirectory() as directory:
        base = Path(directory)
        factory = create_app if args.secure else create_test_app
        extra = {}
        if args.secure:
            access = AccessStore(base / 'access.sqlite3')
            access.setup('BrowserTestOwner', 'synthetic-browser-password-only')
            with access.db(True) as db:
                db.execute('UPDATE owner SET bootstrap=?,bootstrap_expiry=?', (digest('synthetic-browser-device-code'), time.time() + 900))
            extra = {'access': access, 'provider': TestProvider()}
        # Restart regression may specify its own isolated memory database.
        memory_path = Path(os.environ.get('JARVIS_MEMORY_DB', str(base / 'memory.sqlite3')))
        app = factory(Settings(port=port), memory=MemoryManager(memory_path), tools=ToolRegistry(base / 'audit.jsonl'),
                      remote=RemoteSettings(),
                      productivity=ProductivityStore(base / 'productivity.sqlite3'),
                      conversations=ConversationStore(base / 'conversations.sqlite3'), **extra)
        uvicorn.run(app, host='127.0.0.1', port=port, log_level='warning', proxy_headers=False)


if __name__ == '__main__':
    main()
