# Admin-to-HOD escalation and bell-only notifications

This update supersedes the Admin routing-warning panel described in `SCHEMA_ESCALATION_COMPATIBILITY.md`. Routing warnings now appear only in the Admin bell. The connection indicator is inside each bell menu, not displayed as a horizontal Live Inbox notification on a dashboard.

## Cause of the 409 and current routing scope

Read-only inspection verified that **`hodce@uet.edu.pk` has role `hod` and department `Computer Engineering`**. The configured categories write routing units into `complaints.department`: Academic Affairs, Campus Administration, Student Affairs and Student Support. Historical `assigned_to` values take precedence. These units are not verified aliases for Computer Engineering. No cross-department mapping or widened HOD access was introduced.

The 409 occurs when an otherwise eligible escalation cannot select a HOD account whose department exactly matches that effective routing unit. It is a legitimate conflict, not a WebSocket problem. All four units above still lack authorized HOD accounts in the configured local test database. The UI now disables manual Escalate when the backend reports that blocker and displays its reason on details. The POST rechecks the same eligibility/recipient rules, so a routing change after the page loads still returns 409 instead of delivering to an unauthorized user.

## Behavior

- Admin Update Status, its dropdown and its staff-note form are removed. API available actions exclude it. Both Admin action endpoints reject an Admin `status` request with 403, including for historically assigned complaints. Historical status events remain readable. Acknowledge, Accept, Reject and HOD Mark In Progress/Resolve are preserved.
- Single and bulk acceptance still commit the original acceptance timestamp and a persisted deadline together. Urgent is four hours; medium/low use 24 hours. Opening and acknowledging do not start a clock. The existing local classifier and internal review fallback are unchanged; no AI priority data is shown in a portal or bell.
- FastAPI starts the independent deadline worker before model initialization. It runs with the Admin browser closed, catches up overdue cases after restart, and checks the nearest deadline rather than relying on a minute-sized polling sweep. Rejected, resolved, unaccepted and already escalated cases are excluded.
- Missing recipients leave a case un-escalated and eligible for retry. Persisted routing diagnostics generate Admin-only bell entries. An unchanged failure is not re-logged every second. Once an authorized HOD is provisioned, the next sweep retries the existing overdue case.
- Successful delivery uses the same exact routing scope as the HOD inbox query. The service verifies recipient visibility before the transaction commits. Existing complaint/recipient locks and escalation state prevent duplicate escalation history, HOD alerts and queued email jobs across concurrent/manual/automatic retries. Email integration is preserved.
- Admin bell entries combine persisted complaint/read state and persisted routing issues. Stable `complaint:<id>` and `routing:<id>` identities keep distinct events separate and allow snapshot deduplication. Opening the bell does not mark anything read. Opening full details marks the complaint and the current routing issue read for that Admin. The new `admin_routing_reads` table preserves this state across reloads/reconnects; a changed routing issue is unread again. A resolved issue disappears from the bell.
- HOD bell entries come from that recipient's stored escalation alerts, intersected with the existing HOD complaint scope. They use stable `escalation:<id>` identities. Admin routing diagnostics are never included. Opening full HOD details records the existing HOD read state; opening the bell leaves it unread. The same authenticated snapshot updates the HOD list, tab counts and bell together.
- The existing WebSocket re-authenticates sessions, reconciles persisted snapshots on reconnect and deduplicates notifications. Dashboard banners and routing panels are absent; action errors/blocker reasons on the details page remain visible.

## Migration and local startup

From the project root in Windows PowerShell:

```powershell
Set-Location .\backend
& .\.venv\Scripts\python.exe -m staff.setup migrate
& .\.venv\Scripts\python.exe -m staff.setup audit
& .\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000
```

The rerunnable migration adds `admin_routing_reads` through the existing `staff.setup migrate` workflow. It **was applied to the previously confirmed local test database `localhost/complaint_portal`**. The command reported zero acceptance/priority/deadline backfills. Existing records and role permissions were preserved; `.env` files and private uploads were untouched. Run this migration on any other deployment before restarting the updated backend.

The API starts the automatic scheduler; a separate worker is optional:

```powershell
& .\.venv\Scripts\python.exe -m staff.escalation --worker
```

Optional Windows Task Scheduler integration, safe alongside API workers:

