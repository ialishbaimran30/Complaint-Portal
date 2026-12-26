# Routine complaint urgency regression fix

## Confirmed cause

This was a backend policy defect, not a Brevo or department-routing failure.

1. `priority_ai/lightweight.py::predict` selected urgent whenever the score was uncertain (`0.35–0.65`), or whenever human review was required. It combined **review needed** with **urgent** using `or`. A direct probe of the old real model produced urgent scores of **0.4649** for the reported attendance text, **0.3978** for the timetable text and **0.5023** for the broken projector. All became HIGH/urgent/pending. The first two were even below the old 0.5 model decision threshold.
2. `priority.py::escalation_hours` treated every pending, unavailable or never-classified result as the four-hour urgent route, ignoring a normal prediction when review was pending. `staff/workflow.py::screen_complaint` correctly escalated the urgent route immediately, but that route was wrong.
3. Both the ORM and PostgreSQL default for `complaint_priorities.escalation_route` were `urgent`. The configured local database confirmed that default, nine never-classified rows carrying it, and four pending HIGH rows. None of the non-secret priority settings was overridden in the local environment; no promoted candidate was active. The bundled v1 classifier was selected.
4. The small synthetic training corpus had weak coverage of routine attendance, timetables and everyday equipment issues. The submission path also sent application-generated question labels to the model as part of the formatted description. Category text was not explicitly a priority mapping, but a hazard word in a question could contaminate context.

No exact attendance-text record was found in this local database. The reported sentence was nevertheless reproduced directly with the actual old classifier. The fix was then verified through the actual submission and acceptance endpoints, including PostgreSQL.

## Correction

- Review status is now independent of urgency. Requiring review, uncertainty, unavailable inference, timeout or a busy model no longer makes a routine complaint urgent.
- The bundled local character TF-IDF/logistic model is now `univoice-char-logreg-synthetic-v3`; its serving decisions carry `routing-v4`. A model-only urgent decision requires an uncalibrated urgent score of at least **0.65**. Affirmative emergency context can preserve urgency even below that threshold. Scores in the review band still request internal review without inventing urgency.
- Context guards preserve safety/harassment/medical/hazard signals and handle bounded negation. Ordinary attendance, timetable and projector defects do not themselves provide such signals. The older immediate-equipment-request shortcut was removed: even an explicit urgent projector request stays normal without genuine emergency context. A keyword appearing inside another word is insufficient.
- Unavailable-model results retain a missing AI level/score and a pending review flag. Affirmative emergency text keeps an urgent fallback; routine/unspecified text uses the standard route. A missing result is never stored as a successful LOW prediction.
- Guided submission classifies the derived subject and **student answer values**, excluding generated question labels and the removed client urgency field. Stored descriptions, questions and answers remain intact.
- Routing honors current server decisions and authorized overrides. For older records, a pending/default route alone is not proof of urgency. Previously confident positive HIGH/CRITICAL decisions remain supported. Low-confidence legacy pending decisions require positive evidence rather than automatic immediate escalation.
- The ORM default is now `standard`; the existing rerunnable compatibility migration sets the PostgreSQL default to `standard`. This default change does not overwrite existing predictions, scores, acceptance timestamps or case history.
- Candidate training/evaluation uses the same versioned serving decision policy. An old evaluation report cannot be used for a new promotion without re-evaluation. No private data was added to training and no verified candidate was promoted.
- Startup logs identify the ready model version and process without logging complaint text or credentials. Restart the API and every worker to replace cached v1 instances.

Portal escalation remains **24 hours from Admin acceptance for standard cases**, **immediate for urgent acceptance**, with the existing **four-hour safeguard** for pending urgent cases. Opening/acknowledging does not start the timer. Existing manual escalation, role checks, recipient routing, history and Admin/HOD bells remain in place. Duplicate prevention is unchanged.

Seven-day inactivity email reminders are unchanged: both priorities use the same deadline from the latest meaningful progress event; progress resets it, resolution excludes delivery, and classification/review flags do not reset it. Brevo delivery was mocked in tests; no real mail was sent.

## Actual submission and acceptance results

