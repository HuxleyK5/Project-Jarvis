# JARVIS initial-project system report

Reviewed December 2, 2026. This report distinguishes tested application behavior from live services and hardware that have not been validated. Existing modules and permission boundaries were retained. No dependencies were installed, models downloaded, credentials created, microphones recorded, or networking/system settings changed during this review.

## Result

The application provides a responsive local dashboard, permission-controlled tools/workflows, opt-in persistent memory/productivity, and authenticated shared-device architecture. Automated tests exercise these systems independently and together. It is **not yet a validated hands-free personal assistant on this computer**: Ollama is unavailable, voice prerequisites are absent, Google accounts are unconfigured, and actual private-network mobile access has not been tested.

## Review findings and repairs

| Finding | Repair and verification |
| --- | --- |
| System panel displayed a static Phase 0 hardware profile | Added authenticated, read-only Windows CPU/RAM/drive/uptime telemetry. Real host samples succeeded; cache, unknown values, failure clearing and browser integration tested. GPU telemetry remains explicitly unknown. |
| Central visualization did not reflect assistant state | Connected existing listening, transcription, chat, synthesis and playback state to HUD animation. Glow uses actual audio level; existing audio waveform/playback tests remain passing. Reduced-motion and responsive layouts verified. |
| Permission changes/shutdown only set worker flags in some paths | Reuse central cancellation so async productivity work is cancelled, jobs reach cancelled status and audit transitions are recorded. Regression tests cover both revocation and shutdown. |
| Google dependency could close before dependent workflows/tools | Stop workflows/tools first and drain their async tasks before closing Google. Waiting is bounded; native operations retain cooperative cancellation. |
| Invalid optional voice configuration could fail after allocating clients | Validate voice settings before allocating clients/workers; early-failure regression test verifies this. |
| Password hashing blocked the API event loop | Run serialized sign-in verification in a worker thread. Reject concurrent verification with 429 instead of building an expensive queue. Event-loop responsiveness and real authentication regressions pass. |
| Device revocation could truncate a fixed-length response and cause an HTTP protocol error | Protected responses permit early termination without a fixed content length; internal termination stops private chunks cleanly. ASGI regression and real HTTP browser revocation tests verify this. |
| Google log redaction missed `/api` aliases; other search query strings could be logged | Normalize aliases, redact Google paths and remove all access-log query strings. Tests cover Google message IDs/searches and private memory searches. Existing historical logs are not rewritten. |
| Command controls allowed submissions while productivity was busy | Disable typed/manual voice submission during productivity operations. Existing productivity and voice workflows pass. |
| Documentation could imply an unauthenticated health URL or a fully operational AI assistant | README now explains owner setup, production dashboard URL, restart requirements, live telemetry and setup limits; architecture/API/roadmap updated. |

## Capability evidence

| Capability | What has actually been tested | Remaining limitation |
| --- | --- | --- |
| Backend/startup/shutdown | Full API suite; real TCP loopback startup, production page HTTP 200, protected telemetry HTTP 401 anonymously, graceful shutdown | Not installed as an always-on Windows service. Central computer must be awake and application running. |
| HUD/desktop/mobile | Chromium tests; widths 320/390/768/1024/1440; reduced motion; visual inspection of desktop and phone screenshots; production TypeScript/Vite build | Physical phone and other browsers were not tested. |
| Live system monitoring | Windows CPU counter deltas, RAM, drive free space and uptime sampled on this host; two-second server cache, five-second visible-page polling | CPU needs two samples. GPU utilization unavailable. Measurements are informational, not a performance benchmark. |
| Streaming chat/context | Provider contract and stream/error/stop/truncation handling; follow-up context and temporary extractive summaries using controlled test providers | Actual Ollama generation and response quality unverified; current discovery attempt returned `ollama_timeout`. No invented fallback responses. |
| Memory/personality | Explicit consent, deduplication, search/edit/delete, relevant retrieval, archive permissions, context boundaries, personality preferences and persistence across a backend process restart | Retrieval is bounded lexical matching and summaries are extractive. Quality with real inference remains unverified. Sensitive-data detection is conservative pattern matching, not a guarantee against all secrets. |
| Wake word/STT | Separate detector/recognizer unit tests and synthetic browser microphone flows, consent, start/stop, transcript routing and missing-model handling | Both manual and wake availability currently false. OpenWakeWord/Faster-Whisper dependencies/models missing. Real wake reliability/accent/noise performance and physical microphone untested. |
| Piper speech | Injected synthesis and generated test audio verify output selection, pause/resume/stop/replay, no overlapping output, waveform and feedback suppression | Current speech availability false. Piper/voice missing; audible output, physical output selection and full real voice conversation untested. Pretrained wake limitations remain in VOICE_SETUP.md. |
| Computer tools | Every fixed tool tested independently; real bounded file/system reads; invalid schemas/path escapes/revoked permissions rejected; UI approval/activity/cancel paths | Native app/browser launch handoffs use injected adapters in tests; actual launches deliberately not performed. AI selection uses controlled providers. No shell, file deletion or unrestricted commands. |
| Automation | Ordered plan approval/risk classification, verification, errors, partial reports, cancellation, history and stale permissions tested; real immediate workflow through browser/API | No automatic retry of significant actions. No rollback of completed external effects. APScheduler absent: one real adapter test skipped, injected scheduling tests pass; schedules do not persist across restart. |
| Google Calendar/Gmail/Classroom | Independent controlled official-API response tests, approval/error/refresh contracts, native DPAPI and loopback OAuth mechanics; browser proposal/confirmation flows | No real OAuth client/account consent. Real events/email/classes not read or changed. School administrator/API restrictions remain unknown. Gmail summaries need working Ollama. |
| Personal productivity | Real temporary SQLite task/project lifecycle and restart persistence; synthetic connected-source aggregation, deadlines, class grouping, priorities/schedule, completion, typed and synthetic voice commands | Live connected sources unavailable until authorized; missing sources are labelled. Schedule suggestions use bounded source windows and supplied UTC offset, not a complete calendar optimization engine. No fabricated source data. |
| Authentication/shared devices | Real scrypt/temp SQLite owner/password/code flows; pending/approved/revoked devices, CSRF/host/origin rejection, session expiry, shared revisions, simulated private HTTPS; desktop/mobile browser synchronization and revocation | Real owner account not configured. Tailscale not found on PATH; private HTTPS/tailnet/physical-phone access unverified. No public exposure was enabled. |

