# Schema compatibility and automatic HOD escalation

## Findings on the configured local test database

Read-only inspection of `localhost/complaint_portal` confirmed the attempted repair had already added `complaint_priorities.escalation_route`: `VARCHAR(8) NOT NULL DEFAULT 'urgent'`, with the named check constraint allowing only `urgent` and `standard`. All nine stored values were valid. The earlier SELECT succeeds now. PostgreSQL timestamps for classification, review, acceptance and escalation deadlines are timezone-aware.

The original failure was reproduced against an isolated old schema: `psycopg.errors.UndefinedColumn`, SQLSTATE **42703**, `column complaint_priorities.escalation_route does not exist`. There was no available original traceback file; this is an explicit reproduction, not a claim that the current database still fails.

The model now matches the valid manual repair. The rerunnable compatibility migration adds the column if absent, repairs NULL routes conservatively without rewriting original classifications/overrides, validates values, enforces the type/default/nullability/check, and creates persistent escalation routing diagnostics. Invalid non-NULL route values abort the transaction rather than silently replacing history. A legacy seed INSERT explicitly disables new Python defaults so it cannot mention an escalation column before the migration adds it.

The tested migration **was applied to `localhost/complaint_portal`**, previously explicitly confirmed as a local test database. It backfilled zero acceptance timestamps, zero priority records and zero deadlines. Before/after fingerprints verified complaint records, original priority data, priority audit history and staff history were unchanged; all existing non-NULL acceptance timestamps were unchanged. Actual Admin list and snapshot functions subsequently loaded seven visible rows. The audit reported four pending routing failures. No `.env` or private uploads were modified.

## Why HOD routing was blocked

`seed_guided.py` configures complaint **routing units**:

| Category | Routing unit (`complaints.department`) |
|---|---|
| Academic Concern | Academic Affairs |
| Campus Facilities | Campus Administration |
| Safety & Wellbeing | Student Affairs |
| Something Else | Student Support |

These are not aliases for a student's academic department. Historical explicit `assigned_to` routing takes precedence and is preserved. The configured database has one HOD account, scoped to **Computer Engineering**, and no authorized accounts for the four units above. No evidence establishes that the Computer Engineering HOD is authorized for those units; no alias, reassignment or widened access was invented.

The supported model is exact matching between the effective routing unit and a HOD account's department. Provision real, authorized HOD recipients for the units that the institution confirms. Account email/name/password cannot be inferred, so no production/local operational HOD accounts were created by the implementation.

## Exact PowerShell commands

From the project root:

```powershell
Set-Location .\backend
& .\.venv\Scripts\python.exe -m staff.setup audit
& .\.venv\Scripts\python.exe -m staff.setup migrate
& .\.venv\Scripts\python.exe -m staff.setup audit
```

The audit is read-only and prints schema details and aggregate routing configuration, not complaint text, identities, password hashes or credentials. Migration was already applied on this machine; the command is safe to rerun and is still required on any other deployment using the old schema.

Provision the authorized recipients, supplying actual approved staff names and dedicated official account emails:

```powershell
$routingUnits = @('Academic Affairs', 'Campus Administration', 'Student Affairs', 'Student Support')
foreach ($routingUnit in $routingUnits) {
    $hodEmail = Read-Host "Authorized HOD account email for $routingUnit"
    $hodName = Read-Host "Authorized HOD full name for $routingUnit"
    & .\.venv\Scripts\python.exe -m staff.setup create hod $hodEmail --name $hodName --department $routingUnit
}
```

Each command securely prompts for password and confirmation. Use only accounts authorized for that exact unit. Existing emails cannot be reused for another account, and the current model scopes an account to one department; do not casually change the existing Computer Engineering HOD's department. If the institution intends a different mapping, obtain that explicit authorization and implement it consistently in recipient selection and HOD access; no such mapping was supplied here.

Start/restart the backend using the existing venv:

```powershell
& .\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000
```

FastAPI's lifespan starts the automatic deadline worker before ML initialization. It runs independently of every browser, catches up overdue cases on restart, and waits for the nearest deadline with at most a one-second recheck for newly accepted work. No Admin Escalate click is needed. Keep the API running; a stopped machine/database cannot deliver on time.

Optional separate continuous worker, safe alongside the API:

```powershell
& .\.venv\Scripts\python.exe -m staff.escalation --worker
```

Optional Windows Task Scheduler registration and immediate start:

```powershell
& .\staff\register_escalation_task.ps1
Start-ScheduledTask -TaskName 'UniVoice accepted complaint escalation'
```