These results came from authenticated Student submission and Admin open → acknowledge → accept using the real bundled classifier and a disposable PostgreSQL database. **No model output or stored priority was mocked.** Scores below are uncalibrated selected-class scores, not calibrated real-world probabilities.

| Submitted text | Result | Selected-class score | Acceptance outcome |
| --- | --- | ---: | --- |
| No one marked my attendance today | Normal / MEDIUM | 0.8444 | Scheduled at acceptance +24h; no immediate escalation |
| The classroom projector is not working | Normal / MEDIUM | 0.7866 | Scheduled at acceptance +24h; no immediate escalation |
| My timetable has not been updated | Normal / MEDIUM | 0.7871 | Scheduled at acceptance +24h; no immediate escalation |
| Exposed live electrical wires are endangering students | Urgent / HIGH | 0.7748 | Immediately escalated |
| There is a dangerous gas leak in the laboratory | Urgent / HIGH | 0.5109 | Immediately escalated by affirmative hazard context |

The same five cases passed across **all four guided concern forms** (20 authenticated submissions) in the isolated endpoint regression suite. Form-specific additional answers can slightly change scores, without changing these outcomes. All three standard cases stayed un-escalated at acceptance, +4h and one microsecond before +24h, including manual attempts returning 409. They escalated once at exactly +24h. Urgent cases generated one escalation and one intended-HOD alert; unrelated HOD access was denied. Mixed normal/urgent bulk acceptance was also tested with the real model.

Additional checks cover unavailable inference, review-only flags, generated hazard prompts, legacy urgent defaults, model-score boundaries, negated hazards, authorized corrections, retained history, and the independent reminder clock. Existing four-hour safeguard and restart/concurrency tests remain in the regression suite.

Final verification: **143 backend tests passed**. The separate PostgreSQL integration script also passed, including all five real-model submission/acceptance cases, migration reruns, exact deadlines, role-scoped notifications, independent reminders and concurrent duplicate prevention; its temporary database was removed. No frontend code was changed, so frontend checks were not rerun for this backend correction.

## Training and evaluation limits

Added **68 synthetic training examples**, including routine attendance/schedules/equipment/admin concerns and contrasting emergencies in English, Urdu and Roman Urdu. The user's five exact regression examples are not in the training corpus.

The dataset now contains 196 synthetic examples: 156 training, 16 validation and 24 test. Training: English 76 (29 urgent/47 standard), Urdu 40 (18/22), Roman Urdu 40 (18/22). Texts and splits were retained. Seven training labels and one test label were explicitly revised from URGENT to STANDARD because the former policy treated academic/equipment disruption as urgent. Each changed row retains original_label and a policy_revision explanation. The revised test example is "Urgent need of projector"; it has no emergency context. Validation labels are unchanged. There are no private complaints or independently verified production labels in this dataset.

The reused synthetic validation and test sets each scored 100% for the complete model-plus-policy decision. Test matrix, rows actual Standard/Urgent and columns predicted Standard/Urgent: `[[13,0],[0,11]]`. Per-class precision, recall and F1 are 1.0 with support 13 standard and 11 urgent. Language test support is only 12 English, 6 Urdu and 6 Roman Urdu. The full report is `backend/priority_ai/lightweight_evaluation.json`.

These are small, previously exercised synthetic evaluation sets, not an independent production benchmark. They cannot establish 100% real-world accuracy. Indirect threats, unseen spelling, mixed language, past-versus-current emergencies and complicated negation still require independently verified data and human review. The five user-provided cases are functional regression checks, not a broad accuracy estimate. The one explicitly relabeled test case means these policy-version metrics should not be presented as directly comparable to the older urgency definition.

## Existing records: inspection and safe correction

A PostgreSQL **READ ONLY** inspection of the configured local database found 13 review candidates: nine never-classified rows and four pending HIGH rows. The new model suggested 10 standard and 3 urgent; **11 candidates were already escalated**. These suggestions are not ground truth and were not applied. No account, complaint, priority, acceptance, recipient, alert or historical event was changed.

Use the existing authorized backend review workflow after independently checking each complaint. It now lists both pending and never-classified cases:

