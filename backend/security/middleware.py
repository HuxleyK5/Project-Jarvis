"""Authenticate every HTTP API and WebSocket; normalize same-origin production /api paths."""

import secrets
from starlette.requests import HTTPConnection
from starlette.responses import JSONResponse
from starlette.datastructures import MutableHeaders
from backend.security.store import csrf_for
from backend.security.transport import connection
from backend.tools.registry import ToolError


class _AccessRevoked(Exception):
    """Internal control flow after a response is cleanly terminated."""


class AccessMiddleware:
    def __init__(self, app, store, remote, port):
        self.app, self.store, self.remote, self.port = app, store, remote, port

    async def __call__(self, scope, receive, send):
        if scope['type'] not in {'http', 'websocket'}:
            return await self.app(scope, receive, send)
        scope = dict(scope)
        if scope['path'].startswith('/api/'):
            scope['path'] = scope['path'][4:]
            scope['raw_path'] = scope['path'].encode()
        request = HTTPConnection(scope)
        path = scope['path']
        try:
            try:
                secure = connection(scope, self.remote, self.port, getattr(self.store, 'test_only', False))
            except ValueError:
                raise ToolError('Malformed connection origin or host.', 403)
            session = request.cookies.get('jarvis_session', '')
            proof = request.cookies.get('jarvis_device', '')
            identity = self.store.identity(session, proof)
            scope.setdefault('state', {}).update(identity=identity, secure_remote=secure)
            public = path in {'/auth/session', '/auth/login', '/auth/logout', '/'} or path.startswith('/assets/') or path == '/favicon.ico'
            if path == '/auth/logout' and identity and not getattr(self.store, 'test_only', False):
                if not secrets.compare_digest(request.headers.get('x-jarvis-csrf', ''), csrf_for(session)):
                    raise ToolError('Refresh the session security token before signing out.', 403)
            if not public:
                if not identity or identity['status'] != 'approved':
                    raise ToolError('Sign in on an authorized device before accessing JARVIS.', 401 if not identity else 403)
                if scope['type'] == 'http' and scope.get('method') not in {'GET', 'HEAD', 'OPTIONS'}:
                    if not getattr(self.store, 'test_only', False) and not secrets.compare_digest(request.headers.get('x-jarvis-csrf', ''), csrf_for(session)):
                        raise ToolError('The session security token is missing or invalid. Refresh JARVIS.', 403)
            async def guarded_send(message):
                if message['type'] == 'http.response.start':
                    headers = MutableHeaders(raw=list(message.get('headers', [])))
                    headers['Cache-Control'] = 'no-store'
                    headers['X-Content-Type-Options'] = 'nosniff'
                    headers['Referrer-Policy'] = 'no-referrer'
                    headers['X-Frame-Options'] = 'DENY'
                    if not public and 'content-length' in headers:
                        # Authorization may be revoked between body chunks. Chunked
                        # transport permits an early end without an invalid length.
                        del headers['content-length']
                    if secure:
                        headers['Strict-Transport-Security'] = 'max-age=31536000'
                    message = {**message, 'headers': headers.raw}
                # Recheck streaming responses after every yielded chunk.
                self_revocation = path == '/auth/devices/' + (identity['id'] if identity else '') and scope.get('method') == 'PUT'
                if not public and not self_revocation and message['type'] in {'http.response.body', 'websocket.send'}:
                    current = self.store.identity(session, proof)
                    if not current or current['status'] != 'approved':
                        if scope['type'] == 'websocket':
                            await send({'type': 'websocket.close', 'code': 1008})
                        else:
                            await send({'type': 'http.response.body', 'body': b'', 'more_body': False})
                        raise _AccessRevoked()
                await send(message)
            await self.app(scope, receive, guarded_send)
        except _AccessRevoked:
            return
        except ToolError as exc:
            if scope['type'] == 'websocket':
                await send({'type': 'websocket.close', 'code': 1008})
            else:
                await JSONResponse({'error': {'code': 'access_denied', 'message': str(exc)}}, status_code=exc.status,
                                   headers={'Cache-Control': 'no-store'})(scope, receive, send)
