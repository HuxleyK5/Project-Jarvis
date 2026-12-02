# Phase 7: one private assistant, authorized browsers

JARVIS still has one central Windows backend and one set of memory, productivity, model and integration services. Desktop and responsive mobile browsers connect to that same backend. Production APIs now **require owner authentication and an approved browser-device session**, even on localhost. There is no public signup or remote owner-setup endpoint.

No network software/dependency was installed, no firewall/router/power setting was changed, and no remote listener was opened during implementation. The backend remains bound to loopback and rejects non-loopback configuration. Tailscale was not detected on PATH; an actual private-network deployment and physical phone connection remain to be verified after your setup.

## Local owner setup

From the project root on the central computer:

```powershell
.\.venv\Scripts\python.exe -B -m backend.security.setup
```

The interactive command asks for an owner username and a 14–128-character password using hidden password input. Do not put the password in source, environment variables, command arguments or chat. It creates `data/access.sqlite3` and prints a one-time browser-approval code valid for 15 minutes. It refuses to overwrite an existing owner.

Build and start normally:

```powershell
# frontend directory
npm run build
# repository root, another terminal
.\.venv\Scripts\python.exe -B -m backend.main
```

Open `http://127.0.0.1:8000/` for the built desktop interface. The backend serves this build plus same-origin `/api/*` routes. Development still uses `npm run dev` in `frontend`, at `http://127.0.0.1:5173`; it also requires authentication. Remote devices must use the production build/private HTTPS route, not the Vite development server.

Sign in with the owner credentials, a recognizable name for this browser, and the one-time code to approve the first browser. The code is consumed once. Subsequent browsers sign in with the same owner credentials but remain **pending** until approved from an already authorized browser. Compare the displayed device name **and ID** before authorizing; a label alone is not identity proof. If all approved browsers are unavailable, local OS access can issue a new approval code:

```powershell
.\.venv\Scripts\python.exe -B -m backend.security.setup --new-device-code
```

This recovery command still requires the existing owner password at sign-in. It does not reset a forgotten password or bypass Windows account security. A revoked browser cannot regain access just by signing in; explicitly reauthorize it from an approved browser, or intentionally register a fresh browser with a local recovery code.

## Private encrypted remote access

Use **Tailscale Serve**, never Funnel, public port forwarding, UPnP, a public tunnel, or a `0.0.0.0` application binding. Serve exposes an HTTPS route only within the private tailnet. Both central computer and phone need the Tailscale client and must be signed in to your authorized private network. Installation, VPN/account changes and network policy changes require your own approval; JARVIS does not perform them automatically.

After separately installing/configuring Tailscale, review its device approvals and restrict its access policy to your intended user/devices and the central server's HTTPS port. Follow the official [Serve guide](https://tailscale.com/docs/features/tailscale-serve) and [CLI reference](https://tailscale.com/docs/reference/tailscale-cli/serve). Do not enable Funnel. Serve requires tailnet HTTPS certificates/MagicDNS; creating those is an explicit networking setup step, not something this application silently changes.

The command to run manually after reviewing that setup is:

```powershell
tailscale serve --bg --https=443 http://127.0.0.1:8000
```

Use the exact private HTTPS origin printed by Serve, such as `https://central.your-tailnet.ts.net`. Stop/restart the backend with that origin configured in its terminal:

```powershell
$env:JARVIS_REMOTE_ORIGIN = 'https://central.your-tailnet.ts.net'
.\.venv\Scripts\python.exe -B -m backend.main
```

Environment examples are not automatically loaded. Replace the example with your actual origin, without a path. The application accepts only one configured HTTPS `.ts.net` origin on the standard HTTPS port. The proxy must forward the original host and `X-Forwarded-Proto: https`; only a loopback upstream peer is trusted. Uvicorn's generic proxy-header interpretation remains disabled. Other remote hosts, plain HTTP and forged forwarded requests outside that configuration are rejected. Tailscale identity headers do not replace the JARVIS password/device check.

