# JARVIS

Final review (December 2, 2026): see [FINAL_SYSTEM_REPORT.md](docs/FINAL_SYSTEM_REPORT.md) for verified capabilities, fixes, test evidence, and remaining setup limits. Actual local AI, physical voice conversation, Google accounts, and private-network phone access still require setup and live validation.

**Phase 7 security:** production APIs now require owner sign-in and an approved device, including on localhost. Before first use, run `.\.venv\Scripts\python.exe -B -m backend.security.setup` on the central computer, then sign in with its one-time device code. No owner password was created automatically. See [MULTI_DEVICE.md](docs/MULTI_DEVICE.md) for setup and private HTTPS remote access.

Personal AI assistant project built incrementally. Current scope: local Ollama conversation brain, streaming FastAPI chat, and responsive React dashboard. Phase 2 adds opt-in local voice input; optional Piper voice output is implemented. Phase 3 adds opt-in SQLite memory. Phase 4 adds predefined permission-controlled computer tools and a bounded approved workflow engine. Phase 5 adds independently authorized Google productivity integrations.

This repository is the JARVIS root; no nested JARVIS directory is needed.

## Directory guide

| Directory | Purpose |
| --- | --- |
| backend/ | Independent Python backend package |
| backend/core/ | Assistant coordination, personality, context policy, and provider contract |
| backend/voice/ | Optional wake detection, speech recognition, consent-gated audio sessions, and diagnostics |
| backend/memory/ | SQLite manager, approval/privacy guard, search, and management API |
| backend/security/ | Owner sign-in, CSRF/transport protection, device approvals/revocation and opt-in shared chats |
| backend/productivity/ | Opt-in tasks/projects, real-source daily overview, schedule suggestions and voice/text commands |
| backend/automation/ | Ordered workflow plans, risk permissions, execution/verification/history, and optional APScheduler adapter |
| backend/tools/ | Strict tool catalog, session permissions, approval/cancellation, read-only file tools and Windows launch adapters |
| backend/integrations/ | Local Ollama adapter and provider factory |
| backend/integrations/google/ | Official Google service adapters, desktop OAuth/PKCE, Windows DPAPI storage and approved writes |
| backend/tests/ | Backend tests |
| frontend/ | Independent React, TypeScript, and Vite dashboard |
| frontend/src/components/ | Reusable UI elements |
| frontend/src/pages/ | Page-level views |
| frontend/src/services/ | Typed health client and streamed chat transport |
| frontend/src/hooks/ | Reusable React hooks |
| frontend/src/styles/ | Shared CSS |
| data/ | Local runtime data, ignored by Git except its placeholder |
| docs/ | Hardware report, architecture, and roadmap |
| scripts/ | Future development helpers |

## Compatibility

