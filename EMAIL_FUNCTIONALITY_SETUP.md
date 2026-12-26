# UniVoice email functionality — 25 December 2026

## Existing flows verified, not duplicated

Student signup already requires backup verification for new profiles. Edit
Profile saves a pending address and sends a single-use verification link;
resending replaces the previous token subject to a 60-second cooldown and hourly
limit. The setup popup/red dot derive from saved profile completion. Legacy
students can add/replace an address without losing access to their account.
The old verified address remains usable for recovery until replacement is
verified. Owner-only profile responses contain backup addresses; login remains
the university email.

Forgot Password already uses a generic response for known/unknown, unverified,
inactive and staff accounts. It sends only to a Student's verified backup email.
Tokens are cryptographically random, SHA-256 hashes only are stored, verification
expires after 60 minutes, and reset after 20 minutes. Tokens are single-use;
reset uses the existing password rules/hash and revokes every old session.
Verification requires an explicit confirmation on its frontend page, so an email
scanner visiting a link does not verify an address. Reset returns to Student
sign-in. These paths retain the existing theme and components.

## Missing functionality fixed

Escalation already committed an `EscalationEmail` outbox row with the complaint,
escalation event, HOD alert and recorded recipient. The continuous scheduler
processed deadlines but never drained the email outbox. The old one-shot sender
used alert timestamps instead of the outbox and omitted required metadata.

The application lifespan's existing scheduler and standalone scheduler now run
an independent email loop every five seconds. Claims are committed before
network calls, and PostgreSQL row locks with `SKIP LOCKED` prevent concurrent
workers claiming the same job. Success stores acceptance time, optional provider
ID, alert timestamp and one Student-visible `HOD notification email sent`
milestone. Historical alert sends are reconciled without sending again.
Definite failures retry with exponential backoff (60 seconds to one hour) without
undoing escalation. Invalid/inactive/unauthorized recipients remain unsent.

SMTP cannot guarantee exactly-once delivery across a disconnect or process crash
after server acceptance. Timeouts/disconnects with unknown outcomes are held as
`delivery_uncertain`; abandoned `sending` claims become uncertain after five
minutes. Inspect the existing staff email tracking record and provider logs
before deliberately requeuing such a job. Do not blindly reset uncertain jobs to
queued. This favors avoiding duplicate emails over automatic retry when receipt
cannot be determined. SMTP acceptance does not establish delivery or an open;
no delivery/open milestones are invented.

The email uses UniVoice/UET Lahore branding, tracking ID, title, guided category,
escalation timestamp and an authenticated HOD route. It excludes descriptions,
attachments, student account details and private notes. For anonymous complaints,
the title remains behind login because free text may identify the student.

## Routing and permissions

The active project uses the previously requested **designated HOD** model, not
department matching. This change preserves that model: emails use the recorded
recipient's current official registered email, and the same complaint access
query as the HOD inbox. Other HODs receive neither access nor this email. No new
department mapping, recipient or broader permission was introduced.

## Files changed

- `backend/email_templates.py` (new): shared validated frontend links and
  escalation text template.
- `backend/staff/email_worker.py` (new): persistent outbox processing, claims,
  safe failure codes, acceptance tracking, retry/backoff and authorization checks.
- `backend/staff/escalation.py`: connect both scheduler modes to the outbox;
  remove the parallel old sender.
- `backend/recovery/service.py`: reuse the URL helper; add branding and expiry
  text to existing verification/reset mail.
- `backend/.env.example`: document delivery activation; no real secrets.
- `backend/tests/test_escalation_email.py` (new): mock-only escalation tests.
- `backend/tests/verify_postgres_admin_migration.py`: add concurrent outbox claim
  assertions, with all email delivery mocked.
- This setup report.

The pre-existing local edits to `frontend/src/pages/GuidedComplaint.jsx` were
left untouched. No actual `.env`, credentials, uploaded files or existing
application database records were changed. Nothing was committed or pushed.

## Configuration and PowerShell commands

The safe local check confirms SMTP is configured, credentials are present,
port 587 uses STARTTLS, Resend is not selected, and the public frontend falls
back to `http://localhost:5173`. No SMTP login/network test was attempted.

Set these **non-secret** values locally in `backend/.env` after choosing the
frontend URL. Keep existing SMTP credentials unchanged:

```dotenv
FRONTEND_ORIGIN=http://localhost:5173
UNIVOICE_PUBLIC_FRONTEND_URL=http://localhost:5173
# Enable only after approving the recipients and any existing queued mail:
UNIVOICE_ESCALATION_EMAIL_ENABLED=true
```

