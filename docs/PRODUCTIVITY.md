# Personal productivity

The **PERSONAL PRODUCTIVITY** panel combines explicitly saved tasks/projects with selected, actually connected Calendar/Classroom sources and approved project memories. It never substitutes example assignments, deadlines or events for an unavailable source. No new dependencies, models, credentials or system settings are required or installed.

## Run and use

```powershell
# Repository root, first terminal
.\.venv\Scripts\python.exe -B -m backend.main
# Second terminal
cd frontend
npm run dev
```

Open `http://127.0.0.1:5173`, expand PERSONAL PRODUCTIVITY, select local storage and desired sources, approve and apply. This creates ignored `data/productivity.sqlite3`, independently of chat memory. Checking default status creates no database or Google requests. On later page loads choose **Refresh daily productivity overview**; the dashboard does not silently poll Google.

Google sources need independent enablement/OAuth in GOOGLE PRODUCTIVITY. See [GOOGLE_INTEGRATIONS.md](GOOGLE_INTEGRATIONS.md). Memory must separately be enabled for approved project references. Productivity approval never grants Google access or enables memory.

The timestamped overview displays source availability, deadlines, class-grouped coursework, upcoming events, prioritized candidates, suggested work blocks, local tasks and project progress. Missing/disabled/denied/timed-out sources are unavailable, partial or unselected. Empty results are not proof that no responsibilities exist elsewhere. Gmail is not automatically scanned for inferred deadlines.

## Tasks, projects and privacy

Task creation requires approval of the displayed title, optional due date, priority, estimate and project link. Completion/reopening is an explicit confirmed local action. Dates are user-supplied date-only values or offset-aware API timestamps; a spoken “tomorrow” inside a task title does not silently become a due date. The displayed default estimate is 30 minutes and can be changed before saving.

Projects are created locally or explicitly copied from approved project memories. The copy uses the first 200 characters as its name and retains the memory reference ID; it does not rewrite memory. Progress counts completed/total linked local tasks. With no linked tasks progress is unknown. A task percentage does not estimate total project effort or infer progress from prose.

**Track assignment locally** imports an actual record from the current five-minute source snapshot after confirmation. The server checks source identity and current Classroom permission revision; arbitrary client records cannot masquerade as Google assignments. Source IDs and normalized local fingerprints prevent duplicates. Completing an imported task stops it reappearing as an open planning candidate, but Classroom completion remains unknown. Nothing is submitted or completed remotely.

Local task titles are limited to 300 characters. A longer source title remains visible unchanged; import gives a clear limit error so you can create a shortened manual task without a silent content rewrite.

The existing conservative sensitive/authentication detector rejects potentially sensitive titles. It can produce false positives and cannot recognize every secret. Never enter credentials. Local task SQLite is not encrypted; Windows account/filesystem protection applies. OAuth credentials remain in their separate DPAPI store. Existing memory/chat consent remains unchanged. Productivity replies are not silently sent to Ollama or archived as chat.

Disabling productivity blocks reads/writes and clears current dashboard snapshots while preserving saved records. Re-enabling restores them. Only approved task/project fields and settings persist. Source snapshots/schedules remain in bounded process/browser memory. There is no delete operation. `JARVIS_PRODUCTIVITY_ALLOWED=0` prohibits enablement. Local enablement/source selections persist after restart; Google integration enablement still resets off.

## Source coverage and unknowns

- Calendar: primary calendar from the selected day through the next seven days; three pages/150 events. Caps produce partial status. Transparent/cancelled events do not block work. All-day end dates are exclusive.
- Classroom: up to 20 active permitted classes and two pages/100 published coursework items per class, with four concurrent class reads. Caps/per-class failures are disclosed. Original titles/due fields are used. Missing/invalid due fields stay unknown. Date-times use UTC converted with the requested offset; date-only values retain date precision. Existing scopes do not provide submission/completion status, so the app never claims the work is still unfinished.
- Memory: approved project entries only, when both memory and its productivity source flag are enabled. Text is a reference, not a structured deadline or progress claim. Importing for tracking is separate and approved.
- Local records: actual saved tasks, including completed ones for progress counts. Limits: 1000 tasks and 200 projects.

Each remote source query has a 15-second bound. Permission changes during refresh discard affected results. Google permission changes made in this dashboard clear the visible snapshot; refresh again. Cross-tab/external changes may leave an older timestamped snapshot visible until refresh, but assignment imports still revalidate permissions. No fetched remote records are automatically written to SQLite.

## Priorities, suggestions and summaries

