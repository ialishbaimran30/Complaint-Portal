# One designated HOD for new escalations

This replaces the department-based recipient provisioning instructions in earlier setup notes. Concern selection still selects the guided questions; existing answer JSON, complaint department/category metadata, profile departments, assignments and historical staff/priority records remain stored. Student and Admin complaint summaries/tables no longer display Department or Category, and Admin department filters are ignored. HOD complaint details also omit the obsolete department summary.

## Routing, access and migration

`staff_routing_config` stores one backend-selected account. `python -m staff.setup designate-hod <email>` accepts only an existing **active** account with role `hod`. There is no implicit choice, category mapping, fallback to a random HOD or need to create an account for each department.

The additive migration introduces `users.is_active BOOLEAN NOT NULL DEFAULT TRUE`, preserving every existing account as active. Inactive accounts cannot authenticate or continue a session, and cannot be designated. It also adds `staff_routing_config` and `escalation_recipients`. Original acceptance/classification timestamps and history are not rewritten. No dependency changes are needed.

Every new escalation records its immutable recipient in `escalation_recipients` in the same transaction as the existing escalation event, HOD alert and email job. HOD inbox/detail/attachment queries use that recorded ID for these cases, regardless of complaint category, saved department, historical assignment or the HOD's profile department. Another HOD, even in the same department, cannot access a newly routed complaint. Notifications and email sending are scoped to that recorded account. Configuration changes affect future escalations only; they do not redirect existing cases or emails.

Cases without a new recipient record keep the previous historical access rules. The migration does not retroactively assign already-escalated legacy cases or delete historical access/audit entries. Pending older cases receive a designated recipient when they first escalate under the updated workflow.

Missing/inactive/non-HOD configuration produces one shared configuration message. Eligible complaints remain pending and the existing scheduler retries them; old department-routing blockers are replaced/cleared on the next attempt. The existing quiet diagnostic and Admin-only bell behavior remain in place. The manual Escalate action, if used, shares the same eligibility, configuration and access checks.

## Commands: Windows PowerShell

From the project root:

```powershell
Set-Location .\backend
& .\.venv\Scripts\python.exe -m staff.setup migrate
& .\.venv\Scripts\python.exe -m staff.setup designate-hod hodce@uet.edu.pk
& .\.venv\Scripts\python.exe -m staff.setup audit
& .\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000
```

**Already applied locally:** the migration was tested first in an isolated PostgreSQL database, then applied to the previously confirmed `localhost/complaint_portal` test database. Existing `hodce@uet.edu.pk` was verified active with role HOD and designated. Its Computer Engineering profile value was not changed. The running scheduler recovered four overdue cases previously blocked by department routing; read-only inspection found four recorded recipients, four persisted HOD escalation notifications and no remaining routing issues. No new operational accounts were created. `.env` files and private uploads were untouched. Other deployments need the migration before starting code that queries the new account/recipient fields.

To change the designated account later:

```powershell
& .\.venv\Scripts\python.exe -m staff.setup designate-hod another-authorized-hod@uet.edu.pk
```

Use a real existing active HOD email. Assignment is backend-only, persistent and immediate; do not put a student/Admin account here. A dedicated email per concern/department is no longer needed.

## Exact deadlines and scheduler

Both single and bulk Admin acceptance retain the original transaction that records `accepted_at` and `escalation_due_at`. Urgent is **acceptance + 4 hours**; medium/low is **acceptance + 24 hours**. Opening or acknowledging does not start the timer. The existing local multilingual title/description classifier, context guards, uncalibrated scores and conservative four-hour fallback for missing/uncertain inference are unchanged and internal.

The FastAPI lifespan starts the automatic deadline worker before ML loading. It works with no Admin browser connection, catches up overdue cases on restart and retries configuration failures. Resolved, rejected, unaccepted and already-escalated cases are skipped. Existing row locks, a unique recipient record and escalation state make concurrent/manual/automatic retries idempotent. HOD access is checked before delivery commits. The existing WebSocket snapshots update inbox rows, tab counts and bell after committed delivery, reconcile missed events and deduplicate notifications.

A separate continuous worker is optional and safe alongside API workers:

```powershell
& .\.venv\Scripts\python.exe -m staff.escalation --worker
```

Optional existing Windows Task Scheduler integration:

```powershell
& .\staff\register_escalation_task.ps1
Start-ScheduledTask -TaskName 'UniVoice accepted complaint escalation'
```

The existing one-shot escalation/email sweep is still `python -m staff.escalation`. The original email job/SMTP path now validates recorded recipient access and active state, so changing designation cannot send an old job to the new account. External email delivery still depends on the configured sending process/provider; no live external test email was sent.

## Verification without waiting four/24 hours

```powershell
# From backend:
& .\.venv\Scripts\python.exe tests\verify_postgres_admin_migration.py
& .\.venv\Scripts\python.exe -m unittest discover -s tests -p "test_*.py" -q
& .\.venv\Scripts\python.exe -m priority_ai.evaluate_routes
# From frontend:
npm.cmd test
npm.cmd run build
.\node_modules\.bin\eslint.cmd src/pages/MyComplaints.jsx src/pages/ComplaintDetails.jsx src/components/staff/AdminInbox.jsx src/components/staff/HodInbox.jsx
```

The PostgreSQL verifier creates/drops a uniquely named local test database; it never rebinds tests to the configured complaint database. It exercises old-schema migration/reruns, both exact deadline boundaries, missing designation, overdue recovery without an Admin connection, live authenticated HOD bell delivery, multiple categories and historical assignments reaching the same recorded recipient, wrong-HOD denial, concurrent duplicate prevention and email job ownership. The successful cross-category run used `univoice_admin_schema_test_70501763e8f84b6e9ad366565dd4341e`, removed afterward.