Automatic escalation email defaults to disabled until that explicit activation;
this avoids sending real queued emails merely because a development reload sees
this implementation. It does not disable escalation, dashboard or bell updates.
Student Save/Resend/Forgot already send only in response to their respective
user actions. The browser's existing `VITE_API_URL` should point to
`http://localhost:8000` locally (the existing frontend default).

From the backend folder, restart with Ctrl+C in the current server terminal,
then:

```powershell
& .\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000 --reload
```

The backend already runs both deadlines and the email loop. No separate worker
is required while it is running. To run the scheduler independently instead:

```powershell
& .\.venv\Scripts\python.exe -m staff.escalation --worker
```

Both processes honor the activation flag. Existing task-scheduler integration
also uses this command. Multiple PostgreSQL workers safely claim distinct jobs.
The one-shot `python -m staff.escalation` command explicitly sweeps and sends
queued mail; do not run it against real recipients before approving delivery.

No new dependency or migration is required: existing outbox, token and recovery
tables supply every needed field. No migration was applied to the application
database. For an older installation missing existing tables, after reviewing
and approving its target database, the existing data-preserving command is:

```powershell
& .\.venv\Scripts\python.exe -m staff.setup migrate
```

No HOD reconfiguration is required if a valid designation exists. The supported
command, if needed after reviewing the account, is:

```powershell
& .\.venv\Scripts\python.exe -m staff.setup designate-hod YOUR_EXISTING_HOD_OFFICIAL_EMAIL
```

Run tests from backend:

```powershell
& .\.venv\Scripts\python.exe -m unittest discover -s tests -p 'test_*.py'
& .\.venv\Scripts\python.exe tests/verify_postgres_admin_migration.py
```

The PostgreSQL verifier creates/drops only its own generated local database and
mocks sending. From frontend:

```powershell
npm.cmd test
npm.cmd run build
```

## Manual mail tests (approval required before real sending)

Use controlled Student and HOD test accounts and inboxes, not real users:

1. Sign up, save the required profile name and controlled backup address.
   Confirm pending state and reminders; verify the received link by confirming
   on `/verify-backup-email`. Confirm the popup/dot clear after completion.
2. On another pending test address, wait 60 seconds, Resend once and verify the
   newest link; confirm the previous and reused link fail.
3. Replace the verified address; request recovery before replacement verification
   and confirm it reaches the old verified inbox. Verify replacement and repeat;
   recovery should now go only to the new address.
4. Use Forgot Password with the university email. Confirm `/reset-password`,
   password reset, return to sign-in, and invalidation of previous sessions.
   Verify expired/reused links are rejected and unknown-account responses match.
5. Approve/enable automatic mail with only controlled queued recipients, restart,
   and escalate an eligible test complaint using existing workflow/deadlines.
   Confirm HOD dashboard/bell plus one email with correct metadata and protected
   link. Another HOD must not open it. Re-running a sweep must not resend.
6. Record provider acceptance and actual inbox receipt separately. Check spam
   folders and provider logs for accepted messages that do not arrive.

Real email provider acceptance, inbox delivery and live link verification remain
unverified: no real emails were sent during this task, as requested.

## Checks actually run

- All 81 backend regression tests passed using isolated fixtures and mocked
  email delivery.
- All 15 Student recovery tests passed: verification, resend, replacement,
  generic responses, expiry/reuse, session invalidation, owner privacy and
  mock-only provider success/failure handling.
- All six focused escalation email tests passed: one send and public milestone,
  retries without reversing escalation, uncertain delivery held rather than
  duplicated, restart behavior, inactive recipient exclusion, anonymous title
  protection and reconciliation of historical sends.
- Seven profile/recovery frontend integration tests passed using the active
  React application with mocked endpoints.
- Frontend production build passed. The complete frontend test suite was also
  run and has failures in the pre-existing guided complaint edits (submission,
  word-counter and concern-picker assertions). Those unrelated edits were not
  changed to make the suite pass.
- Isolated PostgreSQL integration passed in
  `univoice_admin_schema_test_7bd7fb4f6f7e461aa915e9b15dcb5d6b`, then the database
  was removed. This included historical schema/rerun checks, authorization,
  HOD inbox/WebSockets, exact 4/24-hour boundaries, recovery token concurrency,
  and concurrent outbox claims with one mocked send per escalation.
- SMTP configuration presence and port/TLS policy passed validation without
  printing credentials or attempting authentication/network delivery.
