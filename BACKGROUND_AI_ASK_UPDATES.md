# Background classification, escalation and Ask UniVoice

For the latest routine-complaint regression diagnosis, actual submission results and safe legacy-record correction procedure, see [URGENCY_CLASSIFICATION_FIX.md](URGENCY_CLASSIFICATION_FIX.md).

The corrected portal policy is **immediate urgent escalation on Admin acceptance**, a **maximum four-hour acceptance-based safeguard for any still-pending urgent case**, and **24 hours for normal/medium cases**. Opening or acknowledging does not start the timer. Single/bulk acceptance and manual escalation share eligibility, routing and permissions. **Email inactivity reminders are separate: seven days without a meaningful status/progress update, for either priority.**

## Implementation

- The existing complaint submission service calls the process-cached classifier. Its default backend is now a bundled character 3–5 gram TF-IDF/logistic regression model. Serving uses JSON coefficients and Python, without Torch, a download, a paid API or a separate inference server. CPU inference remains outside the async event loop and concurrency is bounded. The optional pinned NLI implementation remains available separately.
- The derived subject and student-written answers are analyzed together, excluding generated question prompts and routing/category labels. The bundled v3 classifier requires an uncalibrated urgent score of at least 0.65 or affirmative urgency context. Scores in the review band request review without manufacturing urgency. The same versioned policy applies to candidate evaluation and promotion. Missing, failed, busy or timed-out inference preserves submission with an explicitly unclassified/pending result: routine text uses 24 hours, while affirmative emergency context retains urgent handling. Scores are not calibrated real-world probabilities.
- Existing internal classification fields and append-only review audit are reused. No priority controls or badges were added to any portal. Backend-only staff review requires an authenticated active staff account, current password, existing complaint scope and a nonblank correction reason. Original AI predictions are preserved separately from corrections. The CLI does not train on corrections automatically.
- Immediate acceptance uses the existing authorized HOD routing, escalation event, recorded recipient, bell/WebSocket and committed email outbox. Missing routing preserves acceptance and the due case for retry. Existing complaint access, designated-recipient configuration and historical access remain unchanged.
- Admins also receive a persisted escalation bell alert, with its own read state; opening the complaint marks the alert read. The assigned HOD retains the existing alert/read behavior. Scheduled and actual escalation timestamps appear in the existing complaint details views, including Student details. Urgent auto-escalation records urgency explicitly in its case-history reason.
- Seven-day inactivity reminders use a separate durable table with one unique message per complaint/activity window. A meaningful status/progress event (acceptance, In Progress, a historical substantive review/action/status update, or reopening) resets the timer. Reads, acknowledgement, escalation, mail tracking, priority corrections and note-only administrative entries do not. In Progress complaints can still receive a reminder after seven days without further progress; resolved/rejected complaints are excluded. Each unchanged inactivity window produces one reminder; a subsequent meaningful update creates a new window. This is independent of the existing one-time escalation notification email.
- Reminder delivery reuses the existing Brevo claim/retry/idempotency sender, locks and rechecks the complaint before sending, cancels stale windows after progress, and preserves sent/cancelled/retry history. Recipients must still have authorized complaint access. Anonymous complaint titles stay behind authenticated sign-in; descriptions, identities, attachments and notes are never mailed.
- Email processing now honors the stored deadline, including an immediate deadline, rather than recomputing four hours and delaying its email. Existing retry, claims, idempotency keys, confidentiality and answered/resolved exclusions are retained. An ambiguous provider outcome remains `delivery_uncertain` for investigation rather than blindly resending. This avoids claiming exactly-once inbox delivery from an HTTP call.
- The worker catches up on restart and checks new deadlines at most one second apart. Deadline proximity shortens the wait. Actual delivery still depends on backend/worker availability, database and provider latency. Acceptance and email delivery are separate transactions; email failure does not reverse escalation.
- The existing Ask UniVoice launcher supports mouse/touch pointer dragging, a six-pixel drag threshold, click suppression after a drag, viewport bounds and resize handling. Only its coordinates are saved in browser local storage. Keyboard activation and existing chat behavior remain available.
- The public guide manifest now contains 23 role-scoped guides, including account settings, verified email replacement, recovery, backup email and current escalation/classification guidance. Generic policy explanations are allowed; complaint-specific priority scores and staff notes remain excluded. Database status lookup remains read-only and works offline.

