# Student recovery and HOD inbox pagination

## What changed

HOD All Complaints, Needs Review, Escalated and Resolved use the same shared 15-row page size and Previous/Next component as Admin. The range reads, for example, `1–15 of 19` and `16–19 of 19`. Title/tracking-ID search and All/Read/Unread are applied before pagination. Filter/tab changes reset the offset; live updates re-fetch/clamp a now-empty final page. Badge counts remain based on all accessible cases, independent of search, read filters and pages. Existing designated-HOD access and WebSockets are preserved.

Student Edit Profile includes **Backup Email** and the requested helper text. New signups create a persistent setup requirement: the existing required full name and a verified backup email must both be present for `profile_complete=true`. The setup popup/red My Account dot use the server result, including after reload, sign-in and cross-tab verification. They do not depend on a client-supplied completion flag. Edit Profile and verification/resend remain reachable while incomplete.

Existing students retain their original name-based profile completion rule. They can add/verify a recovery address voluntarily. A pending replacement never overwrites the currently verified address. The old address stays active for recovery until the new one is confirmed; an old-address reset token stops working after replacement because tokens are bound to their intended verified email. University email remains the login identifier.

“Forgot password?” appears beside Show password on Student sign-in only. `/forgot-password`, `/reset-password` and `/verify-backup-email` reuse the local UET logo/palette/typography. Forgot-password accepts a university login email and always returns the same generic HTTP 200 response for known, unknown, unverified, inactive, staff and rate-limited cases. Only an active Student with a verified backup address gets a reset email. Staff authentication is unchanged.

## Token/session behavior

- Tokens are cryptographically random 256-bit secrets (`secrets.token_urlsafe(32)`). PostgreSQL stores only SHA-256 token hashes, with purpose, owner, intended email, expiry and consumption timestamps.
- Verification tokens last 60 minutes; password-reset tokens last 20 minutes. Both are single-use. New issuance invalidates earlier tokens of the same purpose.
- Email links carry the token in the URL fragment (`#token=...`), so it is not sent in the frontend HTTP request URL or normal Referer/access logs. Confirmation requires an explicit POST; loading a page/GET alone consumes nothing.
- Reset reuses the existing 8–128-character password rules and `password_hasher`, requires matching confirmation, and serializes token consumption with PostgreSQL row locks. Concurrent use of one token results in one success and one invalid-link response.
- Successful reset revokes all existing sessions for that Student and invalidates outstanding account tokens, including pending backup-replacement verification. It cancels the unverified replacement while retaining the existing verified recovery address. The student then signs in using their university email and new password.
- Recovery limits are persisted/atomic: three forgot-password requests per login email/hour and 20 per ASGI client IP/hour. All counts apply regardless of account existence and throttling returns the same generic 200 response. Backup verification is limited to five requests per owner/hour and a 60-second resend/change cooldown; owner-only resend can return 429.
- Backup fields are returned only through the current account owner's profile API, never auth/public-user payloads or staff complaint responses. Verification/reset responses do not reveal backup addresses. Raw tokens, passwords, links and recipients are not logged on mail failures.

## Migration and commands (Windows PowerShell / Python 3.10)

From the project root:

```powershell
Set-Location .\backend
& .\.venv\Scripts\python.exe -m staff.setup migrate
# Student-only migration alternative; safe to rerun:
& .\.venv\Scripts\python.exe -m student_migrate
& .\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000
```

In another terminal, from `frontend`:

```powershell
npm.cmd run dev
```

The migration adds only `student_recovery`, `student_account_tokens` and `student_recovery_throttle`. Existing Student accounts get a legacy exemption if they do not already have a recovery record. Reruns never overwrite verified/pending emails, tokens or the required-verification flag on new accounts. No complaint, profile, acceptance, priority or session history is rewritten by the migration.

The migration was verified against an isolated old PostgreSQL schema and **applied to the previously confirmed local test database `localhost/complaint_portal`**. It preserved the three existing Student accounts as legacy-exempt. New signup requirements remain enabled. `.env` files and private uploads were untouched. No new dependencies are needed; FastAPI, email-validator, HTTPX and the existing password/multipart libraries already cover this feature.

## Email settings: required before real inbox delivery

**Actual local inspection found neither Resend nor SMTP configured.** Automated tests used mock senders; no real verification/reset emails were sent. New students cannot finish backup verification until a sender is configured. Profile data remains saved and pending, and the user can request another link after configuration/cooldown. The generic recovery response intentionally does not expose email-provider failures or account existence.