```powershell
& .\staff\register_escalation_task.ps1
Start-ScheduledTask -TaskName 'UniVoice accepted complaint escalation'
```

The existing one-shot escalation/email sweep remains supported with `python -m staff.escalation`. Actual email sending still depends on the existing sending process/configuration; no live external test emails were sent.

## Configure an authorized local test HOD

The repeatable isolated verifier below provisions synthetic accounts automatically. For a manual test against your configured local test database, supply an approved test account email and exact routing unit:

```powershell
$testHodEmail = Read-Host 'Approved Student Affairs test HOD email'
& .\.venv\Scripts\python.exe -m staff.setup create hod $testHodEmail --name 'Authorized Student Affairs Test HOD' --department 'Student Affairs'
```

The command prompts securely for password and confirmation. Use an approved name/account owner for real operational setup. To provision other missing units using their independently authorized recipients:

```powershell
$routingUnits = @('Academic Affairs', 'Campus Administration', 'Student Affairs', 'Student Support')
foreach ($routingUnit in $routingUnits) {
    $hodEmail = Read-Host "Authorized HOD email for $routingUnit"
    $hodName = Read-Host "Authorized HOD name for $routingUnit"
    & .\.venv\Scripts\python.exe -m staff.setup create hod $hodEmail --name $hodName --department $routingUnit
}
```

Skip any unit already provisioned; the CLI rejects duplicate emails. No institution-authorized alias from those units to Computer Engineering was supplied, so no mapping command that silently grants access to `hodce@uet.edu.pk` is offered. If that HOD is intended to cover another unit, the institution must explicitly establish that authorization before changing the routing/access model.

## Repeat the full flow without waiting

From `backend`:

```powershell
& .\.venv\Scripts\python.exe tests\verify_postgres_admin_migration.py
& .\.venv\Scripts\python.exe -m unittest discover -s tests -p "test_*.py" -q
```

The PostgreSQL verifier uses configured local credentials only to create a uniquely named disposable test database, rebinds the app to it, uses synthetic data and controls the clock at one microsecond before and exactly at both deadlines. It tests missing-HOD 409, the disabled action and reason, Admin bell unread/read persistence over authenticated WebSocket reconnects, provisioning an authorized synthetic HOD, automatic recovery with **no Admin connection open**, one HOD notification, live list/count updates, wrong-department denial and concurrent retry idempotence. It removes its generated database afterward. It does not change the configured complaint database or wait four/24 hours. Model inference is disabled only inside this workflow test because classifications are controlled fixtures; production classifier behavior is unchanged.

From `frontend`:

```powershell
npm.cmd test
npm.cmd run build
.\node_modules\.bin\eslint.cmd src/components/staff/AdminInbox.jsx src/components/staff/HodInbox.jsx src/components/staff/AdminNotificationMenu.jsx src/services/useAdminLive.js
```

Completed: **57 backend tests**, **45 frontend tests**, the isolated PostgreSQL flow, build and targeted lint. The PostgreSQL run used `univoice_admin_schema_test_4858cb8f854f4d16b9facba73debe89b`, removed afterward. Frontend integration uses the real Vite-transformed React application in jsdom with controlled WebSocket messages, verifying bells while the UI is mounted, reconnect deduplication, list refresh, status-control removal and blocker feedback. Authenticated live WebSocket delivery was verified separately against PostgreSQL. No manual Chrome/mobile walkthrough or real four/24-hour wall-clock soak was performed.

Operational recipient provisioning remains pending because approved recipient identities/credentials were not supplied. HOD routing failures will remain legitimate until those units are configured. No operational HOD accounts were fabricated.

## Files changed

- Backend actions/routing: `staff/presentation.py`, `staff/routes.py`, `staff/routing.py`.
- Persisted bell state/migration: `staff/models.py`, `staff/migrate_escalation_compat.py`.
- Existing snapshot delivery: `staff/admin_inbox.py`, `staff/hod_inbox.py`.
- Frontend: `components/staff/AdminInbox.jsx`, `HodInbox.jsx`, `AdminNotificationMenu.jsx`, `services/useAdminLive.js`.
- Tests: `backend/tests/test_priority_ai.py`, `test_student_portal.py`, `verify_postgres_admin_migration.py`, `frontend/tests/studentFlows.test.mjs`.
- Documentation: this file. No dependency changes are required.
