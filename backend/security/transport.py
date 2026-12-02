"""Only loopback development or one configured private HTTPS reverse-proxy origin."""

from dataclasses import dataclass
from urllib.parse import urlsplit
from starlette.requests import HTTPConnection
from backend.tools.registry import ToolError


@dataclass(frozen=True)
class RemoteSettings:
    origin: str = ''

    def __post_init__(self):
        if not self.origin:
            return
        value = urlsplit(self.origin)
        if (value.scheme != 'https' or not value.hostname or not value.hostname.endswith('.ts.net')
                or value.port not in {None, 443} or value.username or value.password or value.path or value.query or value.fragment):
            raise ValueError('JARVIS_REMOTE_ORIGIN must be one HTTPS Tailscale .ts.net origin, without a path or credentials')
        object.__setattr__(self, 'origin', 'https://' + value.hostname)


def connection(scope, remote, port, test_only=False):
    request = HTTPConnection(scope)
    peer = scope.get('client', ('', 0))[0]
    host = request.headers.get('host', '')
    hostname = urlsplit('http://' + host).hostname
    forwarded = request.headers.get('x-forwarded-host', '')
    remote_host = urlsplit(remote.origin).netloc if remote.origin else ''
    is_remote = bool(remote_host and (host == remote_host or forwarded == remote_host))
    if is_remote:
        if peer not in {'127.0.0.1', '::1'} or (scope.get('scheme') not in {'https', 'wss'} and request.headers.get('x-forwarded-proto') != 'https'):
            raise ToolError('Remote JARVIS access requires the configured private HTTPS proxy.', 403)
        expected = remote.origin
    else:
        if hostname not in {'127.0.0.1', 'localhost', '::1'} and not (test_only and hostname == 'testserver'):
            raise ToolError('Untrusted JARVIS host.', 403)
        if peer not in {'127.0.0.1', '::1', 'testclient'} and not test_only:
            raise ToolError('The backend accepts loopback proxy connections only.', 403)
        if request.headers.get('x-forwarded-host') or request.headers.get('x-forwarded-proto'):
            raise ToolError('Forwarded requests must match the configured private HTTPS origin.', 403)
        expected = 'http://' + host
    origin = request.headers.get('origin')
    if origin:
        value = urlsplit(origin)
        local_allowed = (not is_remote and value.scheme == 'http' and value.hostname in {'127.0.0.1', 'localhost', '::1'}
                         and value.port in {port, 5173, 4173, *({15173} if test_only else set())})
        if origin != expected and not local_allowed:
            raise ToolError('Untrusted request origin.', 403)
    if request.headers.get('sec-fetch-site') in {'cross-site', 'same-site'}:
        raise ToolError('Use a same-origin JARVIS connection.', 403)
    return is_remote