The shared email service uses **one** provider per account email: Resend when both `RESEND_API_KEY` and `RESEND_FROM` are set, otherwise the existing SMTP transport. The existing escalation SMTP sender now reuses that transport; no duplicate provider sends were added. Existing escalation email jobs/routing remain intact. The Resend request shape follows the [official Send Email API](https://resend.com/docs/api-reference/emails/send-email).

Configure the following privately in `backend/.env`, or set them for the backend's PowerShell session; placeholders are in `.env.example`:

```dotenv
UNIVOICE_PUBLIC_FRONTEND_URL=http://localhost:5174
# Resend option:
RESEND_API_KEY=your_private_key
RESEND_FROM=UniVoice <your-approved-sender@your-domain.example>
# SMTP alternative (leave Resend credentials unset):
UNIVOICE_SMTP_HOST=your_smtp_host
UNIVOICE_SMTP_PORT=587
UNIVOICE_SMTP_FROM=UniVoice <your-sender@your-domain.example>
UNIVOICE_SMTP_USER=your_smtp_user
UNIVOICE_SMTP_PASSWORD=your_private_smtp_password
UNIVOICE_SMTP_STARTTLS=true
```

Use a configured/approved sender and a test inbox first. The frontend URL must point to the actual React app and match the allowed `FRONTEND_ORIGIN`; use HTTPS for a deployed portal. For a local SMTP capture server without TLS, set its host/port and `UNIVOICE_SMTP_STARTTLS=false` only for that local test environment. Recovery links use this trusted configuration, never a request's Host header.

Example PowerShell session setup for Resend without exposing a key in command history:

```powershell
$env:RESEND_API_KEY = [System.Net.NetworkCredential]::new('', (Read-Host 'Resend API key' -AsSecureString)).Password
$env:RESEND_FROM = Read-Host 'Approved Resend sender (email or Name <email>)'
$env:UNIVOICE_PUBLIC_FRONTEND_URL = 'http://localhost:5174'
& .\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000
```

No new webhook or scheduled recovery process is required. Account email sends run after the database commit, using the raw token only in process memory. If sending fails or the process stops before delivery, the student can resend; no plaintext token is persisted in an outbox. This intentionally preserves the “hashes only” requirement.

## Verification

```powershell
# From backend:
& .\.venv\Scripts\python.exe -m unittest discover -s tests -p "test_*.py" -q
& .\.venv\Scripts\python.exe tests\verify_postgres_admin_migration.py
# Focused recovery checks:
& .\.venv\Scripts\python.exe -m unittest discover -s tests -p test_student_recovery.py -q
# From frontend:
npm.cmd test
npm.cmd run build
.\node_modules\.bin\eslint.cmd src/App.jsx src/components/AuthPage.jsx src/components/StudentLayout.jsx src/components/staff/AdminInbox.jsx src/components/staff/HodInbox.jsx src/components/staff/InboxPagination.jsx src/pages/StudentRecovery.jsx src/pages/accounts/EditProfile.jsx src/services/inboxPaging.js
```

Completed: **70 backend tests**, **50 frontend tests**, build and targeted ESLint passed. The PostgreSQL verifier used `univoice_admin_schema_test_8b5bffd31a00422a8adbacb626d3eef9`, then removed it. It tested the old-schema recovery migration, new-profile verification, generic forgot responses, hash-only tokens, concurrent single-use reset and session revocation, alongside existing escalation/access/WebSocket checks. It uses synthetic accounts and a mock sender, not operational mailboxes.

Focused tests cover required first-time setup, legacy exemption/reruns, verification/resend/cooldown, pending replacement retaining the old address, expired/reused verification/reset links, invalid/password-confirmation rules, owner privacy, Student-only restrictions, persistent throttling, all-session revocation, cancelled unverified replacement links and sender failures. Mock transport tests verify SMTP/TLS and exactly one Resend send without contacting external servers. Frontend tests verify all four HOD tabs, 15-row boundaries, read-filter count stability, live page clamping, Student-only recovery links, explicit verification, reset redirect/errors and reminder persistence.

Static Ask UniVoice Student guides were updated for verified setup/recovery; their role-scoped assistant tests also passed. Changed guide fingerprints safely use the built-in guide fallback until the optional public-guide index refresh:

```powershell
& .\.venv\Scripts\python.exe -m assistant.index
```

That optional command requires the existing local Ollama embedding setup; no backup addresses, tokens or profile records are indexed. It was not required or run for the recovery implementation.

Manual walkthrough after configuring a sender: sign up a synthetic Student, log in, open Edit Profile, save name/backup, confirm the received link, then request a password reset using the university email. Try the old password/session, reuse the link, replace the backup and confirm the old address works until replacement verification. Use only test inboxes. Real inbox delivery and a manual Chrome/mobile walkthrough remain pending.

## Files created/modified

- Backend recovery: `recovery/{models,service,routes,migrate}.py`, `recovery/__init__.py`, `email_service.py`.
- Integration: `auth.py`, `account.py`, `main.py`, `student_migrate.py`, `staff/setup.py`, `staff/escalation.py`, `.env.example`.
- Public help: `assistant/guides.json` (profile and Student recovery steps only).
- Frontend recovery: `pages/StudentRecovery.jsx`, `pages/studentRecovery.css`, `pages/accounts/EditProfile.jsx`, `components/AuthPage.jsx`, `components/StudentLayout.jsx`, `App.jsx`, `uetTheme.css`.
- Shared inbox pagination: `components/staff/InboxPagination.jsx`, `services/inboxPaging.js`, `components/staff/{AdminInbox,HodInbox}.jsx`.
- Tests: `backend/tests/test_student_recovery.py`, `test_student_portal.py`, `verify_postgres_admin_migration.py`, `frontend/tests/studentFlows.test.mjs`; this report.