See [hardware report](docs/HARDWARE_REPORT.md). Python 3.12.4 and Node.js 20.16.0 are installed. [Vite 6 supports Node.js 20](https://v6.vite.dev/guide/); [newer Vite requires Node.js 20.19+ or 22.12+](https://vite.dev/guide/). Vite 6 is selected to accommodate the installed runtime. Reassess versions before approved installation.

With approximately 16 GiB RAM and 6 GiB VRAM, keep dependencies small. No GPU libraries, models, or mandatory paid APIs are included. Future small quantized model experiments should follow the hardware report.

## Configuration

Backend settings come from process environment variables. Defaults: `JARVIS_HOST=127.0.0.1`, `JARVIS_PORT=8000`, and `JARVIS_LOG_LEVEL=info`. Only `127.0.0.1`, `::1`, or `localhost` are accepted hosts. Invalid configuration fails startup. Root `.env.example` documents these values; environment files are not automatically loaded. Frontend configuration remains separate. Local environment files are ignored.

Never commit passwords, tokens, API keys, or private keys. All `VITE_` values are public browser configuration and must never contain secrets.

## Run and verify

The backend dependencies are installed in the approved project-local `.venv`. For a fresh checkout, obtain installation approval first, then use Python 3.12 from the project root:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/tests/requirements.txt
```

For runtime-only dependencies use `-r requirements.txt`. The already-installed HTTPX now also handles Ollama requests; no new package installation was needed for the AI brain. No environment activation or execution-policy change is needed.

Start the backend:

```powershell
.\.venv\Scripts\python.exe -m backend.main
```

The server binds to `127.0.0.1:8000`. Stop it with Ctrl+C; restart after code/configuration changes. To choose another local port, set `$env:JARVIS_PORT = "8001"` before starting. Use this entry point to apply host validation rather than overriding the binding through another launcher.

After building the frontend with `npm run build` from `frontend/`, open **http://127.0.0.1:8000/** and sign in. This serves the production dashboard and API together; the backend must remain running. On a fresh setup, first run the owner setup command above. Health/documentation URLs opened without browser sign-in return 401 by design.

- Health: http://127.0.0.1:8000/health
- Offline API documentation: http://127.0.0.1:8000/docs
- OpenAPI schema: http://127.0.0.1:8000/openapi.json

Documentation makes no CDN requests. Health always distinguishes backend liveness from model availability: `ai_connected`, `provider`, `model`, `ai_status`, and `ai_message` reflect local Ollama discovery. Availability means the model is installed and the service is reachable, not that inference has been verified. See [API reference](docs/API.md).

## Local AI brain

The default is **qwen3:4b**, following the hardware report's preferred small quantized model range, with a 4096-token context and 512-token output limit. Set `$env:JARVIS_MODEL = "another-installed-model"` before backend startup to change models. Model/provider settings and timeouts are documented in `.env.example` and [Ollama setup](docs/OLLAMA_SETUP.md). Restart after changing configuration. All Ollama requests use a validated loopback HTTP origin; JARVIS never downloads models automatically.

**Current setup limit:** Ollama discovery timed out again during the December 2, 2026 final review. Actual AI communication remains untested. [OLLAMA_SETUP.md](docs/OLLAMA_SETUP.md) records the earlier OS/driver compatibility findings; verify current requirements before any separately approved installation, model download or system change.

Run backend automated tests without starting a separate server:

```powershell
.\.venv\Scripts\python.exe -B -m unittest discover -s backend/tests -v
```

Phase 1 verification passed: automated API/configuration tests, dependency consistency, live startup, all three documented URLs, and loopback listener inspection. The current Starlette TestClient emits a non-failing deprecation warning about its HTTPX adapter; all tests pass. Direct dependency versions are pinned to the locally verified versions.

## Desktop dashboard

Frontend dependencies and Playwright were installed with approval. Start the backend in one terminal using the instructions above. In another terminal, from `frontend/`:

```powershell
npm run dev
```

Open http://127.0.0.1:5173 in your browser on this computer. Keep both terminals running. The frontend and backend bind only to loopback; the frontend calls `/api/health` through Vite's local proxy to `127.0.0.1:8000`. If the backend port changes, update the proxy target in `frontend/vite.config.ts` as well. A port already in use produces an explicit error rather than silently choosing another port.

The HUD includes an animated core, session conversation, activity history, system status, date/time in your browser's timezone, and a command input. Health checks run immediately and every 10 seconds, with a 4-second timeout and a manual refresh control. Connection failures and reconnections are shown honestly.

The core reflects listening, thinking and speech playback; its glow and waveform respond to actual audio levels. The authenticated system monitor samples Windows CPU, available RAM, backend-drive free space and uptime every five seconds while the page is visible. Failed samples clear stale values. CPU needs two samples; GPU telemetry is explicitly unavailable. Monitoring uses read-only standard-library calls and a shared two-second cache, with no additional dependency.

Typed messages now call `POST /api/chat`, proxied to backend `/chat`, and model text appears as it streams. Stop cancels the request. Recent successfully completed question/answer pairs are sent with follow-up questions; failed, cancelled, and partial turns remain visible but are excluded from context. Temporary transcripts live in browser memory and clear on reload; separately opted-in SQLite archives persist. Backend restart alone does not erase the open page's context; reloading it does. Activity history keeps the latest 50 session events. Provider errors are shown explicitly without generated fallback replies.

JARVIS's system personality is professional, conversational, helpful, and instructed to admit uncertainty and capability limits. Model output can still be wrong. Computer tools require opt-in session permissions and per-action approval in their separate panel. Voice input requires session consent; the waveform shows microphone level only while active. Workstation specifications remain the Phase 0 snapshot. Reduced-motion preferences disable decorative animation.

Type-check and build, then preview the output:

```powershell
npm run build
npm run preview
```

The build checks TypeScript before bundling. Preview runs at http://127.0.0.1:4173 and uses the same local API proxy. This is a local browser dashboard, not a packaged native executable; no desktop wrapper was added.

Run browser tests from `frontend/`:

```powershell
npm test
```

Playwright starts local servers when necessary, reuses existing servers, and closes servers it started. Restart any older running backend before testing new code. Tests cover the real health connection, missing-provider behavior, streamed chat/context, stop/error states, reconnection, and responsive layouts. Chat replies in browser tests are test-only intercepted streams, not live model inference. Screenshots are written to ignored `frontend/test-results/`.

For a fresh checkout, obtain dependency/download approval before `npm ci` and `npx playwright install chromium`. The lockfile records frontend dependencies. Browser binaries use Playwright's normal local user cache. No external fonts, assets, or paid services are required at runtime.

See [architecture](docs/ARCHITECTURE.md) and [roadmap](docs/ROADMAP.md).

## Phase 2 voice input

Manual microphone capture and continuous **Hey JARVIS** wake listening are implemented as optional features. Both consent and continuous listening default to off. The browser checks local setup before asking for microphone permission. Stop, consent withdrawal, changing listening mode, and page cleanup release microphone tracks. Recognized speech uses the existing chat flow and appears as **YOU · VOICE**; optional Piper playback is documented below.

**Per your decision, no voice dependencies were installed and no models were downloaded.** Voice therefore reports missing setup on this computer. Typed chat remains available. Actual wake accuracy, speech-recognition accuracy, and physical microphone compatibility are unverified. See [VOICE_SETUP.md](docs/VOICE_SETUP.md) for local asset paths, pretrained-model limitations/licensing, privacy behavior, and future approval-dependent setup.

Audio stays in bounded memory and is not saved to files. A capture is capped at 12 seconds; Stop discards it rather than transcribing it. Continuous mode pauses audio forwarding during transcription/chat, while the browser microphone remains active until Stop. The included pretrained English detector is not speaker authentication.

Run wake and speech tests separately from the project root:

```powershell
.\.venv\Scripts\python.exe -B -m unittest discover -s backend/tests -p "test_voice_wake.py" -v
.\.venv\Scripts\python.exe -B -m unittest discover -s backend/tests -p "test_voice_speech.py" -v
```

The normal backend and frontend startup commands above are unchanged. Voice readiness is available at `http://127.0.0.1:8000/voice/status`. Browser tests use synthetic audio and intercepted model events; they do not open a physical microphone or validate real model inference.

## Local Piper voice output

Voice output is off by default. The **VOICE OUTPUT** panel provides enable/disable, output-device selection where supported, volume, playback speed, pause/resume, Stop, and Replay. Completed AI responses are displayed first and spoken locally in sequential chunks. New input interrupts old playback. The waveform measures the active playback graph. Wake mode adds the labeled acknowledgement "Yes, how can I help?", waits for its playback, then captures the command; microphone forwarding is paused during speech.

**Piper and its voice were not installed/downloaded, per your decision.** Full application flow is tested with synthetic audio and mocked models; live Piper inference, physical output routing, and a real full voice conversation remain unverified. Existing voice-input model restrictions still apply. Missing speech setup produces clear errors without breaking text chat.

See [SPEECH_OUTPUT.md](docs/SPEECH_OUTPUT.md) for optional requirements, voice asset paths, settings, licensing references, controls, and real acceptance steps. Restart the backend to load `/speech/status` and `/speech/synthesize`. Normal startup and test commands above remain unchanged. No generated audio files are saved.

## Phase 3: local persistent memory

Open **SAVED MEMORY & CONVERSATIONS** in the dashboard. Memory defaults off. Enable it to save reviewed preferences, projects, and facts and supply relevant approved entries to the local AI. Each entry/edit needs explicit approval. A separate history checkbox saves future completed question/answer pairs across restarts until disabled. Save-status notices explain whether each opted-in exchange was stored, skipped as sensitive, or failed to save.

The panel provides search, view, edit, and confirmed deletion. Disabling memory stops saving/retrieval without erasing existing data; saved entries and conversation archives remain viewable/deletable. Temporary chat context still clears on reload, and archives are not automatically promoted into approved facts.

The database is lazy-created at `data/memory.sqlite3` and ignored by Git. Python's built-in SQLite support needs no dependency installation. `JARVIS_MEMORY_DB` can select another local file; `JARVIS_MEMORY_ALLOWED=0` blocks enablement/saving/retrieval. Restart after changing environment settings.

Never store passwords or authentication secrets. Known sensitive patterns are blocked and entire flagged exchanges are skipped, but detection is heuristic and cannot identify every unlabeled secret. The database is local and unencrypted. Review exactly what is being saved and keep history off for sensitive discussions. See [MEMORY.md](docs/MEMORY.md) for storage/privacy limits and API details.

Run the focused persistence/privacy tests from the root:

```powershell
.\.venv\Scripts\python.exe -B -m unittest discover -s backend/tests -p test_memory.py -v
```

These tests include an actual backend process stop/restart using an isolated temporary database. No personal memories are enabled or stored during testing. Normal startup and full test commands above are unchanged.

## Conversation continuity and assistant preferences

JARVIS now uses topic-aware memory retrieval, short-follow-up context, and bounded extractive summaries of older completed turns. Unrelated saved preferences are no longer included in every answer. The **SESSION CONTEXT** panel shows temporary source-labelled summary quotes and lets you clear them; summaries are never silently saved as facts or conversation archives.

Use **ASSISTANT PREFERENCES** to choose professional/friendly/formal tone and balanced/concise/detailed answers. Changes are session-only unless memory is enabled and you explicitly approve saving them. In the memory panel, **Recall previous conversations** is a separate, initially off permission. Relevant saved excerpts are then considered only for questions referring to earlier chats; missing records must be acknowledged rather than invented.

SQLite v1 data remains readable; schema v2 adds options on the next authorized write without deleting existing records. Privacy/disable controls remain in effect. See [CONVERSATION.md](docs/CONVERSATION.md) for context limits, retrieval behavior, preferences, migration, and tests. Ollama remains unavailable here, so response quality is not claimed from the deterministic integration tests.

## Phase 4: computer tools

Restart the backend for API v0.8.0 with `.\.venv\Scripts\python.exe -B -m backend.main`; start the independent frontend with `cd frontend` then `npm run dev`. Open `http://127.0.0.1:5173` and expand **COMPUTER TOOLS**.

Tools default off. Approve session permissions for selected local folders, built-in Notepad/Calculator, and exact HTTPS websites. Choose a tool manually or ask local Ollama to propose one. Review its exact inputs, check the separate action approval, and run it. Results appear in the tool panel; transitions appear in Activity History. Manual tools work without Ollama. Ordinary chat does not execute actions.

The registry supports basic system information, directory listing, recursive filename search, selected UTF-8 text reading, and allowlisted Windows app/site opening. File tools never edit or delete documents. Cancellation, approval expiry, revocation and strict schemas are enforced by the backend. Execution metadata is appended to ignored `data/tool-audit.jsonl`; paths, requests and document contents are excluded. No new dependencies or models are needed.

Test with `.\.venv\Scripts\python.exe -B -m unittest discover -s backend/tests -v` from the root, then `npm run build` and `npm test` from `frontend`. See [TOOLS.md](docs/TOOLS.md) for limits, API schemas, independent tool tests, privacy and native-launch/model verification limitations.

## Automation workflows

Open **WORKFLOWS**, approve session enablement and select which eligible low-risk tools may run automatically. Describe one outcome to generate an ordered plan of up to eight existing tools. Plans never execute merely because they were generated. Review the steps, approve the exact plan if any significant step requires confirmation, and start it. Unauthorized/unsafe steps block the entire plan. Verification failures stop remaining steps; reports distinguish completed and incomplete actions. Cancel stops future work, and the existing activity feed shows workflow progress.

Manual structured plans work without Ollama. Workflow permissions default off and reset on restart. Execution history stores only metadata in `data/workflow-history.jsonl`; prompts, paths, document contents and results stay out of persistent history. Existing memory privacy controls remain separate.

APScheduler integration is included for future one-time workflows, but **APScheduler was not installed per your instruction**. Scheduling remains disabled with a clear missing-dependency message; immediate workflows remain functional. See [AUTOMATION.md](docs/AUTOMATION.md) for permission categories, limitations, future confirmation behavior, run/test instructions, and the optional dependency declaration. No unrestricted commands or new file-modifying capabilities were added.

## Phase 5: Google productivity

The dashboard's **GOOGLE PRODUCTIVITY** panel provides independently enabled Calendar, Gmail and Classroom integrations using official APIs. All default off. Calendar reads upcoming primary-calendar events and previews approved event creation. Gmail reads/searches authorized messages, summarizes selected conversations locally with consent, creates approved drafts and requires a separate confirmation before sending. Classroom groups authorized published coursework and due dates by class; unavailable API/admin permissions are reported honestly.

No dependencies were installed. Credentials use native Windows DPAPI encryption. Supply your own **Desktop app** OAuth client JSON through the offline import command, then connect each desired service using Google's browser consent. No credentials are hardcoded or entered into chat. [GOOGLE_INTEGRATIONS.md](docs/GOOGLE_INTEGRATIONS.md) contains setup, minimum scopes, storage/privacy details, API limits, run/test commands and verification limitations. Live Google account access is unverified because no credentials/consent were supplied.

Startup is unchanged: `.\.venv\Scripts\python.exe -B -m backend.main` from the root; `npm run dev` from `frontend`; open `http://127.0.0.1:5173`. Restart for API v0.9.0. Test with the backend unittest suite, `npm run build`, and `npm test`.

## Personal productivity

API v0.10 adds PERSONAL PRODUCTIVITY: daily actual-source overview, deadlines, assignments by class, upcoming events, prioritized tasks, suggested work blocks and project progress. Explicitly approve local storage and selected sources. Google and memory keep independent permissions; unavailable sources are labelled, never replaced with examples. Project progress counts completed linked tasks and remains unknown without tasks. Suggestions never modify Calendar.

Type or speak “JARVIS, what do I have to do today?”, “Show me my upcoming assignments”, “Organize my schedule for tomorrow”, “Give me an overview of my projects”, or “Add Read chapter three to my task list”. Task commands prepare drafts for approval; ambiguous “this” asks for a title. These source-derived replies work without Ollama and stay outside AI context/chat archives. A read-only overview tool also works through existing automation approvals. See [PRODUCTIVITY.md](docs/PRODUCTIVITY.md) for run/test commands, source bounds, assumptions and privacy. No dependency/model installation was performed.