## Evaluation

`backend/priority_ai/urgency_examples.json` contains **196 synthetic authored examples**, not private records or independently verified real-world labels. All texts and split assignments remain unchanged; v3 adds routine-versus-emergency training coverage and transparently revises eight older academic/equipment labels for the current emergency-only policy. Distribution:

| Split | English | Urdu | Roman Urdu | Total |
| --- | ---: | ---: | ---: | ---: |
| Training | 76 | 40 | 40 | 156 |
| Validation | 8 | 4 | 4 | 16 |
| Test | 12 | 6 | 6 | 24 |

Training contains 65 urgent and 91 standard examples; validation contains 8/8 and test contains 11 urgent/13 standard. Seven training labels and one equipment-only test label were revised, with original labels and policy reasons retained in the manifest. Texts are unique across splits. They cover threats, harassment, medical emergencies, electrical/gas/fire hazards, academic disruption, routine attendance/timetables/equipment/admin requests, negation, ambiguity and spelling mistakes. The artifact records the data digest, model version and routing policy. Full per-class/language metrics are in `backend/priority_ai/lightweight_evaluation.json`.

Held-out test results for the **complete serving decision**, including its conservative policy:

| Group | Accuracy | Urgent recall | Macro F1 | Support |
| --- | ---: | ---: | ---: | ---: |
| All | 100% | 100% | 1.0000 | 24 |
| English | 100% | 100% | 1.0000 | 12 |
| Urdu | 100% | 100% | 1.0000 | 6 |
| Roman Urdu | 100% | 100% | 1.0000 | 6 |

The current synthetic test matrix is `[[13,0],[0,11]]`, with rows actual Standard/Urgent and columns predicted Standard/Urgent. Both classes have precision/recall/F1 of 1.0 and support 11 urgent/13 standard; validation also scores 100%. These are small **reused synthetic evaluation sets**, not a fresh independent production benchmark. They do not establish perfect real-world accuracy. Informal spelling, mixed language, indirect threats and complicated context remain limitations. Uncertain cases keep a review flag independently of urgency.

The current policy no longer treats a projector request as an emergency merely because it says urgent. Actual-model tests keep ordinary broken/needed projectors, attendance corrections and timetable updates normal, while exposed live wires and gas leaks are urgent. Do not use real emergencies to evaluate this system or rely on it as an emergency response service.

## Local PowerShell commands

From the project root:

```powershell
Set-Location backend
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt
& .\.venv\Scripts\python.exe -m priority_ai.lightweight evaluate
& .\.venv\Scripts\python.exe -m unittest discover -s tests
& .\.venv\Scripts\python.exe tests/verify_postgres_admin_migration.py
# Focused clock-driven checks (no four-hour/day-long waits and no real email):
& .\.venv\Scripts\python.exe -m unittest discover -s tests -p test_immediate_urgent.py
& .\.venv\Scripts\python.exe -m unittest discover -s tests -p test_reminders.py
```

The last command requires a local PostgreSQL login with `CREATEDB`. It creates and removes only a uniquely named disposable database, refuses a non-local server, uses synthetic records and mocked email, and leaves the configured application database untouched.

A rerunnable data-preserving migration, `backend/staff/migrate_reminders.py`, adds `complaint_reminder_emails` and `staff_alert_reads`. It shortens stale pending portal deadlines to acceptance plus 24 hours (normal) or at most four hours (urgent), preserving immediate deadlines, acceptance timestamps, original classification/audits and completed history. Apply through the existing setup workflow to an approved database:

```powershell
& .\.venv\Scripts\python.exe -m staff.setup migrate
```

Review the target database before running that command. The migration was tested only in disposable test databases; it was not applied to the configured application or production database. Run it locally before starting this version. Railway web and worker pre-deploy commands now use this same canonical setup migration; deploy to production only through your approved process.

Set these **non-secret** settings in the existing backend environment; no actual `.env` was edited by this implementation:

