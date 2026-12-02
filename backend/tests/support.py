"""Explicit legacy-test authentication double. Never selected by production configuration."""
from backend.main import create_app


class TestAccess:
    test_only = True

    def identity(self, session, proof):
        return {'id': 'synthetic-test-device', 'name': 'Test fixture', 'status': 'approved', 'expires': 9999999999}

    def configured(self):
        return True


def create_test_app(*args, **kwargs):
    kwargs.setdefault('access', TestAccess())
    return create_app(*args, **kwargs)
