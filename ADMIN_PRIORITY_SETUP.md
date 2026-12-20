# Admin dashboard visibility, priority and interface updates

For the latest authentication, Admin bell/table/rejection and concern-picker
changes, see [PORTAL_INTERFACE_UPDATES.md](PORTAL_INTERFACE_UPDATES.md).

The active React routes remain `/admin/*` (AdminInbox), `/hod/*` (HodInbox), and
the Student routes under RoleGate and StudentLayout. AuthPage is shared by
Student signup/login and Admin/HOD login. These pages reuse the existing local
official UET asset through UetLogo and the shared UET palette/typography tokens.
Unknown URLs render NotFound; portal role checks still run before protected
404 pages. Signed-in users return to their own dashboard; guests return to Welcome.

## Dashboard removal

Each Admin row has a confirmed **Remove from dashboard** action. This is a
global hide for all Admin dashboards, persisted in admin_dashboard_removals.
`POST /api/admin-inbox/complaints/{id}/dashboard-removal` requires an Admin session
and the existing frontend-origin check. Complaint-row locking makes retries
idempotent, with one removal record and one staff audit event. It does not mark
the complaint read. The Admin list, tab badges, pagination, detail navigation
sequence, and live/reconnect snapshots exclude hidden rows. Existing direct
staff detail access, student visibility, HOD routing, complaint history and
scheduler queries remain available. No complaint is deleted by this action.

## Priority and escalation

There is no suitable labeled urgency training dataset in the project. The working
classifier is an explicit-keyword fallback, not a trained model. A case-insensitive,
whole-word `urgent` in the title or description always sets Urgent, including
when it occurs beyond the generated short subject. Other complaints are Standard.
New submissions and title/description edits persist this priority.
The known generated facilities prompt "How urgent is the issue?" followed by
its Low/Medium/High answer is excluded from text evidence; all student-entered
text and the answer remain subject to classification. This avoids treating Low
facility complaints as urgent merely because of the form's question wording.
Urgent priority is shown as a badge in the Admin inbox/details. The Priority
dropdown and inbox filtering behavior have since been removed; stale priority
URL parameters are discarded. Search, tabs, read filters and pagination remain.
Tab badges continue to count the full visible dashboard dataset across pages.

Urgent complaints escalate at accepted_at + 5 hours; Standard complaints use
accepted_at + 24 hours. Both manual actions and the scheduler use those deadlines.
No acceptance timestamp means no deadline. Pending, rejected, resolved and already
escalated complaints are excluded. The scheduler and manual action lock the same
complaint row and commit the escalation record and HOD notification together.
Concurrent or repeated runs cannot produce another escalation or notification.
Hidden complaints remain eligible and route to their appropriate department HOD.

## Rejection popup

Admin details and inbox bulk rejection use one centered native dialog. The page
remains visible behind a light, unblurred backdrop. The required reason must
contain non-whitespace text before Confirm Rejection is enabled. Cancel/Escape
close it without sending a rejection. During a request, controls are disabled.
Failures retain the reason and display the error inside the open popup; success
closes it and refreshes the current page. Existing rejection APIs and the
Open -> Acknowledge -> Accept/Reject permissions are unchanged.

## Local setup (PowerShell, from backend)

Stop/restart the API around schema changes on another installation:

```powershell
& .\.venv\Scripts\python.exe -m staff.setup migrate
```

The canonical setup now includes migrate_priority and migrate_admin_review in
one transaction. Both are rerunnable. Existing complaints get a non-null
priority (`VARCHAR(8)`, default `standard`) classified from their saved text;
reruns reconcile the deterministic classifier without changing already-correct
priorities. The migration does not alter complaint chronology, acceptance timestamps, users,
staff history or existing escalation records. A fresh database gets the same
model/table definitions. Standalone priority-only command:

```powershell
& .\.venv\Scripts\python.exe -m staff.migrate_priority
```

With the owner's prior explicit authorization, the migration was applied and
rerun on the confirmed local test database `localhost/complaint_portal` on
December 17, 2026. Five complaints were classified as Standard after excluding
generated question wording; explicit student urgency remains covered by tests.
Existing row content/counts across 16 tables were verified unchanged apart from
the new priority field. No migration rerun is needed for this database. Restart
the API so its running process uses the new code.

The Windows escalation task is currently **not registered** on this machine.
To run even when browser portals are closed, register the existing minute-based
task (the per-command execution policy accommodates local script restrictions):

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\staff\register_escalation_task.ps1
```

This registers `UniVoice accepted complaint escalation`, starts in one minute,
repeats every minute, uses backend/.venv/Scripts/pythonw.exe with backend as its
working directory, prevents overlapping task instances, and logs to escalation.log.
PostgreSQL must be running. The current task runs while this Windows account is
logged in. For operation after signing out, configure that named task in Windows
Task Scheduler to run whether the user is logged in or not, using the intended
account and its credentials. At/after a deadline, the next successful sweep
normally routes the complaint within one minute. A matching department HOD must
exist; missing HOD configuration is logged and retried. To run a sweep manually:

```powershell
& .\.venv\Scripts\python.exe -m staff.escalation
```

No scheduled sweep or escalation email was triggered against the existing local
complaints during verification. .env and private uploads were left untouched.

## Verification and changed files

Run checks from their respective folders:

```powershell
# backend: isolated SQLite and temporary uploads, .env loading disabled
& .\.venv\Scripts\python.exe -m unittest discover -s tests -p 'test_*.py'
# backend: separate disposable local PostgreSQL database; requires CREATEDB
& .\.venv\Scripts\python.exe tests/verify_postgres_admin_migration.py
# frontend
npm.cmd test
npm.cmd run build
```

Checks cover API permissions, keyword classification, submission persistence,
combined priority filters, persistent dashboard hiding/reconnects, preservation
of student/HOD access, pagination clamping, unknown routes and role gates,
shared auth branding, rejection cancel/blank/failure/retry behavior, the exact
5-hour and 24-hour boundaries, and safe escalation retries. The PostgreSQL
check simulates missing accepted_at/priority/removal schema, reruns migrations,
checks original timestamps/history, authenticates the inbox/WebSocket, races
two scheduler sweeps with a manual escalation and checks one event/notification,
and drops only its generated test database. Configured local inbox filters,
live_snapshot, application startup and /docs HTTP 200 were also checked.
Frontend verification uses rendered jsdom tests and mocked HTTP/WebSockets;
no desktop/mobile browser visual inspection was performed.

Passed: 27 backend tests, 25 frontend tests, the PostgreSQL integration check,
production build, changed-component ESLint and scheduler PowerShell syntax.

Backend: priority.py, complaints.py, guided.py; staff/models.py, admin_inbox.py,
workflow.py, presentation.py, routes.py, escalation.py, setup.py,
migrate_priority.py, register_escalation_task.ps1. Frontend: App.jsx, uetTheme.css,
student.css, AuthPage.jsx, staff/AdminInbox.jsx, HodInbox.jsx, RejectionDialog.jsx,
DashboardRemovalDialog.jsx, pages/NotFound.jsx, services/useAdminLive.js.
Tests: backend/tests/test_admin_workflow.py, test_student_portal.py,
verify_postgres_admin_migration.py; frontend/tests/studentFlows.test.mjs.
