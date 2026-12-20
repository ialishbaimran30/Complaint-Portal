Admin review, live inbox and priority-based escalation
==============================================

Priority update: see [ADMIN_PRIORITY_SETUP.md](ADMIN_PRIORITY_SETUP.md) for the
current 5-hour Urgent / 24-hour Standard escalation rule, persistent Admin
dashboard hiding, centered rejection popup, new migration and latest checks.

The active /admin inbox uses a 300ms title/tracking-code search debounce. Aborted
or older responses cannot replace a newer query. Current tab, Read/Unread filter,
page and checkbox selection are retained during live refreshes. When a selection
or rejection dialog is active, incoming rows are announced without moving the
selection; the counts still update. Show new complaints explicitly opens the
Unread inbox. WebSocket snapshots deduplicate IDs and reconcile missed arrivals
after a reconnect. List retrieval, checkbox selection and WebSocket delivery do
not create AdminComplaintRead rows. Opening the details endpoint does.

Both action APIs and bulk screening enforce: Open -> Acknowledge -> Accept/Reject.
Acknowledgement is recorded once for the complaint; each deciding Admin must also
have opened it. Decisions before acknowledgement return HTTP 409. Bulk decisions
validate the entire selection before saving anything. Acknowledgement is red and
prominent. Reject opens a centered white popup with a public reason field,
Confirm Rejection and Cancel, and no blurred backdrop. The background remains
visible. Cancel sends no action.

Admin labels a new submission Pending review. Students see Submitted. Acceptance
records StaffCase.accepted_at and a public Accepted by Admin event, leaving the
student status unchanged. Explicit department assignment can still move it to In
Progress. Rejection requires and publishes the reason, stores it for the student
details page, and changes the status to Rejected.

Migration (before restarting the API)
------------------------------------

From the repository root in PowerShell:

    Set-Location .\backend
    & .\.venv\Scripts\python.exe -m staff.setup migrate

The existing staff setup workflow now includes the Admin review migration in
the same transaction. The standalone `-m staff.migrate_admin_review` command is
also supported. `create_all` alone does not add columns to existing tables.

This adds accepted_at as PostgreSQL TIMESTAMP WITH TIME ZONE NULL, with no
default, and backfills it from the earliest
recorded approve StaffEvent for existing eligible cases. It is safe to repeat;
no existing history, users, complaints or reads are deleted. Legacy accepted
records lacking an acceptance event retain a null timestamp and do not get an
invented deadline. Those records need their original acceptance time supplied
through a reviewed data correction before automatic escalation is possible.
Restart the API after migration. Do not change .env for the fixed 24-hour rule.

Run and schedule escalation
---------------------------

From backend, run a single sweep manually:

    & .\.venv\Scripts\python.exe -m staff.escalation

The runner no longer uses review/resolution age environment variables. At or
after accepted_at + 5 hours (Urgent) or 24 hours (Standard), an eligible,
still-open complaint can escalate.
Resolved/rejected, unaccepted, and already escalated cases are skipped. The job
and manual endpoint lock the same complaint row, recheck eligibility, and commit
the escalation event, case timestamp and HOD alerts together. Retrying either
path creates no second escalation event or second escalation alert per recipient.

HOD routing uses the assigned department, or the original complaint department
when unassigned. Configure a HOD account with that exact department using the
existing staff setup workflow. Department HODs see their assigned/escalated cases;
unrelated departments cannot open them. If there is no matching HOD, the runner
logs a skipped complaint and retries on the next sweep rather than broadcasting
it to all HODs or marking it escalated without a recipient.
The open HOD inbox uses its existing ten-second polling support to pick up routed
escalations; browser activity is not required for the escalation job itself.

To register the Windows Task Scheduler integration, from backend:

    & .\staff\register_escalation_task.ps1

