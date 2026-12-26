# UniVoice Brevo email and Railway setup

This guide supersedes the earlier Gmail/SMTP setup documents. The application
now sends all account and HOD escalation emails through Brevo's HTTPS API.
There is no SMTP or Resend send fallback. Existing secrets in your private
`.env` were neither edited nor printed; old SMTP variables are simply unused.

**26 December follow-up:** the configuration lifecycle and resend cooldown issue
is fixed. Mail settings now refresh from the explicit local file, and the live
API health response reports `email_configured: true`. One approved controlled
message was accepted by Brevo and the recipient confirmed Inbox receipt. See
`BREVO_DELIVERY_DIAGNOSIS.md` for evidence, current checks and configuration rules.

## Implemented behavior

- Student profile Save and Resend call the shared Brevo sender and report sent
  only after HTTP 201 with a nonempty `messageId`. Failures keep the address
  pending, retain an older verified address and show a retry message.
- New students still require a verified backup email for profile completion.
  The setup popup and account dot remain driven by saved server profile data.
  Existing students can add/replace a backup address. University email remains
  the login identifier; backup addresses remain owner-only.
- Forgot Password still returns the same generic response for every request.
  Only an active Student with a verified backup address receives a reset link.
  Existing random, hashed, expiring, single-use token and password/session rules
  are reused. Tokens expire after 60 minutes for verification and 20 for reset.
- Both links use `FRONTEND_URL` and their existing frontend routes, with tokens
  in URL fragments. Visiting a verification page alone makes no change: the
  student explicitly confirms ownership there.
- As confirmed in this task, escalation deadlines start from the **persisted
  Admin acceptance timestamp**: **normal 7 days (168 hours), urgent 4 hours**.
  Opening/acknowledging does not start the timer. The same service governs
  manual and automatic escalation; existing Admin review and access rules remain.
- Accepted, unanswered cases are checked automatically without a browser. The
  scheduler catches overdue records on restart. Progress, staff responses,
  review/completion, rejection and resolution exclude cases. The email worker
  locks and rechecks the complaint immediately before sending, so a response
  cannot commit while that protected send is in progress.
- HOD emails include tracking ID, title, priority, submission date, category,
  escalation date and an authenticated HOD link. No student account identity,
  description, attachments or private notes are emailed. Anonymous titles remain
  behind login because free text may identify the student.
- The active repository uses **designated-HOD routing**, with legacy department
  access preserved for historical cases. This implementation reuses that current
  routing and recorded recipient; it does not broaden other HODs' permissions or
  restore incompatible department matching.

## Reliability and duplicate protection

The existing PostgreSQL outbox is reused. It stores the intended recipient,
frozen payload, claim, attempts, next retry, provider ID and acceptance time.
`FOR UPDATE SKIP LOCKED` coordinates workers; committed claims survive restarts.
One successful send records one HOD email-sent milestone and alert timestamp.
It does not manufacture delivery/open events or mark the HOD notification read.

Every request carries a stable UUID idempotency key. Account keys derive from
the token hash; escalation keys are the persisted outbox ID. The sender retries
only definite connection failures, at most three attempts, and short HTTP 429
waits. Longer `Retry-After` values are returned to account flows and persisted
for outbox retries with backoff. API error bodies, credentials and links are
never logged. No email failure reverses escalation or loses a complaint.