The existing one-shot escalation/email sweep remains available:

```powershell
& .\.venv\Scripts\python.exe -m staff.escalation
```

Existing SMTP/queued-email integration is preserved; the automatic deadline worker commits the existing email job and HOD alerts atomically with escalation. Actual external email delivery still requires the existing sender/SMTP configuration and sending process. This change does not introduce a second email provider or send live test emails.

## Behavior

- Both single and bulk acceptance use `screen_complaint`: acceptance and the four-hour or 24-hour deadline commit together. Open/acknowledge actions do not start the timer.
- The classifier, internal conservative fallback and persisted original acceptance time are unchanged. Priority fields and review controls remain absent from all portal responses and interfaces.
- Unaccepted, rejected, resolved and already-escalated cases remain excluded. The manual action is optional and uses the same deadline eligibility rules.
- Exact routing selects and locks authorized HOD rows. Before delivery commits, the service verifies each selected recipient can query the case through the existing HOD inbox scope. Empty historical assignment strings now correctly behave as unassigned rather than blocking otherwise authorized visibility.
- No recipient means no escalation timestamp, escalation record, HOD alert or email job. The case remains pending and is retried automatically. A persistent routing issue appears under **Escalation routing needs attention** in the Admin inbox, including a complaint link and actionable message.
- An unchanged routing error logs only once, including across worker restarts. A changed error logs once again. Diagnostics participate in Admin WebSocket snapshots so the inbox refreshes after failure/recovery; diagnostic data is not sent to students or HODs.
- After an authorized recipient is provisioned, the next sweep retries the existing overdue case, clears the active diagnostic and delivers it once. Complaint row locks, locked recipient selection and existing escalation state prevent duplicate records/alerts under concurrent runs. Original staff and priority audit rows are retained.

## Verification commands and scope

```powershell
# From backend:
& .\.venv\Scripts\python.exe -m unittest discover -s tests -p "test_*.py" -q
& .\.venv\Scripts\python.exe tests\verify_postgres_admin_migration.py
# From frontend:
npm.cmd test
npm.cmd run build
.\node_modules\.bin\eslint.cmd src/components/staff/AdminInbox.jsx
```

The PostgreSQL verifier creates and drops only its uniquely named local test database. It reproduces SQLSTATE 42703, upgrades old and AI-era schemas, reruns migrations, preserves classifications/overrides/audits/timestamps, tests exact four-hour and 24-hour boundaries with a controlled clock, and runs concurrent escalation attempts. Its missing-recipient scenario confirms persistent quiet failure, authorized recovery, an authenticated live HOD WebSocket delivery, unread behavior, wrong-department denial, one escalation event, one HOD alert and one existing email job. Tests use synthetic accounts, not operational HOD accounts or private uploads.

Completed checks: **56 backend tests**, **44 frontend tests**, the production Vite build and targeted ESLint all passed. The successful PostgreSQL run used `univoice_admin_schema_test_58d13d4703c940ca9caa3c4950165b87`, which was removed afterward. The existing local backend also returned HTTP 200 from `/docs`. Frontend tests cover the new routing feedback, normal complaint workflows and continued absence of priority controls. No live external emails, real 4/24-hour wall-clock soak or manual browser/mobile walkthrough was performed. Operational HOD provisioning remains required before the currently blocked local cases can reach their authorized recipients.

## Files changed for this fix

- `backend/priority_ai/models.py`, `backend/priority_ai/migrate.py`: align route schema and make the legacy INSERT compatible with old schemas.
- `backend/staff/migrate_escalation_compat.py`, `backend/staff/setup.py`, `backend/staff/audit.py`: rerunnable upgrade and safe diagnostic command.
- `backend/staff/models.py`, `backend/staff/routing.py`, `backend/staff/workflow.py`, `backend/staff/escalation.py`: durable routing failures, exact authorized recipients, quiet retries and verified inbox visibility.
- `backend/staff/admin_inbox.py`, `frontend/src/components/staff/AdminInbox.jsx`: Admin-only routing diagnostics through the existing list and WebSocket flow.
- `backend/main.py`: start overdue escalation catch-up before model initialization.
- `backend/tests/test_priority_ai.py`, `backend/tests/verify_postgres_admin_migration.py`, `frontend/tests/studentFlows.test.mjs`: recovery, migration, concurrency, permissions and feedback regression coverage.

Existing classifier, acceptance timestamps, email configuration, HOD permissions and unrelated working edits—including `frontend/eslint.config.js`—were preserved.
