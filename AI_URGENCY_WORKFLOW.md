# Internal urgency and acceptance-based escalation

This document supersedes the immediate critical alerts and 5-hour routing described in older setup notes. No priority control, label, score, model reason or audit is exposed to Student, Admin or HOD portals. Complaint workflow statuses and normal updates remain visible. Existing AI results, keyword flags and priority audit rows are preserved in PostgreSQL.

## Local setup (Windows PowerShell, Python 3.10)

From the project root:

```powershell
Set-Location .\backend
& .\.venv\Scripts\python.exe -m pip install "torch==2.14.1" --index-url https://download.pytorch.org/whl/cpu
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt
& .\.venv\Scripts\python.exe -m priority_ai.classifier
& .\.venv\Scripts\python.exe -m staff.setup migrate
& .\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000
```

In another PowerShell window, from `frontend`:

```powershell
npm.cmd install
npm.cmd run dev
```

New ML dependencies are CPU PyTorch 2.14.1, Transformers 4.46.3, SentencePiece 0.2.3, safetensors 0.8.0 and scikit-learn 1.7.2. These versions imported in the project's Python 3.10 environment. Model download was actually completed. Runtime uses the local Hugging Face cache and will not download on a complaint request. Missing cache/dependencies do not prevent saving a complaint. Each backend process loads the model once; CPU inference runs in one bounded worker with two CPU threads by default, off the async event loop. Timeouts retain the worker slot until inference really finishes, preventing an unbounded inference queue.

The model is `MoritzLaurer/multilingual-MiniLMv2-L6-mnli-xnli`, immutable revision `0a71e92a985b6e1ad1828cf67ce9c459639c1dca`. Only safetensors weights are loaded and remote Python code is disabled. The policy version is `context-v2`. `.env.example` contains optional settings; actual `.env` files were not changed.

## Routing and timing

- Opening a case marks it read; acknowledgement does not start a clock. Single and bulk acceptance both call the same screened acceptance service.
- Successful acceptance saves `staff_cases.accepted_at` and `escalation_due_at` in the same transaction. The deadline is acceptance plus four hours for the urgent route or 24 hours for the shared medium/low route.
- A verified historical override maps HIGH/CRITICAL/URGENT to four hours and MEDIUM/LOW to 24 hours. Otherwise a determined internal route is used. Missing, uncertain, failed, oversized, busy or timed-out inference always records a review flag and uses four hours. A legacy keyword flag alone is no longer a routing decision. Historical values are not rewritten.
- No AI classification sends an immediate HOD alert. HOD visibility/notification is granted through the existing authorized routing when an eligible case actually escalates. Previous critical alert records remain stored but are excluded from portal notification/history responses and no longer grant early HOD access.
- Rejected, resolved and already escalated cases are skipped. Missing original acceptance evidence never gets a fabricated timestamp. Missing department HOD configuration is logged and retried; it cannot authorize another department.
- Manual and automatic escalation share the persisted deadline and eligibility check. Complaint row locks and the existing escalation timestamp make concurrent attempts idempotent: one escalation event and one alert for each authorized recipient.
- Promotion of a new classifier affects future submissions. Existing accepted deadlines are frozen. The one-time migration recalculates still-open legacy deadlines from their original acceptance time; rerunning does not reset them or erase audit history.

The FastAPI lifespan starts the deadline worker automatically. It catches up overdue cases immediately on startup, rechecks newly accepted work at most one second apart, and sleeps to the exact nearest future deadline when it is less than one second away. This avoids a minute-sized polling delay. Process downtime, PostgreSQL outages, missing HOD routing, database contention and OS scheduling can still delay delivery; this is not a hard real-time guarantee. Keep either the backend or standalone worker running.

Standalone worker, from `backend` (safe alongside API workers):

```powershell
& .\.venv\Scripts\python.exe -m staff.escalation --worker
```

Optional Windows Task Scheduler integration:

```powershell
& .\staff\register_escalation_task.ps1
Start-ScheduledTask -TaskName 'UniVoice accepted complaint escalation'
```

The script starts a continuous hidden worker, prevents overlapping task instances, retries a failed process and removes the old one-minute processing cadence. Its minute trigger is process supervision, not the deadline check interval. It runs under the registering user's Windows task context; ensure that account can access the venv and PostgreSQL. The existing one-shot `python -m staff.escalation` command still runs one escalation/email sweep. The continuous deadline worker delivers persisted inbox/WebSocket notifications; existing email sending can be run separately and never blocks the deadline loop.

## Contextual inference and limits

