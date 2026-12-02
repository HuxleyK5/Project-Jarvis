import asyncio

from fastapi import APIRouter, Request
from pydantic import Field
from backend.security.store import csrf_for
from backend.tools.registry import Inputs, ToolError
from fastapi.responses import JSONResponse

router = APIRouter(prefix='/auth', tags=['Owner and devices'])


class Login(Inputs):
    username: str = Field(min_length=1, max_length=64, pattern=r'^[A-Za-z0-9_-]+$')
    password: str = Field(min_length=1, max_length=128)
    device_name: str = Field(min_length=1, max_length=80)
    authorization_code: str = Field(default='', max_length=100)


class DeviceApproval(Inputs):
    approved: bool


@router.get('/session')
async def session(request: Request):
    identity = request.state.identity
    token = request.cookies.get('jarvis_session', '')
    return {'configured': request.app.state.access.configured(), 'authenticated': bool(identity and identity['status'] == 'approved'),
            'device': identity, 'csrf': csrf_for(token) if identity else '', 'test_only': getattr(request.app.state.access, 'test_only', False)}


@router.post('/login')
async def login(body: Login, request: Request):
    # JSON only; transport middleware enforces trusted origin before password processing.
    if request.app.state.login_lock.locked():
        raise ToolError('Another sign-in is being checked. Please retry shortly.', 429)
    async with request.app.state.login_lock:
        result = await asyncio.to_thread(request.app.state.access.login,
            body.username, body.password, body.device_name,
            request.cookies.get('jarvis_device', ''), body.authorization_code)
    response = JSONResponse({'status': 'registered', 'message': 'Refresh session status; new devices await approval.'})
    for name, value, age in [('jarvis_session', result['session'], 43200), ('jarvis_device', result['proof'], 2592000)]:
        response.set_cookie(name, value, httponly=True, secure=request.state.secure_remote,
                            samesite='strict', path='/', max_age=age)
    return response


@router.post('/logout')
async def logout(request: Request):
    request.app.state.access.logout(request.cookies.get('jarvis_session', ''))
    response = JSONResponse({'status': 'signed_out'})
    response.delete_cookie('jarvis_session', path='/')
    return response


@router.get('/devices')
async def devices(request: Request):
    return request.app.state.access.devices()


@router.put('/devices/{device_id}')
async def change_device(device_id: str, body: DeviceApproval, request: Request):
    if device_id == request.state.identity['id'] and body.approved:
        raise ToolError('This device is already authorized.', 409)
    request.app.state.access.change_device(device_id, body.approved)
    return {'id': device_id, 'status': 'approved' if body.approved else 'revoked'}
