from fastapi import APIRouter, Request
from pydantic import Field
from backend.tools.registry import Inputs

router = APIRouter(prefix='/shared', tags=['Shared conversations'])


class Settings(Inputs):
    enabled: bool
    approved: bool


class Title(Inputs):
    title: str = Field(min_length=1, max_length=100)


@router.get('/settings')
async def settings(request: Request):
    return {'enabled': request.app.state.conversations.enabled()}


@router.put('/settings')
async def configure(body: Settings, request: Request):
    return request.app.state.conversations.configure(body.enabled, body.approved)


@router.get('/conversations')
async def conversations(request: Request):
    return request.app.state.conversations.list()


@router.post('/conversations')
async def create(body: Title, request: Request):
    return request.app.state.conversations.create(body.title)


@router.get('/conversations/{identifier}')
async def view(identifier: str, request: Request):
    return request.app.state.conversations.view(identifier)