Brevo's documented idempotency window is 30 minutes. After a read timeout, 5xx,
duplicate-key response without an original message ID, or interrupted claim,
the application cannot safely infer acceptance. Such escalation jobs are held
as `delivery_uncertain`, rather than blindly retried after provider deduplication
expires. Inspect Brevo logs and the existing staff email tracking record before
deliberately requeuing an uncertain job. SMTP-era uncertain jobs also stay held.
This prevents automatic duplicates at the cost of operator reconciliation for
ambiguous outcomes; exactly-once delivery cannot be proven after a lost response.
[Brevo idempotency documentation](https://developers.brevo.com/docs/heterogenous-versions-batch-emails).

## A. Create and prepare Brevo

1. Create/sign in to your Brevo account and finish its account verification.
   Confirm transactional sending is active and the account has sending capacity.
2. In **Settings → Senders, Domains, IPs**, add your sending domain and follow
   Brevo's DNS instructions. Publish the exact verification/DKIM/DMARC records
   shown for your domain; retain them after verification. Use a domain you own.
3. Add a sender with the display name `UniVoice | UET Lahore` and an address on
   that domain. Complete any sender-address confirmation requested by Brevo.
   A free Gmail address cannot authenticate ownership of gmail.com; do not
   assume your old Gmail SMTP sender is automatically an authorized Brevo sender.
4. In **SMTP & API → API keys**, generate a named **API key**, not an SMTP key.
   Store it only in the backend's private environment. Follow any Brevo account
   IP authorization prompt, including for Railway's egress if your account
   restricts source IPs.

Official instructions: [sender creation](https://help.brevo.com/hc/en-us/articles/208836149-Create-a-new-sender-From-name-and-From-email),
[domain setup](https://help.brevo.com/hc/en-us/articles/35852083084178-Domain-setup-for-better-email-deliverability),
and [API-key setup](https://developers.brevo.com/reference/quickstart-reference).

## B. Local private configuration

Enter your own values locally in `backend/.env`; do not paste secrets into chat
or commit the file. `.env.example` contains placeholders only.

```dotenv
BREVO_API_KEY=YOUR_PRIVATE_BREVO_API_KEY
BREVO_SENDER_EMAIL=notifications@YOUR_VERIFIED_DOMAIN
BREVO_SENDER_NAME=UniVoice | UET Lahore
FRONTEND_URL=http://localhost:5173
COOKIE_SECURE=false
COOKIE_SAMESITE=lax
UNIVOICE_RUN_ESCALATION_WORKER=true
# Enable only after approving actual queued recipients:
UNIVOICE_ESCALATION_EMAIL_ENABLED=false
```

Keep your existing local `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER` and
`DB_PASSWORD`. `DATABASE_URL` is also supported and takes precedence if present.
`FRONTEND_URL` takes precedence over legacy frontend URL settings for both CORS
and email links. Use the exact frontend origin, with no subpath/query/fragment.
Set `frontend/.env` to `VITE_API_URL=http://localhost:8000` if its existing default
does not match your API. No `VITE_*` variable may contain the Brevo key.

Check configuration from the backend folder (no network call or email send):

```powershell
& .\.venv\Scripts\python.exe -m email_service
```

The follow-up local check recognizes both required Brevo settings. Local key and
sender changes now refresh automatically; platform-provided variables take
precedence. On Railway, restart/redeploy after changing service variables.
The old Gmail disconnect/535 path is no longer used.

## C. Installation, migration and local checks

From the backend folder, using the existing Python 3.10 environment:

```powershell
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt
& .\.venv\Scripts\python.exe -m unittest discover -s tests -p 'test_*.py'
& .\.venv\Scripts\python.exe tests/verify_postgres_admin_migration.py
```

No new SDK/dependency is required: the existing `httpx` installation supplies
HTTPS. The PostgreSQL verifier creates and drops only its own generated local
test database, with delivery mocked. It requires local CREATEDB permission.

The existing rerunnable migration now has a new policy marker and recalculates
still-unanswered, accepted, un-escalated deadlines from original acceptance
times. It preserves complaints, priority/audit history, acceptance timestamps,
existing sent messages and escalation history. No new table/column is required.
After approving the target database, apply it from backend:

```powershell
& .\.venv\Scripts\python.exe -m staff.setup migrate
```

**This task did not run that command against the application/live database.**
Run the migration before enabling the new scheduler in that database.

Restart the backend so its process reloads private environment changes:

```powershell
& .\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000 --reload
```

From frontend:

```powershell
npm.cmd run dev -- --port 5173 --strictPort
```

Production build/link-route checks from frontend:

```powershell
npm.cmd run build
node deployment-check.mjs
node --test --test-name-pattern="recovery|backup|profile" tests/studentFlows.test.mjs
```

For a standalone scheduler, set `UNIVOICE_RUN_ESCALATION_WORKER=false` on the
web process and run a separate backend terminal with:

```powershell
& .\.venv\Scripts\python.exe deploy.py worker
```

The worker runs continuously, sweeps deadlines every second and outbox mail
every five seconds. Actual mail additionally requires
`UNIVOICE_ESCALATION_EMAIL_ENABLED=true`. Both modes use database locks, so
accidental overlapping workers do not intentionally send a job twice.

## D. Railway backend, database and frontend

1. Create/link your Railway project, add PostgreSQL, and create a backend service
   from this repository with root directory `backend`. Set its config file to
   `/backend/railway.json` if Railway does not discover it automatically. The
   included runner binds to `0.0.0.0` and Railway's `PORT`.
   Set `RAILPACK_PYTHON_VERSION` explicitly to the Python version validated for
   your deployment rather than accepting an unrelated builder default. Local
   checks here used Python 3.10. Railpack documents the available version controls
   in its [Python guide](https://railpack.com/languages/python/).
2. Add `DATABASE_URL=${{Postgres.DATABASE_URL}}`, using your database service's
   actual name in the reference. Use private service networking when available.
   The application normalizes the URL to its existing psycopg driver. Do not
   copy a database password into source code.
3. Generate a public backend HTTPS domain. Set the backend's Brevo key/sender
   variables and the final **frontend** HTTPS origin as `FRONTEND_URL`.
4. Set `COOKIE_SECURE=true`. When frontend and API are on different sites, set
   `COOKIE_SAMESITE=none`; local HTTP must keep `lax` and secure=false. For browsers
   restricting cross-site cookies, use frontend/API custom domains under one
   common site. Existing session/role checks remain mandatory.
5. Keep `UNIVOICE_RUN_ESCALATION_WORKER=false` on the API if using the separate
   worker below. Keep email activation false until recipients/queued jobs and
   migration are approved. Health checks use `/health`.
6. Create a frontend service with root `frontend` and config file
   `/frontend/railway.json`. Set **build-time** `VITE_API_URL` to your public backend
   HTTPS URL, then rebuild. The included production server serves `dist` and
   supports direct `/verify-backup-email`, `/reset-password` and HOD links.
7. Generate its HTTPS domain; update `FRONTEND_URL` on both API and worker to this
   exact URL. Redeploy/restart the affected services. A later API URL change
   requires rebuilding the Vite frontend.

Keep existing model/AI configuration as required by your installation. The ML
model and guide index are not prerequisites for sending email; the existing
unavailable-classifier fallback remains urgent. If local models are enabled,
provide the same existing model artifacts/resources on Railway. Do not store
outbox/token state on ephemeral filesystem storage: it already lives in
PostgreSQL. Private uploads/model volumes remain separate deployment concerns.

Official Railway references: [FastAPI deployment](https://railway.com/guides/fastapi),
[build/start commands](https://docs.railway.com/builds/build-and-start-commands).

## E. Railway persistent scheduled worker

1. Create a second backend service from the same commit/root `backend`. Choose
   `/backend/railway.worker.json` as its config file, or set its start command to
   `python deploy.py worker` and restart policy to **Always**.
2. Give it the same PostgreSQL reference, Brevo variables, `FRONTEND_URL` and
   existing classifier settings. Keep its public networking disabled.
3. Disable Serverless/App Sleep for the worker. It must remain running for exact
   deadline checks without an active browser or web request.
4. With worker/email activation off, approve and run the data-preserving migration
   **once** from a Railway service shell: `python -m staff.setup migrate`. The
   migration is safe to rerun; this guide deliberately does not enable an
   automatic live pre-deploy migration without your approval.
5. Confirm the existing authorized HOD configuration. If needed, in the same
   service shell run `python -m staff.setup designate-hod YOUR_EXISTING_HOD_EMAIL`.
   Do not designate an arbitrary account. Historical recorded recipients remain.
6. After reviewing queued recipients, enable
   `UNIVOICE_ESCALATION_EMAIL_ENABLED=true` on the worker and restart it.
   It processes overdue eligible cases immediately and retains retry state in
   PostgreSQL across restarts. Existing HOD bell/WebSocket behavior remains.

A persistent worker is used rather than a Railway cron interval, which can add
interval/startup latency. If you deliberately choose cron instead, its command
must be the finite `python -m staff.escalation` sweep, not `--worker`, and you must
accept that schedule latency. Do not configure both without understanding that
the one-shot sweep explicitly sends mail even if the continuous activation flag
is false. [Railway worker/cron guidance](https://railway.com/guides/run-cron-jobs-background-workers-railway),
[restart policies](https://docs.railway.com/deployments/restart-policy).

## F. Controlled live tests after approval

No real email or Brevo API request was made during implementation. Before any
manual live test, approve a controlled inbox/account and review queued recipients.

1. Once sender/key configuration is complete, optionally send one generic test
   from backend: `& .\.venv\Scripts\python.exe -m email_service --test-to YOUR_TEST_INBOX`.
   Check provider acceptance separately from actual inbox/spam receipt. Brevo's
   transactional logs are the authority for its delivery/bounce state.
2. Sign up as a controlled Student, save name and backup email, and confirm
   pending reminders. Use the received verification link and click confirmation.
   Confirm reminders clear only after server verification.
3. For a pending address, wait the cooldown and Resend once. Confirm the old link
   fails and the new link verifies. Failed sending must leave verification pending.
4. Replace an already verified address. Before new verification, Forgot Password
   must still send only to the old verified address; afterwards only to the new.
5. Use Forgot Password with the university login email. Reset through the link,
   sign in with the new password, and confirm old sessions fail. Unknown accounts
   and accounts without verified backup addresses must receive the same response.
6. Use only controlled HOD/Student records on a staging database. Accept normal
   and urgent cases, advance acceptance timestamps in that isolated test database
   using the automated controlled-clock tests, and observe due escalation, HOD
   inbox/bell and one email. Do not age real production records for testing.
   Respond/resolve before delivery and confirm cancellation. Restart/overlap the
   worker and confirm no second email for an accepted job.
7. Confirm production email links open the frontend rather than the backend,
   and HOD links require the intended HOD's authenticated session.

Brevo transport details: [transactional endpoint](https://developers.brevo.com/reference/send-transac-email).
SMTP send/open tracking is not inferred from Brevo acceptance. New Brevo delivery
or open webhook tracking was not requested; historical tracking records remain.

## Files and checks

Runtime/configuration changes: `backend/email_service.py`, `email_templates.py`,
`auth.py`, `main.py`, `priority.py`, `recovery/service.py`, `recovery/routes.py`,
`staff/email_worker.py`, `staff/workflow.py`, `staff/escalation.py`,
`staff/migrate_deadlines.py`, `.env.example`, the dependency comment,
`deploy.py`, backend Railway configs, and frontend `serve.mjs`/Railway config.

Tests update the existing recovery, escalation, deadline, sandbox and PostgreSQL
fixtures; add Brevo transport and Railway configuration tests, plus a production
SPA route check. Obsolete SMTP transport tests were removed with the old sender.
Pre-existing `GuidedComplaint.jsx` edits were left untouched. No secrets were
committed and no Git push or Railway deployment was performed.

The mocked regression run passed 91 backend tests; subsequent targeted runs
passed seven Brevo transport tests, 17 recovery tests (including the actual
service-to-mocked-HTTP Save/Resend/verify/reset pipeline), ten HOD email tests,
and the separately added Railway configuration test. Seven profile/recovery frontend tests, production
build and production route/private-path smoke checks passed. The PostgreSQL
verifier passed in disposable database
`univoice_admin_schema_test_77e1343dd09843d1a3eda4ef78974768` and final recheck
`univoice_admin_schema_test_a6292f72523848c192ce1beec59df3f6`, both removed.
It covered old schema migration/reruns, preserved acceptance timestamps, 4h/7d
boundaries, scoped HOD WebSockets and concurrent outbox claims. No migration was
applied to the configured application database.

The later follow-up verified Brevo acceptance and user-confirmed controlled Inbox
receipt; your existing sender/key do not need to be supplied again. Railway
deployment and a real account verification/reset link test remain manual.
For a deployment still on the earlier deadline schema/policy, approve/apply the
existing migration and configure worker activation as described above.
