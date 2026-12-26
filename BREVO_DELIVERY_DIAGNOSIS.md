# Brevo delivery investigation and fix — 26 December 2026

## Outcome and evidence

Your existing Brevo credentials are recognized. The corrected shared service
sent exactly one approved generic email to the controlled inbox. Brevo accepted
it, and you confirmed **“Received in Inbox.”** No account links or student data
were sent in that message. No credentials/environment files or application
database records were changed by the investigation.

The actual FastAPI listener on port 8000 subsequently returned:

```json
{"status":"ok","email_configured":true}
```

The initial health checks timed out while the development reloader was cycling;
the later successful response came from the running API, not just a separate CLI.

## Confirmed cause of brevo_not_configured

Previously `auth.py` loaded `backend/.env` once at module import with
`load_dotenv(..., override=False)`. `email_service.configuration_errors()` and
`send_email()` then checked `os.environ`, not the current contents of that file.
There was no Pydantic settings layer, no SMTP check on this path and no Brevo
HTTP request when this particular error occurred.

Saving Brevo variables after the process was launched did not update the
process's environment. A Python-source reloader is not a reliable `.env`
configuration watcher. This lifecycle bug was reproduced in automated tests:
the old seeded environment remained empty/stale after a saved file edit; the
new loader immediately recognized the edited values.

Runtime evidence:

- The launch tree used this exact workspace's
  `backend\.venv\Scripts\python.exe -m uvicorn main:app --reload --port 8000`.
  The recorded launch was **11:19:49**; `backend/.env` was last saved at
  **11:23:18**. Windows shows a base Python executable for part of the reload
  process tree, which does not imply a different project installation.
- A fresh application environment load found all four exact expected names in
  the explicit `backend/.env`. The required key and sender were nonblank and
  matched their effective values. No unexpected Brevo variable spelling or
  inherited override was present in that diagnostic process.
- The old `brevo_not_configured` branch runs before `httpx.post`; thus those
  attempts did not reach Brevo and could not appear in its transactional logs.
- After the fix, the live API reports mail configuration ready, and the approved
  controlled email proved that this key/sender combination can send.

## Confirmed cause of the 429

`backup_request()` previously issued a verification token and incremented the
hourly send allowance before `deliver()` checked whether mail was configured.
The profile transaction committed before sending. Therefore a configuration
failure left a valid pending address plus a new token timestamp, and an
immediate Resend hit the normal 60-second guard. Five such failed attempts could
also consume the hourly allowance. Profile HTTP 200 meant the profile was saved;
it was never evidence that mail reached a provider or inbox.

Now configuration-only failures keep the pending address but create no token,
consume no send allowance and return `retry_after: 0`. Once the service is
restored, a new attempt can proceed immediately unless an actual prior send or
provider backoff legitimately still applies. Requests that actually attempt a
send continue to use the 60-second cooldown and five-attempt clock-hour limit.
Failed provider requests still count as attempts to prevent abusive retries.

## What changed

- **`backend/runtime_config.py` (new):** centralized explicit-path dotenv load,
  UTF-8/BOM support, whitespace normalization and mail-file refresh based on file
  metadata. Local file changes refresh mail settings without mutating process
  variables. Real inherited/process variables always take precedence, including
  an explicitly blank value. Railway disables local dotenv loading and uses its
  service variables. Diagnostic output includes sources, presence and mismatch
  booleans, never API keys or credential values.
- **`backend/auth.py`:** reuse that environment loader. Database/session settings
  retain startup semantics; changing the frontend origin/cookie/database settings
  still requires restart. Only local email values are refreshed on demand.
- **`backend/email_service.py`:** use the centralized fresh mail settings for
  preflight and each request. Add safe missing-variable/source diagnostics and
  allowlisted provider error codes. Add a read-only `--check-provider` command.
  Existing HTTPS-only transport, bounded retries and conservative handling of
  ambiguous outcomes remain.