## Current readiness check

- Ollama: local request timed out; installed models could not be verified. Configured model remains `qwen3:4b`, following the hardware report's 3B–4B quantized recommendation. No model downloaded.
- Voice input: manual and wake detection unavailable; dependencies or local assets missing.
- Voice output: Piper/model/configuration missing.
- APScheduler: not installed, respecting the earlier installation refusal.
- Tailscale: not detected on PATH; no remote networking configured by this review.
- Owner: real `data/access.sqlite3` absent; setup is a deliberate user step. Synthetic test credentials exist only in isolated test fixtures.
- Production build: about 261 kB JavaScript (80 kB gzip), 25 kB CSS (7 kB gzip). No additional runtime package or animation library introduced.

## Privacy/security boundaries and remaining concerns

Production APIs and voice WebSockets require an approved device even on localhost. Unsafe requests also require CSRF protection. Models propose fixed-schema tools/plans; independent code enforces authorization, approval, input/path restrictions and blocked operations. No unrestricted command facility exists. Google writes require exact separate approval and are excluded from automatic tools.

Owner credentials and session/device proofs are hashed; Google credentials use current-user Windows DPAPI. Approved memory, conversation and productivity SQLite content is **not encrypted at rest**. Protect the Windows account and local storage. Every approved device has the same owner's access; browser registration is not hardware attestation or separate-user isolation. Revocation prevents future access but cannot erase previously downloaded information or undo approved actions. Do not enter passwords into chat/memory. Existing metadata logs are local; retention/rotation is not automatic and history scanning can become slower as logs grow.

This review is not an independent penetration test or a complete dependency-vulnerability audit. No dependency upgrades were attempted. Existing non-failing Starlette TestClient/HTTPX deprecation and test-runner color notices remain; changing test transport dependencies requires separately approved installation and regression checks.

Private remote access must follow [MULTI_DEVICE.md](MULTI_DEVICE.md), including its free-tier/online-computer limitations. Do not bind publicly, forward router ports or enable Tailscale Funnel. Optional native inference cannot be forcibly interrupted safely mid-call; stop discards results/releases frontend capture and native workers finish cooperatively. Tools cannot undo a launch already handed to Windows.

## Verification and reproduction

Backend full suite: **189 run, 188 passed, 1 skipped** (optional real APScheduler). Updated security/monitoring/cancellation regressions: **19 passed**. Chromium full suite: **42 passed**, including desktop/mobile authorization, shared chat, revocation, voice/playback simulations, productivity and live telemetry. Production build, dependency consistency (`pip check`) and whitespace checks pass. Tests use temporary databases, controlled providers and synthetic audio; passing them does not establish real AI or physical audio quality.

From the repository root, using already approved installed dependencies:

```powershell
.\.venv\Scripts\python.exe -B -m unittest discover -s backend/tests -t .
.\.venv\Scripts\python.exe -m pip check
cd frontend
npm run build
npm test
```

First-time owner setup on the central computer (interactive; choose your own password and keep the one-time code private):

```powershell
.\.venv\Scripts\python.exe -B -m backend.security.setup
```

After building, start or restart the backend from the root:

```powershell
.\.venv\Scripts\python.exe -B -m backend.main
```

Open **http://127.0.0.1:8000/** and sign in with the owner credentials and first-device code. Alternatively run `npm run dev` in `frontend/` and open http://127.0.0.1:5173 with the backend running. Stop with Ctrl+C. Configuration changes require restart; `.env.example` is documentation, not an automatically loaded secret file. Production endpoints return 401 before sign-in. Real AI/voice/Google/remote checks require the separate setup documents and user-approved prerequisites; they were not silently enabled.

## Files changed in this review

- Backend: `main.py`, new `core/telemetry.py`, `tools/registry.py`, `security/api.py`, `security/middleware.py`, `integrations/google/privacy.py`.
- Frontend: `components/AssistantCore.tsx`, new `components/SystemMonitor.tsx`, new `hooks/useSystemMonitor.ts`, `pages/HomePage.tsx`, `styles/global.css`.
- Tests: new `backend/tests/test_telemetry.py`, updated `backend/tests/test_security.py`, `frontend/tests/dashboard.spec.ts`.
- Documentation: README, ARCHITECTURE, API, ROADMAP and this report. Earlier phase changes already present in the working tree were preserved.