Open the private URL in the phone's browser, sign in to JARVIS, and approve the pending device from your authorized desktop browser. No backend LAN/public port is needed. To verify privacy, disconnect Tailscale on a test device and confirm that the private URL is unreachable. Then reconnect and confirm that an unapproved JARVIS browser is still denied. Turning off Serve manually with `tailscale serve --https=443 off` removes that proxy; review `tailscale serve status` to check the active route.

### Free-plan limits, checked December 2, 2026

Tailscale's Personal plan is for non-commercial personal use. Current published limits include **six users**, unlimited user devices, three ACL groups, 50 tagged resources and 1,000 ephemeral-resource minutes per month. Business/team use and additional limits can require paid plans. No paid API is mandatory for JARVIS. These are provider-controlled limits and can change; check [official pricing](https://tailscale.com/pricing) and [free-plan documentation](https://tailscale.com/docs/account/manage-plans/free-plans-discounts) before setup. Tailscale uses hosted coordination; it is not an entirely self-hosted networking service. No public hosting or always-on cloud copy of JARVIS is introduced.

## Authentication and device revocation

- The owner password uses a random salt and scrypt (`N=131072`, `r=8`, `p=1`); plaintext passwords are not stored. Login is serialized and rate-limited to ten attempts per five minutes, persisted across restarts.
- A browser has an opaque HttpOnly device-proof cookie and a separate HttpOnly session cookie. Only hashes of these secrets are stored centrally. Sessions expire after 12 hours; the browser's device cookie lasts 30 days. New registration still needs approval even with the password.
- Remote cookies are Secure and SameSite=Strict. Local HTTP cookies are accepted only through the loopback development path. Unsafe API requests additionally require a CSRF token read through the authenticated same-origin session endpoint. WebSockets require the authenticated cookie pair and an allowed Origin.
- The **AUTHORIZED DEVICE** control lists approved/pending/revoked registrations. Each approved browser represents the same owner and has the same central permissions. There are no separate family/team roles in this phase. Authorization is for a browser profile, not hardware attestation; incognito/different browsers register separately.
- Revocation deletes that device's sessions and denies its future requests immediately. Active chat chunks and voice frames are rechecked, so subsequent private data is not delivered after revocation. The UI notices via session polling and unmounts the dashboard. Other approved devices stay signed in. Revocation cannot erase data already seen/downloaded or undo an action already handed to Windows/Google.
- A stolen browser profile or compromised process running as the same Windows user is outside this layer's protection. Protect the central account and authorized devices. Device labels, IDs and times are metadata; IP/fingerprint tracking is not collected.

All API families, docs/schema routes and voice WebSockets are protected. Minimal `/auth/session`, credential-checked `/auth/login` and logout plus public compiled login assets are the exceptions. Production configuration has no unauthenticated development-mode flag. Test authentication doubles exist only in explicit isolated test factories.

## Shared conversations and memory

In **SHARED CONVERSATIONS**, explicitly approve central conversation storage. It defaults off and uses `data/conversations.sqlite3`, separate from the existing approved-memory database and archived-history setting. Create/select a shared thread; the main chat input now uses it on every device selecting that thread. Private session chats are not silently copied. Switching back restores this browser's session-only conversation.

Only completed ordinary AI exchanges are saved. Sensitive-pattern checks can reject an exchange, and the UI reports when it was not synchronized. Productivity source replies and wake acknowledgements remain private session content, outside AI context and shared storage. Existing memory settings/approvals are not automatically enabled by conversation sharing. Shared chat text is ordinary local SQLite data, not encrypted at rest; Google OAuth credentials remain DPAPI-protected.

The server supplies authoritative recent conversation context, rather than accepting a second device's old assistant transcript. A revision and unique request ID prevent stale concurrent turns and request replays. On conflict, refresh/review before manually sending again. There is no silent merge or automatic resend. Threads allow at most 2,000 exchanges; the UI shows the latest 100 and the model receives a bounded recent window. At most 100 shared threads are supported.