SQLite/HTTP regression tests additionally cover all four guided categories at both deadlines, same-department HOD denial, inactive-account rejection, missing/non-HOD designation rejection, designation rotation without case reassignment, retained legacy access, profile preservation, and absent Department/Category UI fields. Frontend tests use the real Vite-transformed React app in jsdom with controlled WebSocket events. A manual Chrome/mobile walkthrough, real four/24-hour soak and actual external email delivery remain unverified.

Completed checks: **60 backend tests**, **46 frontend tests**, isolated PostgreSQL migration/routing/WebSocket tests, production Vite build and targeted ESLint all passed. The candidate-training PowerShell wrapper also passed syntax validation. The real pinned-model route evaluation was rerun successfully; results and data limitations are below.

## Verified-label learning and current evaluation

No independently verified operational dataset or promoted candidate registry was present. The current model remains active. No predictions, Admin acceptance or escalation outcomes were used as ground-truth labels. Existing audit labels can be exported only as proposals requiring independent human verification and anonymization before import.

The existing offline training workflow requires **180 verified examples minimum**: for each of URGENT/STANDARD in each of English (`en`), Urdu (`ur`) and Roman Urdu (`roman_ur`), 20 train + 5 validation + 5 held-out test examples. Include ambiguous/negated text, informal spelling and mixed-language examples; keep related paraphrases in one split. Remove identities and attachments/private notes. The import schema and explicit independent verification/anonymization attestations are documented in `AI_URGENCY_WORKFLOW.md`.

```powershell
# Optional backend-only draft collection; manually anonymize/label independently.
& .\.venv\Scripts\python.exe -m priority_ai.learning collect --complaint-id 123 --output .priority_training\draft.jsonl
& .\.venv\Scripts\python.exe -m priority_ai.learning import .priority_training\reviewed.jsonl --dataset .priority_training\verified.jsonl
& .\.venv\Scripts\python.exe -m priority_ai.learning train --dataset .priority_training\verified.jsonl --version urgency_v1
& .\.venv\Scripts\python.exe -m priority_ai.learning evaluate --dataset .priority_training\verified.jsonl --version urgency_v1
```

Evaluation reports urgent recall and every urgent false negative, standard recall, macro F1 and confusion matrices separately for validation/test and each language. Failed/insufficient training leaves serving unchanged. Candidate versions are immutable; promotion requires the existing gates in every group and an explicit command:

```powershell
& .\.venv\Scripts\python.exe -m priority_ai.learning promote --version urgency_v1
# Restart backend processes to load the promoted version.
& .\.venv\Scripts\python.exe -m priority_ai.learning rollback --version base
# Restart again after rollback; previously promoted versions can also be targets.
```

For periodic candidate training after a verified dataset exists:

```powershell
& .\priority_ai\train_candidate.ps1 -DatasetPath .priority_training\verified.jsonl
```

The wrapper trains and re-evaluates a timestamped candidate, never promotes it, and refuses to proceed without verified data. To schedule it weekly (optional; not registered during this work):

```powershell
$backendPath = (Get-Location).Path
$trainingScript = Join-Path $backendPath 'priority_ai\train_candidate.ps1'
$trainingAction = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument ('-NoProfile -WindowStyle Hidden -File "' + $trainingScript + '"') -WorkingDirectory $backendPath
$trainingTrigger = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Sunday -At '02:00'
$trainingSettings = New-ScheduledTaskSettingsSet -Hidden -StartWhenAvailable -MultipleInstances IgnoreNew
Register-ScheduledTask -TaskName 'UniVoice urgency candidate training' -Action $trainingAction -Trigger $trainingTrigger -Settings $trainingSettings -Description 'Train/evaluate only independently verified anonymous labels; never auto-promote.' -Force
```

The unchanged pinned CPU classifier was re-evaluated on the existing **57 synthetic** examples (19 per language; 27 urgent, 30 standard; nine projector specification checks are separate from held-out evidence). Urgent recall: **96.3% overall**, English **100%**, Urdu **88.9%**, Roman Urdu **100%**. One urgent Urdu lab-disruption example was missed; details are in `priority_ai/ROUTE_EVALUATION.md`. Standard recall is only **20%**, showing many conservative false-urgent routes. These small synthetic results do not establish operational multilingual accuracy. No verified candidate could be evaluated/promoted; verified labels remain the data gap.

## Files changed

- `backend/auth.py`: compatible active-account field and session/login checks.
- `backend/staff/models.py`, `designation.py`, `migrate_designation.py`, `setup.py`, `audit.py`: persistent designation, recorded recipients and data-preserving migration/commands.
- `backend/staff/routing.py`, `workflow.py`, `routes.py`, `admin_inbox.py`: one-recipient routing, recorded-ID access, retained legacy scope and ignored old Admin department filters.
- `backend/staff/email_tracking.py`, `escalation.py`: recorded-recipient/active checks for HOD view and email delivery.
- `backend/assistant/tracking.py`, `guides.json`: designated-HOD help wording.
- `frontend/src/pages/MyComplaints.jsx`, `ComplaintDetails.jsx`, `components/staff/AdminInbox.jsx`, `HodInbox.jsx`, `student.css`: remove complaint metadata fields/filters and fit the five-column Student table; profile/guided data retained.
- `backend/priority_ai/train_candidate.ps1`: periodic candidate wrapper without auto-promotion; current classifier/training policy/dependencies unchanged. Real-model evaluation artifacts were regenerated.
- Backend and frontend regression tests; this report. No `.env`, private upload or historical-recipient rewrite.