```ini
PRIORITY_MODEL_ENABLED=true
PRIORITY_CLASSIFIER_BACKEND=lightweight
UNIVOICE_RUN_ESCALATION_WORKER=true
```

Keep existing database, session, public frontend URL and Brevo settings. The existing `UNIVOICE_ESCALATION_EMAIL_ENABLED` controls one-time escalation notification emails. Separately set `UNIVOICE_REMINDER_EMAIL_ENABLED=true` to enable seven-day inactivity reminders after approving recipients and queued sends. The new reminder flag defaults to false, so an existing Brevo configuration does not silently enable new real messages. Portal escalation runs independently of both mail flags. No real emails were sent during these tests.

Start the API (which includes its worker by default):

```powershell
& .\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000 --reload
```

For a dedicated persistent worker, disable only the API's worker and run the worker separately:

```powershell
# API terminal
$env:UNIVOICE_RUN_ESCALATION_WORKER='false'
& .\.venv\Scripts\python.exe deploy.py web

# Separate terminal, from backend
& .\.venv\Scripts\python.exe deploy.py worker
```

Reuse the already-designated HOD. If it is not configured, select an existing active HOD explicitly (substitute its registered address):

```powershell
& .\.venv\Scripts\python.exe -m staff.setup designate-hod 'hod@example.com'
```

Refresh the curated local guide embeddings after changes:

```powershell
& .\.venv\Scripts\python.exe -m assistant.index
```

The guide index was refreshed successfully in this workspace: 13 updated, 23 total. Ollama/Chroma unavailability still falls back to the current built-in guides.

Frontend, from the project root in another terminal:

```powershell
Set-Location frontend
npm test
npx eslint src/components/AskUniVoice.jsx src/services/useDraggableLauncher.js
npm run build
npm run dev
```

## Training and staff corrections

The bundled artifact is already trained and needs no download. To reproduce it locally:

```powershell
# From backend; overwrites only bundled synthetic model/evaluation files
& .\.venv\Scripts\python.exe -m priority_ai.lightweight train
```

Keep genuine learning separate. Existing `priority_ai.learning` requires anonymized, independently verified labels, frozen splits and at least **180 balanced examples**: per language and class, 20 training, 5 validation and 5 test. Predictions, acceptance and escalation outcomes do not qualify as ground truth. No such verified dataset was supplied, so no verified candidate was promoted.

```powershell
& .\.venv\Scripts\python.exe -m priority_ai.learning import .\.priority_models\verified-examples.jsonl --dataset .\.priority_models\verified-dataset.jsonl
& .\.venv\Scripts\python.exe -m priority_ai.learning train --dataset .\.priority_models\verified-dataset.jsonl --version verified-v1
& .\.venv\Scripts\python.exe -m priority_ai.learning evaluate --dataset .\.priority_models\verified-dataset.jsonl --version verified-v1
# Only after reviewing evaluation and false negatives:
& .\.venv\Scripts\python.exe -m priority_ai.learning promote --version verified-v1
# Roll back to the bundled model:
& .\.venv\Scripts\python.exe -m priority_ai.learning rollback --version base
```

Restart backend processes after promotion/rollback. The importer documents/validates its JSONL schema in `priority_ai/learning.py`; every row needs `text`, `label` (`URGENT`/`STANDARD`), `language` (`en`/`ur`/`roman_ur`), `split`, true `independently_verified`/`anonymized`, opaque `verifier`, and permitted `source`. Manually remove names and identifying narrative; automatic anonymization alone is insufficient. Use private ignored storage outside source control for real datasets and candidate artifacts. Do not mislabel the supplied synthetic examples as independently verified.

Authorized backend-only correction, with current password prompted securely:

```powershell
& .\.venv\Scripts\python.exe -m priority_ai.review --reviewer 'admin@example.com' list
& .\.venv\Scripts\python.exe -m priority_ai.review --reviewer 'admin@example.com' set 123 urgent --reason 'Independent review confirmed an immediate safety concern'
```

Use `normal` for a justified normal correction. Existing HOD scope and Admin permissions are enforced. Corrections to accepted, still-unanswered un-escalated cases adjust the deadline from original acceptance; the worker handles overdue changes. Closed cases remain closed and existing escalation is never undone.

