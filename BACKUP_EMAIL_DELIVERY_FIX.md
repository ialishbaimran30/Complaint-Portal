# Backup email delivery diagnosis and fix

## Follow-up diagnosis: 19 December 2026

The listener on port 8000 was traced to parent PID 23716, launched with this
workspace's `backend\.venv\Scripts\python.exe -m uvicorn main:app --reload
--port 8000`. Its child PID 4268 used the Python 3.10 base executable, which is
normal for this Windows virtual environment. These are observed process IDs,
not IDs to use in future restart commands.

The effective diagnostic still reports SMTP with no host or sender and no SMTP
credentials or Resend key. An actual transport-test invocation against the
user-authorized test inbox returned `sender_not_configured` before connecting:
**provider accepted: false; inbox receipt verified: false**. There is no
configured provider to authenticate with yet. No credential was guessed and no
private `.env` was changed.

Additional changes in this follow-up:

- `backend/auth.py` records the absolute `.env` path and inherited variable names
  only, so diagnostics can identify inherited environment overrides safely.
- `backend/main.py` logs the serving process's PID, loaded backend path, Python
  executable, environment path, effective transport, setting sources and safe
  configuration summary at startup. Read the `UniVoice mail runtime` line in
  the actual Uvicorn terminal to confirm that process's settings; a separate CLI
  cannot prove all inherited values of an already running process.
- `backend/email_service.py` validates missing/partial settings and port/TLS
  combinations, distinguishes authentication, TLS, connectivity and provider
  rejection errors without logging provider response text, and supports one
  explicit generic test email via `--test-to`.
- `backend/recovery/service.py` returns a safe error code with failed Save
  delivery; both Save and Resend use the same sender and safe failure logger.
- `backend/tests/test_student_recovery.py` reproduces both endpoint failures
  through the actual sender service with missing configuration and asserts that
  no SMTP connection is attempted; it also tests safe failure classifications.

Follow-up checks: 75 backend tests and 51 frontend tests passed. The localhost
frontend at 5173 and backend `/docs` at 8000 returned HTTP 200; 5174 was not
available. The earlier PostgreSQL check below was not needed again for this
diagnostic-only follow-up; there is still no new migration or dependency.

After privately configuring one sender, repeat from the backend folder:

```powershell
& .\.venv\Scripts\python.exe -m email_service
& .\.venv\Scripts\python.exe -m email_service --test-to YOUR_CONTROLLED_TEST_INBOX
```

The second command attempts exactly one generic transport test without account
links. It prints acceptance separately from inbox receipt and exits nonzero
on failure. It cannot confirm receipt; inspect the inbox separately. The actual
Save, Resend and verification-link live tests below remain blocked until valid
sender settings are provided. Mock tests confirm verification/reset behavior,
but do not establish real mailbox delivery.

## Root cause confirmed locally

The application explicitly loads `backend/.env` through `auth.py`, independent of
the working directory. Existing process environment variables take precedence.
The sanitized diagnostic confirmed **no SMTP host, sender, username or password,
and no Resend API key or sender**. SMTP is consequently selected but cannot send.
Its defaults would be port 587 with STARTTLS. This is a real sender, not a
development mailbox or a durable email queue.

Previously both Save and Resend returned before a FastAPI background task sent
mail. That task caught and logged exceptions without informing the caller.
Saving the same pending address skipped a new send entirely. Together these
made a delivery failure look like a normal pending verification.

## Changes

- `backend/email_service.py`: require actual provider acceptance, handle SMTP
  refused-recipient results, support implicit TLS as well as STARTTLS, avoid
  falling back from failed/incomplete Resend delivery to SMTP, and provide a
  sanitized local configuration diagnostic.
- `backend/recovery/service.py`: return explicit accepted/failed results, log
  safe error codes without recipients, credentials or links, and let repeated
  Save attempts retry subject to the existing 60-second and hourly limits.
- `backend/account.py`: both profile save endpoints commit the profile before
  attempting delivery, then include its outcome in the response. The async
  multipart endpoint sends in a thread, outside the async event loop.
- `backend/recovery/routes.py`: Resend reports success only after acceptance;
  otherwise it returns a clear HTTP 503 retry message. Forgot Password retains
  its generic response and uses the same sender in its existing background task.
- `frontend/src/pages/accounts/EditProfile.jsx`: show distinct send success and
  failure messages, retain the pending address and Resend control, and avoid
  implying that pending verification proves an email was sent.
- `backend/.env.example`: document implicit TLS and transport selection.
- `backend/tests/test_student_recovery.py` and
  `frontend/tests/studentFlows.test.mjs`: cover accepted and failed Save/Resend,
  retries, provider refusal, TLS modes, safe diagnostics and verified-address
  preservation.

No database migration or new dependency is needed. Actual `.env`, existing
account records and private uploads were left unchanged. A send failure does not
mark an address verified. A previously verified address stays active until its
replacement is verified.

## Checks actually run

- All 73 backend regression tests passed, including 13 recovery tests with mock
  senders: Save and Resend acceptance/failure, same-address retry, single-use and
  expired verification/reset links, reset session invalidation, pending
  replacement protection, SMTP recipient refusal, TLS modes and Resend failure.
- All 51 frontend tests passed, including visible mail failure, retry, truthful
  sent feedback and setup reminders persisting until verification.
- Production frontend build and targeted Edit Profile ESLint passed. PowerShell
  blocked `npm.ps1`; the documented `npm.cmd`/`npx.cmd` commands worked without
  changing execution policy.
- The PostgreSQL verifier passed in disposable database
  `univoice_admin_schema_test_f09449f820ef45a7b9f92dfe4a6bd7ca`, then removed it.
  Recovery checks covered new profile verification, generic recovery responses,
  hashed tokens, concurrent single-use reset and session revocation. No schema
  change was applied to the existing local application database for this fix.
- Sanitized configuration diagnosis and localhost HTTP probes confirmed the
  missing sender settings, frontend port 5173, and backend `/docs` HTTP 200.
  The configuration probe runs a fresh application environment load; restart
  the existing backend after entering settings to ensure its process uses them.

## Required private configuration

Edit **backend/.env locally**, using one of the existing transports. Values below
with `YOUR_` are placeholders, not working credentials. Do not paste secrets into
chat or commit them. A recipient inbox is not sufficient to configure a sender.

SMTP with STARTTLS:

```dotenv
RESEND_API_KEY=
UNIVOICE_SMTP_HOST=YOUR_PROVIDER_SMTP_HOST
UNIVOICE_SMTP_PORT=587
UNIVOICE_SMTP_FROM=YOUR_AUTHORIZED_SENDER_ADDRESS
UNIVOICE_SMTP_USER=YOUR_SMTP_USERNAME
UNIVOICE_SMTP_PASSWORD=YOUR_SMTP_PASSWORD_OR_PROVIDER_APP_PASSWORD
UNIVOICE_SMTP_STARTTLS=true
UNIVOICE_SMTP_SSL=false
FRONTEND_ORIGIN=http://localhost:5173
UNIVOICE_PUBLIC_FRONTEND_URL=http://localhost:5173
```

For a provider requiring implicit TLS, use port 465, SSL=true and STARTTLS=false.
Use the host, sender and credentials supplied by your email provider. Do not
disable TLS to work around authentication failures.

Alternatively set `RESEND_API_KEY` and `RESEND_FROM` to your provider key and an
authorized sender on your verified Resend domain. With a Resend key configured,
Student verification and recovery use Resend exclusively. No webhook or separate
worker is needed for these account emails. Existing escalation email behavior is
preserved.

The live checks found frontend **5173** responding and 5174 unavailable; backend
`/docs` on 8000 responded. `FRONTEND_ORIGIN` is currently 5173 and the unset public
URL correctly falls back to it. Keep the two URL settings consistent with your
running frontend. The link token stays in its URL fragment and is not logged.

## Exact PowerShell commands

From the backend folder, check settings without printing credentials:

```powershell
& .\.venv\Scripts\python.exe -m email_service
```

After configuring the sender, stop the existing backend with Ctrl+C in its
terminal and restart it (a `.env` edit alone does not reliably reload settings):

```powershell
& .\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000 --reload
```

No separate worker or migration command is required. If starting the frontend,
run from the frontend folder:

```powershell
npm.cmd run dev -- --port 5173 --strictPort
```

Repeat automated checks from backend:

```powershell
& .\.venv\Scripts\python.exe -m unittest discover -s tests -p 'test_*.py'
& .\.venv\Scripts\python.exe tests/verify_postgres_admin_migration.py
```

The PostgreSQL verifier creates and removes its own uniquely named isolated
database; it uses a mock email sender, not a real inbox. From frontend:

```powershell
npm.cmd test
npm.cmd run build
npx.cmd eslint src/pages/accounts/EditProfile.jsx
```

## Live inbox verification still required

No email was sent to the supplied test inbox: sender configuration is missing.
**Provider acceptance: not verified. Inbox receipt: not verified.**

After configuration and restart:

1. Sign in as a test Student, enter the controlled test inbox in Edit Profile,
   and Save. Confirm the sent message appears only when the provider accepts.
2. Check the actual inbox and spam folder separately. Click the link and submit
   the verification page; confirm the account shows the verified address.
3. To test Resend, leave a fresh verification pending, wait at least 60 seconds,
   and click Resend once. Confirm one provider attempt and one received message.
   Only the newest verification link remains usable.
4. Use Forgot Password with the university login email. Confirm the reset goes
   to the verified backup address, never an unverified replacement, and that its
   link completes reset. The recovery response stays generic even if sending
   fails, to avoid exposing whether the account has a verified backup address.

Provider acceptance means the sender accepted the message; it does not prove
delivery to the recipient mailbox. A successful mock test does not prove either
live acceptance or receipt.
