"""Local JARVIS HTTP API. Start from the repository root with python -m backend.main."""

import logging
import asyncio
import json
import os
import sqlite3
from pathlib import Path
from uuid import UUID
from contextlib import aclosing, asynccontextmanager
from typing import Literal

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from starlette.exceptions import HTTPException

from backend.config import Settings
from backend.core.assistant import Assistant
from backend.core.brain import Brain
from backend.core.telemetry import SystemMonitor
from backend.core.providers import ModelError, ModelProvider
from backend.integrations.provider_factory import create_provider
from backend.voice.api import VoiceService, router as voice_router
from backend.voice.config import VoiceSettings
from backend.voice.tts import SpeechService, SpeechSettings, router as speech_router
from backend.memory.manager import MemoryManager, MemoryError
from backend.memory.api import router as memory_router, AssistantStyle
from backend.tools.registry import ToolRegistry, ToolError
from backend.tools.api import router as tools_router
from backend.automation.engine import AutomationEngine
from backend.automation.api import router as automation_router
from backend.integrations.google.manager import GoogleIntegrations
from backend.integrations.google.secure_store import SecureStore
from backend.integrations.google.setup import DEFAULT_STORE
from backend.integrations.google.api import router as google_router
from backend.integrations.google.privacy import install_log_privacy
from backend.productivity.store import ProductivityStore
from backend.productivity.service import ProductivityService
from backend.productivity.api import router as productivity_router
from backend.security.store import AccessStore
from backend.security.transport import RemoteSettings
from backend.security.middleware import AccessMiddleware
from backend.security.api import router as access_router
from backend.security.conversations import ConversationStore
from backend.security.sync_api import router as sync_router
from secrets import token_urlsafe

logger = logging.getLogger(__name__)


class HealthResponse(BaseModel):
    status: Literal["ok"]
    service: Literal["JARVIS"]
    ai_connected: bool
    provider: str
    model: str
    ai_status: str
    ai_message: str


class ChatMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=16000)

    @field_validator("content")
    @classmethod
    def nonblank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Message cannot be blank")
        return value


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    messages: list[ChatMessage] = Field(min_length=1, max_length=41)
    save_history: bool = False
    conversation_id: UUID | None = None
    turn_id: UUID | None = None
    context_summary: str = Field(default='', max_length=5000)
    assistant_preferences: AssistantStyle | None = None
    shared_id: UUID | None = None
    shared_revision: int | None = Field(default=None, ge=0)
    shared_request_id: UUID | None = None

    @model_validator(mode="after")
    def conversation_order(self):
        for index, message in enumerate(self.messages):
            if message.role != ("user" if index % 2 == 0 else "assistant"):
                raise ValueError("Messages must alternate user/assistant, starting with user")
            if message.role == "user" and len(message.content) > 4000:
                raise ValueError("User messages have a 4000-character limit")
        if self.messages[-1].role != "user":
            raise ValueError("The final message must be a user question")
        if sum(len(message.content) for message in self.messages) > 40000:
            raise ValueError("Conversation request is too large")
        if self.save_history and (self.conversation_id is None or self.turn_id is None):
            raise ValueError("Saving history requires conversation_id and turn_id")
        if self.shared_id is not None and (self.shared_revision is None or self.shared_request_id is None or len(self.messages) != 1 or self.context_summary or self.save_history):
            raise ValueError('Shared chat requires a revision/request ID and only the new question, without client history or duplicate archive saving')
        if self.shared_id is None and (self.shared_revision is not None or self.shared_request_id is not None):
            raise ValueError('Shared metadata requires a shared conversation ID')
        return self


class ErrorDetail(BaseModel):
    code: str
    message: str


class ErrorResponse(BaseModel):
    error: ErrorDetail