The title and description are combined. The base NLI compares four full label descriptions for LOW, MEDIUM, HIGH and CRITICAL. Overlapping 320-token chunks (stride 256, total budget 2048 tokens) avoid silently losing the end of a complaint. The maximum entailment logit per label across chunks is normalized with a four-label softmax. This is an **uncalibrated model score**, not a probability of actual danger. Scores below 0.55 or a top-two margin below 0.10 are uncertain. HIGH/CRITICAL predictions take the four-hour route.

After successful model inference, narrow multilingual context guards handle equipment requests: explicit planned maintenance/future scheduling or negated urgency is standard when there is no recognized safety/disruption cue; an immediate-need construction without negation/future planning is urgent. A lone occurrence of “urgent” does not select a route. These are documented hybrid rules, not evidence that the underlying NLI model learned projector semantics. Unknown spelling/context retains the model result or conservative uncertainty fallback. Missing model inference cannot be overridden by these guards.

Required English checks, all passed with the real pinned model plus context policy:

| Text | Internal route | Deadline after acceptance |
|---|---|---|
| Urgent need of projector | Urgent | 4 hours |
| The projector needs routine maintenance next month | Standard | 24 hours |
| This is not urgent; please check the projector next week | Standard | 24 hours |

Urdu and Roman Urdu equivalents are tested separately. Informal spellings, transliteration, code switching, negation and implicit disruption remain limitations. Do not interpret the specification examples as proof of broad model accuracy.

## Evaluation actually run

```powershell
& .\.venv\Scripts\python.exe -m priority_ai.evaluate_routes
```

See `backend/priority_ai/ROUTE_EVALUATION.md` and `route_evaluation_results.json`: 57 synthetic examples, 19/language, 27 urgent and 30 standard. Nine projector specification cases are reported separately from the 48 frozen synthetic examples. No student records were used for evaluation or training.

| Language | Urgent recall | Standard recall | Macro F1 |
|---|---:|---:|---:|
| Overall | 0.963 | 0.200 | 0.500 |
| English | 1.000 | 0.200 | 0.513 |
| Urdu | 0.889 | 0.200 | 0.474 |
| Roman Urdu | 1.000 | 0.200 | 0.513 |

Overall confusion matrix (actual rows/predicted columns, STANDARD then URGENT): `[[6, 24], [1, 26]]`. The missed urgent Urdu case describes all laboratory computers failing and practical classes stopping for two days. The conservative fallback catches most other urgent misses by the base model but causes many false urgent classifications. Small synthetic samples do not establish operational accuracy, especially for Roman Urdu. The original four-class baseline and its low scores remain in `EVALUATION.md` as historical evidence; the current route evaluation is the applicable report.

## Backend-only verified learning workflow

Nothing trains during submission. Neither a prediction, Admin acceptance nor an escalation outcome is ground truth. No independently verified operational dataset was available, so no production candidate was trained or promoted. The base model remains active.

Optional draft collection for an authorized local operator, from `backend`:

```powershell
& .\.venv\Scripts\python.exe -m priority_ai.learning collect --complaint-id 123 --output .priority_training\draft.jsonl
```

This reads only the complaint title/description and the latest audited priority label as a **proposal**, never audit notes, student profiles, attachments or reviewer identities. Email, phone, student/tracking ID patterns are scrubbed automatically. Names, contextual identifying details and private information embedded in free text require manual removal. Drafts are marked unverified and not anonymized; import rejects them until an independent human has checked both. Do not commit drafts; generated training and registry directories are ignored by Git.

An imported JSONL row must contain only these fields:

```json
{"text":"An anonymized, independently assessed complaint example", "label":"URGENT", "language":"en", "split":"train", "independently_verified":true, "anonymized":true, "verifier":"reviewer_alias", "source":"independent_human"}
```

Labels: `URGENT` / `STANDARD`; languages: `en`, `ur`, `roman_ur`; splits: `train`, `validation`, `test`; source: `independent_human` or `independently_verified_audit`. Use opaque verifier aliases, not real identities. Import checks allowed fields, attestations, identifiers, conflicting labels and duplicate text across splits; it keeps an append-only import audit. These checks cannot establish that a human truly verified a label or detect every person's name: that responsibility remains with the authorized independent reviewer. Split related/paraphrased cases together offline to prevent leakage.

```powershell
& .\.venv\Scripts\python.exe -m priority_ai.learning import .priority_training\reviewed.jsonl --dataset .priority_training\verified.jsonl
& .\.venv\Scripts\python.exe -m priority_ai.learning train --dataset .priority_training\verified.jsonl --version urgency_v1
& .\.venv\Scripts\python.exe -m priority_ai.learning evaluate --dataset .priority_training\verified.jsonl --version urgency_v1
```