- **`backend/email_templates.py`:** use the same configuration source for links.
- **`backend/recovery/service.py`:** preflight before token/allowance consumption;
  expose backend retry timing on owner-only profile data. Persist longer provider
  cooldowns under a separate key in the existing `RecoveryThrottle` table, so
  they survive reloads/restarts and are shared across workers. This special
  backoff key records a future bucket start and zero count; ordinary hourly
  counters are independent. No schema or record rewrite is needed.
- **`backend/account.py`, `backend/recovery/routes.py`:** apply that durable
  provider backoff after delivery, expose timing metadata/`Retry-After`, and
  preserve the saved pending/old verified addresses.
- **`backend/main.py`:** expose `Retry-After` through CORS and add a non-secret
  email-ready boolean to `/health`. Existing startup diagnostics now identify
  the effective source without printing secrets.
- **`frontend/src/pages/accounts/EditProfile.jsx`:** use server cooldown state,
  disable repeated Resend clicks, show a countdown, honor 429/503 `Retry-After`,
  and restore remaining delay on reload. Per-account session storage supplements
  server state; it contains only a deadline, not an email/token. Existing UET
  components, form, profile popup and account red dot remain.
- Tests: new `backend/tests/test_runtime_config.py`; updates to Brevo transport,
  recovery and sandbox tests plus `frontend/tests/studentFlows.test.mjs`.
- Guides: this report and the updated `BREVO_RAILWAY_SETUP.md`.

No new dependency or database migration is required. The previous, separate
7-day/4-hour policy migration remains documented in the Railway guide; it was
tested only in disposable data, not applied to your application database here.
Unrelated pre-existing edits, including `GuidedComplaint.jsx`, were preserved.
Nothing was committed/pushed or deployed to Railway by this task.

## Provider diagnostics and delivery status

Read-only requests to Brevo's account and sender-list endpoints returned
HTTP 403 with `permission_denied`; the activity endpoint returned HTTP 200.
Those permissions do not establish a failure to send: the actual approved send
was accepted and reached your Inbox. No broader API permissions were requested
or changed. The short message-specific event poll returned no events, so this
report does not claim a provider `delivered` event was observed.

Status is deliberately distinguished:

| Check | Result |
| --- | --- |
| Current file recognized | Verified |
| Actual running API mail readiness | Verified (`email_configured: true`) |
| Brevo acceptance of one approved generic message | Verified |
| Provider delivery event during short polling window | Not observed |
| Controlled Inbox receipt | Confirmed by you |
| Real Student verification/reset emails in this task | Not sent |
| Live HOD escalation email in this task | Not sent |
| Railway deployment | Not performed |

Account verification/reset endpoints and links were tested with mocked delivery,
not against live account records. Your pending addresses are not automatically
marked verified by the generic delivery test. They still require their own
single-use link and explicit confirmation.

## Exact local commands

Correct file location:
`C:\Users\User\Downloads\Sem5\SE Project(Complaint-portal)\backend\.env`.
It already contains your Brevo values; do not replace them with placeholders or
paste them into chat. There is no remaining request to configure the key again.

From the **backend** folder, inspect source/presence flags safely without sending:

```powershell
& .\.venv\Scripts\python.exe -m email_service
& .\.venv\Scripts\python.exe -m email_service --check-provider
```

The second command is read-only; limited API keys can show diagnostic 403s while
sending works. Never enable HTTP wire/debug logging, which can reveal headers.

To load this code into a backend not using auto-reload, stop its existing terminal
with Ctrl+C, then:

```powershell
& .\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000 --reload
Invoke-RestMethod http://localhost:8000/health
```

Once the new code is running, local key/sender edits refresh automatically. If
you intentionally set Brevo variables in the launch shell, they override the
local file; the diagnostic `sources` and mismatch flags identify that. Remove
an unintended shell override in your own terminal and restart, rather than
hardcoding or exposing a key. `FRONTEND_URL` changes require a restart to align
startup CORS/session configuration with new email links.