```powershell
# From backend; replace with your staff login email. Current password is prompted.
& .\.venv\Scripts\python.exe -m priority_ai.review --reviewer 'admin@example.com' list
# Only after human verification; replace 123 with the actual complaint ID:
& .\.venv\Scripts\python.exe -m priority_ai.review --reviewer 'admin@example.com' set 123 normal --reason 'Independent review confirmed a routine attendance correction with no emergency context'
```

This appends an audit entry and sets an effective override while preserving the original AI result. For accepted, still-unanswered un-escalated cases, it recalculates the pending deadline from the **original acceptance time**. For already-escalated cases it **does not undo escalation, retract delivered alerts/emails, change the recorded recipient or rewrite escalation/acceptance timestamps**. The new regression suite explicitly verifies this and confirms that the reminder activity clock does not change. Previous history must remain factual even when an old classification was wrong.

## Local setup and no-wait verification

No new dependency or database column is required. The existing data-preserving migration command synchronizes the PostgreSQL default. It was verified in disposable local databases, not applied to the configured application or production database:

```powershell
Set-Location backend
# Confirm this points to your approved local development database first:
& .\.venv\Scripts\python.exe -m staff.setup migrate

# Confirm the bundled model version (no paid API/download needed):
& .\.venv\Scripts\python.exe -m priority_ai.classifier

# Real classifier + authenticated submission/acceptance + controlled clocks:
& .\.venv\Scripts\python.exe -m unittest discover -s tests -p test_urgency_regression.py
& .\.venv\Scripts\python.exe -m unittest discover -s tests -p test_priority_lightweight.py
& .\.venv\Scripts\python.exe -m unittest discover -s tests -p test_reminders.py
& .\.venv\Scripts\python.exe -m unittest discover -s tests

# Requires local PostgreSQL CREATEDB; creates/removes only its disposable DB:
& .\.venv\Scripts\python.exe tests/verify_postgres_admin_migration.py
```

The tests use controllable clocks, so there is no 4-hour, 24-hour or 7-day wait. Email delivery is mocked. The PostgreSQL script also verifies the upgraded schema, one-time notification outbox, independent seven-day reminders, concurrency and role-scoped WebSockets.

Restart existing API and worker processes after updating files. For a separate worker:

```powershell
# API terminal, from backend
$env:UNIVOICE_RUN_ESCALATION_WORKER='false'
& .\.venv\Scripts\python.exe deploy.py web

# Separate worker terminal, also from backend
& .\.venv\Scripts\python.exe deploy.py worker
```

If using the API's existing embedded worker, leave `UNIVOICE_RUN_ESCALATION_WORKER=true` and restart the API. Keep existing Brevo and email-enable settings; do not enable or send real test mail as part of these tests. On Railway, deploy the updated files through the approved process, retain the existing migration pre-deploy command, and restart/redeploy both web and worker services. Production was not modified.

Optional reproducible synthetic training command: `& .\.venv\Scripts\python.exe -m priority_ai.lightweight train`. Re-evaluate existing supervised candidates under the current policy before explicit promotion. Do not train on model predictions or escalation outcomes as ground truth.

## Files

- Backend logic: `priority.py`, `priority_ai/{classifier.py,context.py,lightweight.py,learning.py,models.py,review.py}`, `guided.py`, `main.py`, `staff/migrate_escalation_compat.py`.
- Synthetic artifacts: `priority_ai/{urgency_examples.json,lightweight_model.json,lightweight_evaluation.json}`.
- Ask UniVoice: `assistant/guides.json`; the local curated index was refreshed (three updated guides, 23 total).
- New real-flow tests: `tests/test_urgency_regression.py`.
- Updated regression fixtures/tests: `tests/{test_priority_lightweight.py,test_priority_ai.py,test_admin_workflow.py,test_escalation_email.py,test_reminders.py,verify_postgres_admin_migration.py}`.
- Documentation: this report and `BACKGROUND_AI_ASK_UPDATES.md`.

No frontend component, UET style, authentication rule, complaint record, private upload, `.env`, sender credential or email-reminder implementation was changed.