## Verification and deployment

Automated checks cover controlled classification/submission, unavailable-model fallback, real lightweight predictions, original AI/audit preservation, reviewer authorization, both legacy/normal deadline boundaries, immediate single/bulk acceptance, missing-recipient retry, rejection/resolution/answered exclusions, recipient scope, persisted WebSocket updates/reconnect, and concurrent escalation/outbox duplicate prevention. Brevo failure paths and existing Student/staff recovery tests use mocked delivery. Browser DOM tests cover mouse/touch launcher movement on all roles, persistence, bounds and drag-versus-click handling. Production build and scoped ESLint pass.

The routine-complaint fix includes real-classifier authenticated submission/acceptance tests for attendance, projector, timetable, live wires and gas leak, across all four concern forms and in disposable PostgreSQL. Standard cases remain un-escalated until exactly 24 hours; urgent cases escalate immediately. Existing reminder, restart, ownership, history and duplicate-prevention tests remain. See the linked regression report for the latest check results. Three classification guides were refreshed in the local Ollama/Chroma index (23 guides total). Email delivery is mocked in workflow tests.

The final full frontend run has **54 passing and four failing tests** in the pre-existing edited guided complaint form (submission transition, shared viewport panel, word counter and concern picker). Those unrelated edits were preserved. New timestamp rendering and launcher tests pass, including mouse/touch drag/remount/bounds across Dashboard, My Complaints, complaint details, Updates, Account, Edit Profile and File a Complaint. All Ask UniVoice, inbox, account and recovery tests pass. Production build and scoped lint pass. Live deployed multi-worker behavior, touch behavior on physical devices, actual Brevo receipt and real-world model accuracy still need operator verification.

For manual portal checks, use synthetic accounts on a test database and keep real email delivery disabled unless approved. Submit the three projector narratives through Student → File a Complaint. In Admin, open and acknowledge each, then accept. Use a synthetic gas-leak or exposed-live-wire example to verify immediate escalation. All equipment-only projector examples should remain normal and scheduled for 24 hours. Use the disposable PostgreSQL command above to advance the clock to just before/at four hours and 24 hours for portal escalation, and seven days for independent inactivity reminders, rather than changing real complaint timestamps. Open another HOD account to confirm access denial. Drag Ask UniVoice on each Student screen with mouse/touch, refresh, then click or press Enter to confirm normal activation. Ask about escalation and reminders in English/Roman Urdu; only the signed-in role's guides should appear.

Railway: reuse the existing backend web/worker services and `backend/railway.worker.json`. Root directory is `backend`; web start is `python deploy.py web`, worker start is `python deploy.py worker`. Configure the same PostgreSQL URL, designated recipient and email/public URL settings for both. Set `UNIVOICE_RUN_ESCALATION_WORKER=false` on web when using the dedicated worker. Keep the worker continuously running with restarts; do not depend on a browser or a once-daily cron. Preserve existing pre-deploy migrations and production approval process. The default lightweight backend avoids installing the optional transformer stack. If using Ollama/RAG in deployment, configure a reachable private Ollama service; otherwise built-in guide fallback remains available. Local Chroma/candidate directories require persistent storage if used on an ephemeral deployment filesystem.

The correction modified backend `priority.py`, `priority_ai/review.py`, `guided.py`, `email_templates.py`, `.env.example`, `assistant/guides.json`, `railway.json`, `railway.worker.json`, and `staff/{workflow.py,escalation.py,models.py,setup.py,presentation.py,admin_inbox.py,email_worker.py,migrate_deadlines.py}`. New backend files are `staff/reminders.py`, `staff/migrate_reminders.py` and `tests/test_reminders.py`. Existing escalation, priority, assistant and PostgreSQL test fixtures were updated for the corrected policy. Frontend changes are `components/staff/{AdminInbox.jsx,HodInbox.jsx,AdminNotificationMenu.jsx}`, `pages/ComplaintDetails.jsx` and `tests/studentFlows.test.mjs`. This guide replaces the earlier timing instructions. The classifier artifact, training workflow, authentication, routing, UET styles and shared draggable component were reused without redesign.