Conversation polling is every four seconds. Approved memory is already one central SQLite service: save/edit/delete from one authorized device changes that same store. A memory view that has been explicitly loaded refreshes its current query every ten seconds; it never automatically saves new memories. Disabling sync stops shared reads/writes but preserves stored threads for later explicit re-enablement. No destructive shared-history deletion feature was added.

## The central computer can be offline

There is no second AI backend or offline command queue. When the central computer sleeps, powers off, loses networking, or the VPN disconnects, the interface reports loss of connection and labels retained data stale. It does not claim an action completed or replay typed requests after reconnecting. Existing tabs can show the outage; a fresh page load/reload while the central server is unreachable may show the browser's own offline page because no private-data service worker/cache was added. Once reachable, refresh/sign in again if needed and manually retry intended actions.

The central computer must run the backend and local AI/optional voice services for those capabilities to work. No autostart, power setting, model download or service installation was configured. Mobile microphone/playback uses that browser; application/file tools act on the central Windows computer. Complete/renew Google **Desktop OAuth consent on the central browser**, because its loopback callback cannot finish on a remote phone. Previously connected Google data remains accessible to authorized remote devices under existing permissions.

## API v0.11

Production serves built frontend assets at `/`, and aliases `/api/*` to the existing routes for one-origin access. `/health` and `/openapi.json` now require an approved session.

| Route | Contract |
| --- | --- |
| `GET /auth/session` | Minimal setup/auth/current-device status and same-origin CSRF token |
| `POST /auth/login` | `{username,password,device_name,authorization_code?}`; register/sign in, set HttpOnly cookies |
| `POST /auth/logout` | Clear this session; device registration is retained |
| `GET /auth/devices` | Approved-device-only registration list |
| `PUT /auth/devices/{id}` | `{approved:true/false}`; authorize or revoke one device |
| `GET/PUT /shared/settings` | `{enabled,approved:true}` for central completed-chat persistence |
| `GET/POST /shared/conversations` | List/create (`{title}`) shared threads |
| `GET /shared/conversations/{id}` | Authoritative recent exchanges and revision |
| `POST /chat` | For shared mode: one new user message plus `shared_id`, `shared_revision`, `shared_request_id`; no client transcript, summary, or duplicate archive-save flag |

All unsafe authenticated requests require `X-Jarvis-CSRF`; existing tool routes additionally retain their session header. The frontend supplies these automatically; tokens are not stored in localStorage or query strings.

## Verification and limitations

```powershell
# Repository root
.\.venv\Scripts\python.exe -B -m unittest discover -s backend/tests -v
.\.venv\Scripts\python.exe -B -m pip check
# frontend directory
npm run build
npm test
```

Backend security tests exercise real scrypt/SQLite owner setup, single-use codes, pending registration, approval/revocation, CSRF/origin/host checks, cookie binding/expiry, blocked anonymous APIs/WebSockets, shared context/concurrency/privacy and central memory. A streaming test verifies private chunks stop after revocation. HTTPS/proxy/cookie behavior is tested with simulated private-origin ASGI requests; it does not claim a real VPN/certificate deployment.

Browser tests use separate isolated loopback servers and temporary databases. The security server has production authentication with synthetic test credentials; legacy tests use an explicit test-only identity double on a different port. These test factories are never selected by the production launcher or environment flags. Tests cover a desktop authorizing a 390px touch browser, bidirectional chat synchronization, revoking only that phone, narrow-screen login, and offline/recovery without queued chat. Physical phones, tailnet routing and real certificate issuance remain unverified until your network setup. No real owner credentials were created by the agent.

Verification: 181 backend tests passed, one existing real-APScheduler test skipped; all 41 Chromium tests passed. The production frontend build, Python dependency consistency and whitespace checks also passed. Security-specific backend/browser tests were rerun after the final logout/proxy-fixture refinements. The real central server was restarted with authentication enforced; owner setup/shared-history storage remain unconfigured/off. No personal access or conversation database was created by verification.
