# SMTP connection and resend fix

## Actual diagnosis

The configured SMTP values are loaded from this workspace's `backend/.env`, not
inherited overrides. No credential values were printed or edited.

Live connection checks against the configured Gmail SMTP server established:

- Port 587 TCP connection succeeds.
- EHLO returns 250 before TLS.
- STARTTLS with certificate validation succeeds.
- Post-TLS EHLO returns 250.
- The sender address matches the SMTP login account.
- The previous default `smtplib.login()` path disconnects during authentication.
- Gmail's advertised challenge-response `LOGIN` mechanism returns an explicit
  SMTP **535 authentication rejection**. The updated application sender returns
  the same safe `smtp_authentication_535` result when checked directly.

The remaining live blocker is Gmail rejecting the configured sender sign-in.
This is not a missing `.env`, TCP connectivity, STARTTLS or sender mismatch.
A credential being present does not mean Gmail accepts it. No email has been
accepted by the provider during these checks; no inbox receipt was verified.
No verification/reset token or link was logged.

## Backend changes

- `backend/email_service.py`: shared connection/authentication helper; explicit
  EHLO, STARTTLS and fresh EHLO before authenticating; use advertised Gmail
  `LOGIN` without an initial response; configurable bounded SMTP operation timeout
  (default 30 seconds, permitted 5–120); reject insecure Gmail settings; identify
  disconnect stage without server response text. No automatic reconnection loop
  or authentication retries. Closing the session cannot turn an already
  accepted message into a reported delivery failure. A disconnect during DATA
  remains an uncertain outcome rather than a false success.
- `backend/recovery/service.py`: check the 60-second cooldown before the hourly
  allowance; send exact remaining seconds in both HTTP 429 detail and
  `Retry-After`. Preserve five actual attempts per clock hour. Cooldown/hourly
  denials occur before token issuance or any SMTP connection. An actual failed
  send still consumes its attempt and cooldown, protecting the mail server.
- `backend/staff/email_worker.py`: a disconnect before DATA is a definite unsent
  failure and can use the existing retry/backoff. A DATA-stage disconnect is
  held as uncertain to avoid duplicate HOD mail.
- `backend/.env.example`: document `UNIVOICE_SMTP_TIMEOUT_SECONDS` without real
  credentials.
- `backend/tests/test_smtp_transport.py` (new): synthetic transport tests.
- `backend/tests/test_student_recovery.py`: adapt transport mocks and test the
  exact cooldown boundary, repeated denials and hourly allowance.
- `backend/tests/test_escalation_email.py`: test the pre-DATA versus DATA retry
  distinction.

All prior pending/verified-address rules remain: Save does not verify an
address, delivery failure does not verify it, and resending replaces the token
only for an allowed attempt. An existing verified address remains active until
replacement confirmation. Forgot Password continues to send only to the verified
backup address and retain generic responses. No unrelated authentication or
profile behavior was changed. No migration, new dependency or application-data
modification is required. Existing local edits from earlier tasks were preserved.

## Required local credential correction

In the Google account identified by `UNIVOICE_SMTP_USER`, enable 2-Step
Verification and generate a new App Password for UniVoice. Enter that password
privately as **`UNIVOICE_SMTP_PASSWORD` in `backend/.env`**, not a normal account
password. Keep the username as that account's full Gmail address. Do not paste
the password into chat or commit the environment file.

Google's instructions:
[App Passwords](https://support.google.com/accounts/answer/185833) and
[SMTP ports and TLS](https://developers.google.com/workspace/gmail/imap/imap-smtp).
An App Password can be unavailable under some organization/security policies;
the account owner or administrator must resolve that restriction. App Passwords
are revoked when the Google account password changes.

The verified non-secret configuration is:

```dotenv
UNIVOICE_SMTP_HOST=smtp.gmail.com
UNIVOICE_SMTP_PORT=587
UNIVOICE_SMTP_STARTTLS=true
UNIVOICE_SMTP_SSL=false
# Optional; default is already 30:
UNIVOICE_SMTP_TIMEOUT_SECONDS=30
FRONTEND_ORIGIN=http://localhost:5173
UNIVOICE_PUBLIC_FRONTEND_URL=http://localhost:5173
```

Keep `UNIVOICE_SMTP_FROM` as the authenticated sender or a Google-authorized
send-as alias. Switching to plaintext or raising timeouts cannot fix a 535
rejection. Port 465 is an alternative only with implicit TLS (`SSL=true`); it is
not an authentication workaround.

## Exact PowerShell commands

From the backend folder, first test authentication only (does not send mail):

```powershell
& .\.venv\Scripts\python.exe -m email_service --check-smtp
```

The CLI reports safe setting sources/presence and an authentication result.
After correcting credentials, stop the current backend with Ctrl+C in its own
terminal and restart so its process reloads `.env`:

```powershell
& .\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000 --reload
```

If using the standalone escalation worker, restart its terminal too:

```powershell
& .\.venv\Scripts\python.exe -m staff.escalation --worker
```

No separate worker is needed for Student Save/Resend or Forgot Password; they use
the shared SMTP service through the existing request/background-task flows.
The earlier escalation activation setting is unchanged.

Only after authentication succeeds, send one generic message to an approved
controlled test inbox:

```powershell
& .\.venv\Scripts\python.exe -m email_service --test-to YOUR_CONTROLLED_TEST_INBOX
```

Confirm provider acceptance from the command, then check inbox/spam separately.
Do not equate SMTP acceptance with inbox delivery. Next test the actual profile
Save and email confirmation page, wait at least 60 seconds before Resend, and
verify the newest link. A 429 now gives the remaining wait; repeated clicking
does not bypass the limit or open SMTP connections. Five send attempts in one
clock hour reach the hourly limit, including failed attempts. Use a controlled
Student account and verified backup address to test Forgot Password. Use only a
controlled HOD account/inbox to test an eligible escalation.

Automated checks (isolated fixtures; all email sends mocked):

```powershell
& .\.venv\Scripts\python.exe -m unittest discover -s tests -p 'test_*.py'
```

## Verification status

SMTP network and TLS connectivity: **passed live**.
SMTP authentication: **failed live, 535**.
Provider message acceptance: **not achieved**.
Actual inbox receipt and live verification/reset links: **not verified** until
the account owner supplies an accepted sender credential.

All 89 backend regression tests passed using isolated fixtures and mocked email
delivery. Focused coverage includes six SMTP transport tests, 16 Student recovery
tests and seven HOD escalation tests. They cover 535 failure without retries,
disconnect stages, QUIT after acceptance, TLS/timeouts, backup verification,
resend, replacement, failure handling, expired/reused tokens, session revocation,
verified-address-only recovery, hourly/cooldown boundaries and HOD duplicate
prevention. Real SMTP checks used no application records and sent no messages;
destructive tests used only isolated fixtures.