No migration command needs to run for this fix. Tests from backend:

```powershell
& .\.venv\Scripts\python.exe -m unittest discover -s tests -p 'test_*.py'
& .\.venv\Scripts\python.exe tests/verify_postgres_admin_migration.py
```

From frontend:

```powershell
node --test --test-name-pattern="recovery|backup|profile|verification cooldown|Save success and resend" tests/studentFlows.test.mjs
npm.cmd run build
node deployment-check.mjs
npx.cmd eslint src/pages/accounts/EditProfile.jsx
```

## Railway configuration

1. Deploy this code to API and worker services. Set `BREVO_API_KEY`,
   `BREVO_SENDER_EMAIL`, `BREVO_SENDER_NAME` and production `FRONTEND_URL` in
   **both services' Railway Variables**. A local file is not a Railway variable.
   Do not commit/upload a private `.env` to make production work.
2. Railway environment values take precedence. Restart/redeploy both services
   after changes; a live process cannot see a platform variable edit until the
   platform restarts it. `RAILWAY_PROJECT_ID`/`RAILWAY_ENVIRONMENT_ID` disable
   local dotenv reads; `UNIVOICE_LOAD_DOTENV=false` also explicitly disables them.
3. Use your public frontend HTTPS origin as `FRONTEND_URL`, not the API origin.
   Set frontend build-time `VITE_API_URL` to the public API HTTPS origin and
   rebuild the frontend. No Brevo secret belongs in a `VITE_*` variable.
4. Retain `DATABASE_URL` and the existing cookie configuration. Production uses
   `COOKIE_SECURE=true`; different frontend/API sites require
   `COOKIE_SAMESITE=none`, subject to browser cross-site-cookie policy. Common-site
   custom domains remain preferable where browsers restrict third-party cookies.
5. Preserve the worker command `python deploy.py worker`, no App Sleep, and the
   approved email activation flag. Normal emails remain due seven days after
   acceptance; urgent emails four hours after acceptance. Existing access checks,
   response/resolution exclusions and outbox duplicate protection remain.
6. Check the API `/health` readiness and safe startup source flags. Do not treat
   restricted account/sender-list diagnostic APIs as proof that sending fails.
   Inspect Brevo's transactional dashboard if provider event access is restricted.

For controlled manual account verification, Save a pending backup address,
wait for the sent response, then confirm its received link. Resend is disabled
until the server countdown reaches zero. Replacement retains the old verified
address until confirmation. Forgot Password continues using only the verified
address with a generic response and session invalidation on successful reset.
Do not resend multiple real tests just because provider events lag; this task's
single approved generic send already reached your Inbox.

## Verification checks

All **101 backend regression tests passed** with isolated fixtures and mocked
delivery. This includes verification, replacement, reset, provider failures,
configuration refresh and the normal-seven-day/urgent-four-hour HOD workflows.

Automated tests cover stale-file reload, seeded environment precedence,
Railway/process overrides (including blank overrides), UTF-8/BOM and whitespace,
configuration preflight with zero tokens/allowance use, immediate retry after
repair, normal cooldown/hourly limits, durable provider backoff, backup address
privacy/replacement, secure verification/reset tokens and session revocation,
Brevo failures/timeouts/idempotency, 7-day/4-hour deadlines and HOD authorization.

Nine relevant frontend integration tests passed, including restored countdowns,
disabled duplicate clicks, provider 503/429 timing and profile reminders.
Production build, SPA verification/reset/HOD route smoke checks and targeted
ESLint passed. The unrelated full guided-form suite was not changed to conceal
pre-existing failures.

PostgreSQL integration passed in generated database
`univoice_admin_schema_test_5a3072176671417fbe8dcb3ab2bd04e5`, then removed it.
It verified old-schema compatibility/reruns, saved acceptance times, both
deadlines, scoped HOD WebSockets, recovery token concurrency and concurrent
outbox claims with delivery mocked. No destructive test used live records.