Training requires at least 20 train, 5 validation and 5 test examples for each class in each language: **180 independently verified examples minimum**. A shortage aborts without changing the serving model. The local supervised calibration layer is balanced character 3–5-gram TF-IDF logistic regression, stored as safe JSON coefficients rather than pickle. The fixed conservative urgent threshold is 0.3; intermediate scores retain the review flag. Validation and test each report urgent recall, standard recall, macro F1, confusion matrix and all urgent false negatives, overall and separately per language. Promotion requires urgent recall >=0.95, standard recall >=0.75 and macro F1 >=0.85 in every group. No test-set threshold tuning occurs. More verified independent data is needed before trusting those gates statistically.

Versions are immutable and training is rerunnable with the same data digest. A candidate never activates automatically. Explicit promotion and rollback:

```powershell
& .\.venv\Scripts\python.exe -m priority_ai.learning promote --version urgency_v1
# Restart each backend/worker process after promotion.
& .\.venv\Scripts\python.exe -m priority_ai.learning rollback --version base
# Or rollback --version <previously-promoted-version>; restart backend processes.
```

Registry changes are atomic and append an activation history. Candidate failures, missing artifacts and unavailable base-model inference keep complaint submission working through the conservative route. The calibration layer does not alter workflow status or create portal review controls.

## Checks and files

```powershell
# From backend; SQLite tests use synthetic data and temporary upload directories.
& .\.venv\Scripts\python.exe -m unittest discover -s tests -p "test_*.py" -q
# Uses local PostgreSQL credentials, creates/drops only a uniquely named test DB.
& .\.venv\Scripts\python.exe tests\verify_postgres_admin_migration.py
# From frontend:
npm.cmd test
npm.cmd run build
npm.cmd run lint
```

Migration is `staff.setup migrate`, integrating `priority_ai/migrate.py` and `staff/migrate_deadlines.py`. It creates internal tables where absent, adds `complaint_priorities.escalation_route`, adds indexed nullable `staff_cases.escalation_due_at`, and records the one-time backfill marker. No records, original AI results, overrides, audit entries or historical escalation events are deleted. No application database was migrated in this task: verification uses disposable local PostgreSQL databases only. Run the migration on your intended local database before starting the updated app. `.env` files and private uploads are untouched.

Backend changes: `priority.py`, `priority_ai/{classifier,context,models,migrate,learning,evaluate_routes}.py`, synthetic evaluation data/reports, `complaints.py`, `guided.py`, `main.py`, `staff/{models,workflow,routes,admin_inbox,hod_inbox,escalation,setup,migrate_priority,migrate_deadlines}.py`, `staff/register_escalation_task.ps1`, `assistant/{routes,ollama}.py`, `assistant/guides.json`, `.env.example`, `requirements.txt`, and regression tests. The temporary portal priority review endpoint and immediate-alert service were removed.

Frontend changes: `pages/{Dashboard,MyComplaints,ComplaintDetails}.jsx`, `components/staff/{AdminInbox,HodInbox,AdminNotificationMenu}.jsx`, `uetTheme.css`, `typography.css`, and `tests/studentFlows.test.mjs`. The temporary shared `Priority.jsx` component was removed. `.gitignore` excludes generated training/model artifacts. `seed_guided.py` removes the old urgency question for fresh setups; existing seeded questions and historical answers are excluded by the active API without deleting stored data or requiring reseeding.

Completed checks: 55 backend tests passed, 43 frontend tests passed, production Vite build passed, and the real multilingual route evaluation completed. PostgreSQL verification covers pre-AI and AI-era upgrades, reruns, original classifications/override audits, role-scoped inbox/WebSocket access, acceptance time, both deadline boundaries and concurrent idempotence. Full-project ESLint still reports four existing errors in unused legacy `components/staff/ComplaintDetails.jsx`, `ComplaintList.jsx` and `staffData.jsx`; the active modified portal components are checked separately. Supervised training/evaluation machinery was exercised only with temporary synthetic fixtures; no production candidate was activated.

For a portal walkthrough, submit each projector example as a Student, then use Admin Open → Acknowledge → Accept. Normal status updates remain visible, but priority must not appear anywhere. The exact internal deadline is verified through backend tests/database inspection, not a portal urgency label. Use the isolated boundary tests rather than changing your computer clock or editing real records to simulate four/24 hours. Open the correct HOD inbox after eligibility: its WebSocket should show one unread escalation, with read state changing only when full details are opened. Independently test rejected/resolved cases remain excluded. Full real-browser cross-device checks and a real four/24-hour wall-clock soak are still manual checks.