This registers "UniVoice accepted complaint escalation" for the current Windows
account, starting in one minute and repeating indefinitely every minute. It uses
the virtual environment's pythonw.exe and backend working directory, prevents
overlapping runs, and starts a missed run when possible. The portal can be closed;
Sweep output and failures are appended to backend/escalation.log.
PostgreSQL must be running. The first scheduled sweep at/after the threshold
normally escalates within one minute. The default task runs while this Windows
account is logged in. For operation after signing out, edit this named task in
Task Scheduler to Run whether user is logged on or not and supply the account
credentials yourself, or run the same Python command from an existing server
scheduler. No task was registered on your computer during implementation.

Inspect the integration with:

    Get-ScheduledTask -TaskName 'UniVoice accepted complaint escalation'

Existing optional SMTP escalation delivery is retained. With no SMTP configured,
in-app HOD alerts still work and email stays queued. Database notifications are
deduplicated; SMTP transport has its existing retry behavior.

WebSockets and deployment
-------------------------

/api/admin-inbox/live is Admin-only and uses the existing HttpOnly session cookie,
FRONTEND_ORIGIN check, regular session revalidation and database snapshot transport.
The Student notification WebSocket shares backend/realtime.py. Both streams work
across workers and external escalation jobs. Forward WebSocket Upgrade requests
for both paths when deploying behind a reverse proxy.

Verification and files
----------------------

Earlier portal validation: 20 frontend tests, production build, changed-file
ESLint, and PowerShell parser validation for the scheduler script. Full-project
lint retains four pre-existing staff component errors.

Schema-fix validation: all 23 isolated API tests passed. The explicit PostgreSQL
integration check creates a disposable database on the configured local server,
removes accepted_at to reproduce the old schema, and verifies the canonical
migration and standalone reruns, exact column type, confirmed-event backfill,
unknown acceptance times, record preservation, authenticated inbox/WebSocket,
new acceptance timestamps, /docs, the exact 24-hour threshold and retry safety.
It drops only its own generated test database on completion. Requires CREATEDB:

    # backend, separate process from the isolated SQLite tests
    & .\.venv\Scripts\python.exe tests/verify_postgres_admin_migration.py

With the owner's explicit authorization, staff.setup migrate was applied to
localhost/complaint_portal (confirmed local test database) on December 17, 2026.
Four timestamps were recovered from confirmed approval events; zero eligible
cases remained without acceptance evidence. Existing row counts and content
across all 15 existing tables were verified unchanged, excluding the intended
new accepted_at values. The existing Admin inbox and live_snapshot loaded all
five complaints, and application startup and /docs returned HTTP 200.
No migration rerun is required for that database; restart the existing API
process. Other deployments must run the command above before restarting.
Concurrent-worker load and rendered browser checks were not performed for this
schema fix; PostgreSQL row locks protect production escalation serialization.

    # frontend
    npm test
    npm run build
    # backend (isolated SQLite and temporary uploads; .env loading disabled)
    & .\.venv\Scripts\python.exe -m unittest discover -s tests -p 'test_*.py'

Changed: backend/realtime.py, student_notifications.py, guided.py; staff/models.py,
workflow.py, presentation.py, routes.py, admin_inbox.py, escalation.py; added
staff/migrate_admin_review.py and staff/register_escalation_task.ps1. Frontend:
components/SignOutButton.jsx, StudentLayout.jsx, staff/AdminInbox.jsx,
staff/RejectionDialog.jsx, services/useAdminLive.js, uetTheme.css,
staff/HodInbox.jsx (existing poll support),
pages/MyComplaints.jsx and ComplaintDetails.jsx. Tests: backend/tests/
test_admin_workflow.py, test_student_portal.py, frontend/tests/studentFlows.test.mjs.

Scheduler registration is a separate deployment step if it was not previously
completed. This schema fix did not change scheduler configuration, .env or
private uploads, and did not send escalation emails. Existing records were
preserved; only confirmed acceptance timestamps were backfilled in the local
test database.