Priorities are deterministic: past-due-date candidates, then selected-day deadlines, then others; within groups use explicit high/normal/low priority, due date and stable title order. Assignment completion is always unknown. The deadline view covers the next seven days plus past due-date candidates, labelled accordingly.

Schedule suggestions use the displayed work window (initially 09:00–17:00), user task estimates and labelled 30-minute Classroom assumptions. They avoid retrieved busy intervals and elapsed time today. All-day events can block the whole window. Items that do not fit are unscheduled. With no actual candidates no work blocks are invented.

Missing, partial or invalid Calendar coverage makes suggestions **provisional**, with a conflict warning. Even source-checked schedules cover only retrieved primary-calendar data. The selected date's browser-provided UTC offset is used; no timezone package is installed and cross-zone/DST transitions are not predicted. Durations and the work window are assumptions. Suggestions never create Calendar events.

Summaries directly list actual candidate names, source attribution, counts and unknowns; Ollama is not required. Project, assignment and schedule commands return focused summaries from the same records.

## Voice/text commands

- “JARVIS, what do I have to do today?”
- “Show me my upcoming assignments.”
- “Organize my schedule for tomorrow.”
- “Give me an overview of my projects.”
- “Add Read chapter three to my task list.”
- “Add this to my task list.” — asks for a title; no explicit item is selected.

These route before ordinary AI chat. Schedule “tomorrow” is relative to today's local date, not a stale dashboard date. Named task commands prepare a draft; saving requires approval. Ambiguous references never guess from conversation text. Unrecognized commands retain normal chat behavior.

Recognized speech and source replies appear in conversation, labelled Productivity and excluded from Ollama context/chat archives. Existing opt-in Piper can speak replies. Existing microphone consent, wake/manual activation and device/model handling remain unchanged. Real recognition/playback requires approved voice prerequisites; none were installed/downloaded. Voice tests use synthetic audio/transcripts, not physical recordings.

## Automation and API v0.10

The predefined read-only `productivity_overview` tool uses the same service. It cannot save/complete tasks or write Google data. Tool, productivity and source permissions must allow it. **Plan overview in automation** creates a pending plan, never execution/approval. Review/start it in WORKFLOWS; automatic use needs explicit opt-in to this eligible read-only tool. Existing result verification, metadata-only history and cancellation apply. APScheduler remains uninstalled.

All `/productivity` routes require the existing local session token/Host/Origin protection and use `Cache-Control: no-store`.

| Route | Contract |
| --- | --- |
| `GET/PUT /productivity/settings` | Approved local enablement and `use_calendar/use_classroom/use_memory` flags |
| `POST /productivity/overview` | `{day:"YYYY-MM-DD",utc_offset_minutes:-420,work_start:9,work_end:17}`; omitted day uses today; ±90-day bound |
| `POST /productivity/tasks` | `{title,due_at,priority,estimated_minutes,project_id,approved:true}` |
| `PUT /productivity/tasks/{id}/completion` | `{completed,approved:true}` |
| `POST /productivity/projects` | `{name,approved:true}` |
| `POST /productivity/projects/from-memory/{id}` | Approved copy of an approved project reference |
| `POST /productivity/tasks/from-assignment` | `{snapshot_id,assignment_id,approved:true}` |
| `POST /productivity/command` | Day fields plus `text`; reads/draft preparation only |
| `POST /productivity/workflow` | Pending overview workflow; no execution |

## Tests

```powershell
# Repository root
.\.venv\Scripts\python.exe -B -m unittest backend.tests.test_productivity -v
.\.venv\Scripts\python.exe -B -m unittest discover -s backend/tests -v
.\.venv\Scripts\python.exe -B -m pip check
# frontend directory
npm run build
npm test
```

Tests cover actual temporary SQLite persistence, source imports, memory/project tracking, task completion, unavailable sources, timezone/all-day conflicts, draft-only commands and real automation execution with injected source adapters. Browser tests cover create→review→complete→project progress→reload, source warnings, typed routing and synthetic microphone→productivity conversation. Fixtures are confined to tests, never application data.

Live Google credentials/consent and voice assets are unavailable here. Account-specific data, physical speech recognition/wake detection and playback remain unverified. No real assignments, deadlines or events were fabricated.

Verification: full backend regression passed (one existing real-APScheduler test skipped), all 16 productivity tests passed after final import validation, all 38 Chromium tests passed, and TypeScript/Vite build, dependency consistency and whitespace checks passed. Tests used isolated SQLite files and synthetic source/audio fixtures. The default personal productivity database was not created; productivity and external integrations were left off.