def create_app(settings: Settings | None = None, provider: ModelProvider | None = None,
               memory: MemoryManager | None = None, tools: ToolRegistry | None = None,
               google: GoogleIntegrations | None = None, productivity: ProductivityStore | None = None,
               access: AccessStore | None = None, remote: RemoteSettings | None = None,
               conversations: ConversationStore | None = None) -> FastAPI:
    settings = settings if settings is not None else Settings.from_env()
    install_log_privacy()

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        # Validate optional settings before allocating provider clients or workers.
        voice_settings = VoiceSettings.from_env()
        speech_settings = SpeechSettings.from_env()
        manager = memory if memory is not None else MemoryManager(
            Path(os.environ.get("JARVIS_MEMORY_DB", str(Path(__file__).resolve().parents[1] / "data" / "memory.sqlite3"))),
            allowed=os.environ.get("JARVIS_MEMORY_ALLOWED", "1") != "0")
        application.state.memory = manager
        application.state.tools = tools if tools is not None else ToolRegistry(
            Path(__file__).resolve().parents[1] / 'data' / 'tool-audit.jsonl')
        application.state.tool_token = token_urlsafe(32)
        application.state.google = google if google is not None else GoogleIntegrations(SecureStore(DEFAULT_STORE))
        application.state.productivity = ProductivityService(productivity if productivity is not None else ProductivityStore(
            Path(__file__).resolve().parents[1] / 'data' / 'productivity.sqlite3',
            allowed=os.environ.get('JARVIS_PRODUCTIVITY_ALLOWED', '1') != '0'), application.state.google, manager)
        application.state.tools.productivity_handler = application.state.productivity.overview
        application.state.automation = AutomationEngine(application.state.tools,
            application.state.tools.audit_path.with_name('workflow-history.jsonl'))
        brain = Brain(settings, provider if provider is not None else create_provider(settings), manager)
        application.state.assistant = Assistant(brain)
        application.state.generation_lock = asyncio.Lock()
        application.state.voice = VoiceService(voice_settings)
        application.state.speech = SpeechService(speech_settings)
        try:
            yield
        finally:
            await application.state.automation.close()
            application.state.tools.close()
            if application.state.tools.tasks:
                _, pending = await asyncio.wait(list(application.state.tools.tasks), timeout=2)
                for task in pending:
                    task.cancel()
                if pending:
                    await asyncio.gather(*pending, return_exceptions=True)
            await application.state.google.close()
            application.state.voice.close()
            application.state.speech.close()
            await brain.provider.close()

    application = FastAPI(
        title="JARVIS Local API",
        version="0.11.0",
        description="Local chat, optional voice/memory, and opt-in permission-controlled computer tools.",
        docs_url=None,
        redoc_url=None,
        lifespan=lifespan,
        responses={500: {"model": ErrorResponse, "description": "Unexpected server error"}},
    )
    application.state.settings = settings
    application.state.login_lock = asyncio.Lock()
    application.state.monitor = SystemMonitor()
    application.state.access = access if access is not None else AccessStore()
    application.state.conversations = conversations if conversations is not None else ConversationStore(Path(__file__).resolve().parents[1] / 'data' / 'conversations.sqlite3')
    application.state.remote = remote if remote is not None else RemoteSettings(os.environ.get('JARVIS_REMOTE_ORIGIN', ''))
    application.include_router(voice_router)
    application.include_router(speech_router)
    application.include_router(memory_router)
    application.include_router(tools_router)
    application.include_router(automation_router)
    application.include_router(google_router)
    application.include_router(productivity_router)
    application.include_router(access_router)
    application.include_router(sync_router)

    @application.middleware('http')
    async def tool_response_privacy(request: Request, call_next):
        response = await call_next(request)
        if request.url.path.startswith(('/tools', '/automation', '/integrations/google', '/productivity')):
            response.headers['Cache-Control'] = 'no-store'
            response.headers['X-Content-Type-Options'] = 'nosniff'
        return response

    @application.exception_handler(ToolError)
    async def tool_error(request: Request, exc: ToolError):
        return JSONResponse(status_code=exc.status, content={'error': {'code': 'tool_error', 'message': str(exc)}})

    @application.exception_handler(MemoryError)
    async def memory_error(request: Request, exc: MemoryError):
        return JSONResponse(status_code=exc.status, content={"error": {"code": "memory_error", "message": str(exc)}})

    @application.exception_handler(sqlite3.Error)
    async def database_error(request: Request, exc: sqlite3.Error):
        return JSONResponse(status_code=503, content={"error": {"code": "memory_unavailable", "message": "Local memory storage is unavailable. Check the database path and file permissions."}})

    @application.exception_handler(ModelError)
    async def model_error(request: Request, exc: ModelError):
        return JSONResponse(status_code=exc.status_code,
                            content={"error": {"code": exc.code, "message": str(exc)}})

    @application.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException):
        return JSONResponse(
            status_code=exc.status_code,
            content={"error": {"code": f"http_{exc.status_code}", "message": str(exc.detail)}},
            headers=exc.headers,
        )

    @application.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        return JSONResponse(
            status_code=422,
            content={"error": {"code": "validation_error", "message": "Invalid request data"}},
        )

    @application.exception_handler(Exception)
    async def unexpected_error(request: Request, exc: Exception):
        logger.error("Unhandled API error", exc_info=(type(exc), exc, exc.__traceback__))
        return JSONResponse(
            status_code=500,
            content={"error": {"code": "internal_error", "message": "Internal server error"}},
        )

    @application.get("/health", response_model=HealthResponse, tags=["System"],
                     summary="Check backend liveness")
    async def health(request: Request):
        return await request.app.state.assistant.health()

    @application.get('/system/status', tags=['System'], summary='Read cached host resource telemetry')
    async def system_status(request: Request):
        return request.app.state.monitor.snapshot()

    @application.post("/chat", tags=["Conversation"], summary="Stream a local AI reply",
                      responses={200: {"content": {"application/x-ndjson": {"schema": {"type": "string"}}}},
                                 422: {"model": ErrorResponse}, 503: {"model": ErrorResponse},
                                 429: {"model": ErrorResponse}})
    async def chat(body: ChatRequest, request: Request):
        assistant = request.app.state.assistant
        if body.shared_id:
            application.state.conversations.context(str(body.shared_id), body.shared_revision, str(body.shared_request_id), body.messages[-1].content)
        readiness = await assistant.brain.provider.status()
        if not readiness.ready:
            raise ModelError(readiness.code, readiness.message)
        if application.state.generation_lock.locked():
            raise ModelError("model_busy", "JARVIS is answering another request. Please try again.", 429)

        async def events():
            def encode(event):
                return json.dumps(event, ensure_ascii=False) + "\n"

            acquired = False
            answer = []
            try:
                # One local generation at a time protects the 6 GiB GPU from overlap.
                try:
                    await asyncio.wait_for(application.state.generation_lock.acquire(), timeout=0.1)
                    acquired = True
                except TimeoutError:
                    raise ModelError("model_busy", "JARVIS is answering another request. Please try again.", 429)
                async with asyncio.timeout(settings.generation_timeout):
                    messages = application.state.conversations.context(str(body.shared_id), body.shared_revision, str(body.shared_request_id), body.messages[-1].content) if body.shared_id else [item.model_dump() for item in body.messages]
                    async with aclosing(assistant.brain.stream(messages,
                        summary=body.context_summary,
                        preferences=body.assistant_preferences.model_dump() if body.assistant_preferences else None,
                        conversation_id=str(body.conversation_id) if body.conversation_id else None)) as stream:
                        async for content in stream:
                            if body.save_history or body.shared_id:
                                answer.append(content)
                            yield encode({"type": "delta", "content": content})
                if body.shared_id:
                    identity = application.state.access.identity(request.cookies.get('jarvis_session', ''), request.cookies.get('jarvis_device', ''))
                    if not identity or identity['status'] != 'approved':
                        raise ToolError('Device authorization expired; this turn was not saved.', 401)
                    sync_status = application.state.conversations.append(str(body.shared_id), body.shared_revision, str(body.shared_request_id), body.messages[-1].content, ''.join(answer))
                    yield encode({'type': 'shared', 'status': sync_status})
                if body.save_history:
                    try:
                        memory_status = application.state.memory.save_turn(str(body.conversation_id), str(body.turn_id), body.messages[-1].content, "".join(answer))
                    except (sqlite3.Error, MemoryError):
                        memory_status = "error"
                    yield encode({"type": "memory", "status": memory_status})
                yield encode({"type": "done", "model": settings.model})
            except TimeoutError:
                yield encode({"type": "error", "error": {"code": "generation_timeout",
                             "message": "Generation exceeded its time limit. Try a shorter prompt or a smaller installed model."}})
            except ToolError as exc:
                yield encode({'type': 'error', 'error': {'code': 'shared_error', 'message': str(exc)}})
            except ModelError as exc:
                yield encode({"type": "error", "error": {"code": exc.code, "message": str(exc)}})
            except Exception:
                logger.exception("Chat stream failed")
                yield encode({"type": "error", "error": {"code": "internal_error", "message": "The response could not be completed."}})
            finally:
                if acquired:
                    application.state.generation_lock.release()

        return StreamingResponse(events(), media_type="application/x-ndjson",
                                 headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})

    @application.get("/docs", response_class=HTMLResponse, include_in_schema=False)
    async def documentation():
        # Self-contained documentation avoids third-party CDN requests.
        return """<!doctype html><html lang="en"><meta charset="utf-8">
<title>JARVIS API documentation</title><main><h1>JARVIS Local API v0.11.0</h1>
<p>Local Ollama conversations, opt-in voice, memory and restricted computer tools. No automatic downloads.</p>
<h2>Owner and authorized devices</h2><p>All API routes and voice WebSockets require an approved device session.
Only /auth/session and /auth/login expose minimal pre-login information; /auth/logout clears the current session.
Create the owner locally using python -m backend.security.setup. POST /auth/login registers a browser after owner-password verification;
new devices remain pending until approved, or a local one-time approval code is supplied. GET /auth/devices and PUT /auth/devices/{id}
manage per-device authorization/revocation. Unsafe requests require X-Jarvis-CSRF from /auth/session.
The backend stays loopback-only; private remote HTTPS uses an explicitly configured Tailscale Serve origin.
No networking software or system setting is changed automatically. See docs/MULTI_DEVICE.md.</p>
<h2>Shared completed conversations</h2><p>GET/PUT /shared/settings controls separately approved central chat storage.
GET/POST /shared/conversations lists/creates threads; GET /shared/conversations/{id} reads recent exchanges.
POST /chat may use shared_id, shared_revision and shared_request_id with exactly one new user question.
The server supplies authoritative recent history, rejects stale revisions and saves only completed nonsensitive exchanges.
Existing approved memory remains one central store; private session chats are not silently copied.</p>
<h2>Personal productivity</h2><p>All /productivity routes require the localhost session token.
GET/PUT /productivity/settings controls approved local storage and Calendar/Classroom/memory source selections.
POST /productivity/overview returns actual source records/status, priorities, project task counts and suggested schedules.
POST /productivity/tasks and /projects require explicit approval. Task completion updates require approval.
Source assignment/project imports are explicit and revalidate permissions. POST /productivity/command handles
read-only commands and task drafts; /productivity/workflow creates a pending overview plan, not execution.
Suggestions never write Calendar. See docs/PRODUCTIVITY.md for schemas, bounds, assumptions and tests.</p>
<h2>Google productivity integrations</h2><p>All /integrations/google routes require the localhost tool session token.
GET /integrations/google/status exposes independent enabled/auth/scope status, never tokens.
PUT /integrations/google/{service}/settings requires approved=true; services default disabled.
POST /integrations/google/{service}/connect starts desktop PKCE OAuth using a temporary loopback listener.
Cancel-auth stops consent; disconnect requires approval to forget local encrypted tokens.
GET calendar/events reads the primary calendar. POST calendar/proposals previews one event.
GET gmail/messages searches authorized messages; message and thread routes read selected content.
POST gmail/threads/{id}/summarize requires approval for local-only AI summarization.
POST gmail/proposals/create_draft or send_message previews exact mail content.
GET classroom/courses and classroom/courses/{id}/assignments expose permitted read-only coursework.
POST proposals/{id}/execute requires approved=true; proposals/{id}/cancel cancels a pending action.
Credentials use Windows-user DPAPI; setup imports your own Desktop OAuth client offline.
See docs/GOOGLE_INTEGRATIONS.md for scopes, account/admin restrictions, tests and setup.</p>
<h2>Automation workflows</h2><p>All /automation routes require the existing tool session token and same-origin protections.
GET/PUT /automation/policy manages separately approved session enablement and automatic low-risk tool choices.
POST /automation/plan accepts a question and returns a non-executing model plan; POST /automation/plans accepts a strict explicit plan.
GET /automation/workflows lists session plans; GET /automation/workflows/{id} includes ordered step results and completion reports.
POST /automation/workflows/{id}/start requires approved=true for any confirmation-category step; blocked plans never execute.
POST /automation/workflows/{id}/cancel stops remaining work. POST /automation/workflows/{id}/schedule accepts approved=true and an ISO when timestamp.
APScheduler is optional and never automatically installed. Significant scheduled actions wait for fresh confirmation when due.
GET /automation/history returns persistent metadata only. See docs/AUTOMATION.md for limits and verification details.</p>
<h2>Computer tools</h2><p>GET /tools/session returns the session token and JSON-schema catalog to the local dashboard.
All other /tools routes require X-Jarvis-Tool-Token and a trusted local origin/Host. PUT /tools/policy requires approved=true;
permissions reset on restart. POST /tools/proposals validates one tool; POST /tools/plan uses Ollama to propose one.
No proposal executes automatically. POST /tools/operations/{id}/execute requires approved=true;
GET /tools/operations/{id} polls results; POST /tools/operations/{id}/cancel cancels pending/running work.
GET /tools/activity returns metadata only. Tool responses use no-store. See docs/TOOLS.md for limits and audit details.</p>
<h2>Conversation and personalization</h2><p>Chat may include context_summary (temporary extractive quotes, maximum 5000 characters)
and assistant_preferences (tone: professional/friendly/formal; detail: balanced/concise/detailed).
GET/PUT /memory/personality views or explicitly approves a saved style; memory must be enabled for persistent writes.
Memory settings include a separate recall_history permission, off by default. Archive excerpts are retrieved only for references to earlier chats.
Summaries and old AI answers are treated as unverified reference data, never automatically saved as facts.
See docs/CONVERSATION.md for context limits and tests.</p>
<h2>Memory</h2><p>Memory and conversation saving default off. GET/PUT /memory/settings manage explicit enablement and history consent.
GET/POST /memory/entries list/search or approve a preference/project/fact; PUT/DELETE /memory/entries/{id} edit/delete.
GET /memory/conversations searches saved exchanges; DELETE /memory/conversations/{turn_id} deletes one.
Saving/editing requires approved=true. Deletion requires confirm=true. Known sensitive patterns are blocked, but detection is not infallible.
Chat requests may opt into saving the new completed pair with save_history=true and UUID conversation_id/turn_id.
The stream then includes a memory status event before done. Saved approved entries may be retrieved as reference; archives stay separate from temporary context.
See docs/MEMORY.md for storage/privacy details.</p>
<h2>Speech output</h2><p>GET /speech/status checks Piper and local voice assets without synthesis.
POST /speech/synthesize accepts a text object (1 to 1000 nonblank characters) and returns in-memory audio/wav with Cache-Control: no-store.
Missing assets return 503, a busy native worker returns 429, synthesis failures return 502, and a generation deadline returns 504.
Playback, device selection, pause/resume, interruption, and volume/speed controls are owned by the local browser.
See docs/SPEECH_OUTPUT.md for setup and actual-inference limitations.</p>
<h2>Voice</h2><p>GET /voice/status reports local dependency/asset readiness without loading models.
WebSocket /voice/listen requires a local dashboard Origin and an initial consent=true message with mode manual or wake.
Audio is mono PCM16 at 16kHz, exactly 1280 samples per frame. Server events: state, transcript, no_speech, error.
Controls: finish (transcribe current utterance), stop (discard and close), resume (wake mode after chat).
All audio remains in bounded memory; no audio files are saved. See docs/VOICE_SETUP.md in the repository.</p>
<h2>GET /health</h2><p>Backend liveness. Returns HTTP 200:</p>
<p>Includes ai_connected, provider, model, ai_status, and ai_message. AI readiness means the local service is reachable and the selected model is installed; not that inference has been verified.</p>
<p><a href="/health">Open health check</a></p>
<h2>POST /chat</h2><p>Send alternating user/assistant history ending with a user message.
The system personality is added by the server. Recent complete turns are retained within a bounded context budget.</p>
<pre>{"messages":[{"role":"user","content":"Hello JARVIS"}]}</pre>
<p>Returns newline-delimited JSON events: delta (content), done (model), or error (error.code and error.message).
Missing service/model returns HTTP 503 before streaming. A failure after streaming begins is an error event.
User messages have a 4000-character limit (assistant history: 16000); maximum 41 messages and 40000 total characters.
Temporary context lives in the browser session. SQLite stores only explicitly approved memories and opted-in completed exchanges.</p>
<h2>Errors</h2><p>HTTP errors use an error object containing code and message.
404: unknown route; 405: unsupported method; 422: invalid request;
500: unexpected server error. Internal exception details are not returned.</p>
<pre>{"error":{"code":"http_404","message":"Not Found"}}</pre>
<p><a href="/openapi.json">OpenAPI JSON schema</a></p></main></html>"""

    # Built frontend and API share one loopback upstream for the private HTTPS proxy.
    from fastapi.staticfiles import StaticFiles
    from fastapi.responses import FileResponse
    frontend_dist = Path(__file__).resolve().parents[1] / 'frontend' / 'dist'
    if (frontend_dist / 'assets').is_dir():
        application.mount('/assets', StaticFiles(directory=frontend_dist / 'assets'), name='frontend-assets')

    @application.get('/', include_in_schema=False)
    async def frontend():
        if (frontend_dist / 'index.html').is_file():
            return FileResponse(frontend_dist / 'index.html', headers={'Cache-Control': 'no-store'})
        return HTMLResponse('Build the frontend with npm run build, or use the loopback Vite development interface.', status_code=503)

    @application.get('/audio-capture.js', include_in_schema=False)
    async def audio_worklet():
        if (frontend_dist / 'audio-capture.js').is_file():
            return FileResponse(frontend_dist / 'audio-capture.js', media_type='application/javascript')
        raise HTTPException(status_code=404, detail='Build the frontend audio worklet first.')

    application.add_middleware(AccessMiddleware, store=application.state.access,
                               remote=application.state.remote, port=settings.port)
    return application


app = create_app()


def main() -> None:
    import uvicorn

    settings = Settings.from_env()
    uvicorn.run(app, host=settings.host, port=settings.port,
                log_level=settings.log_level, proxy_headers=False)


if __name__ == "__main__":
    main()
