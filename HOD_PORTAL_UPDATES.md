# HOD live inbox, actions and shared typography

Active routes remain `/admin/*`, `/hod/*`, the Student routes inside StudentLayout,
and the shared AuthPage for Student/Admin/HOD authentication. Existing UET logo,
theme, SignOutButton, CompactText, notification menu and authenticated snapshot
stream are reused. No new runtime dependency is required.

## Typography and layout

Typography is now defined in one place: frontend/src/typography.css. Conflicting
size/weight/family/shorthand declarations were removed from App.css, Student,
staff, account and inline authentication styles. The shared scale is:

| Role | Size | Weight |
|---|---|---|
| H1 | responsive 1.6–2.2rem | 700 |
| H2 | 1.25rem | 600 |
| H3 | 1.125rem | 600 |
| H4 | 1rem | 600 |
| Body / input values | 1rem | 400 |
| Form labels / buttons | .9375rem | 600 |
| Table cells / headers | .9375rem | 400 / 600 |
| Supporting text | .875rem | 400 |

Equivalent portal/auth elements use the same font family, sizes and weights;
branding, numeric metrics and icon badges have their own named semantic roles.
Both inboxes share fixed table layout and explicit column allocations. Complaint
titles are constrained to the Complaint cell with ellipsis and an explicit
“… more” link, including unbroken strings. Dates, badges and action controls
can wrap within their allocated space rather than pushing other columns away.

Both guided submission steps now fill the remaining grid row below the actual
Student header/sidebar toggle, rather than assuming a header height. Share
Details scrolls inside the form panel for all categories. Questions, evidence,
validation feedback and submit controls remain inside that panel. Narrow or
short viewports use natural page scrolling to avoid clipping.

## HOD inbox and notification permissions

HOD uses the shared Admin header/table styles, accessible red icon-only sign-out,
and shared notification bell. The shared staff live hook opens
`/api/hod-inbox/live`; the existing stream validates the session, Origin and HOD
role before accepting, then rechecks access while loading committed snapshots.
Every query applies the signed-in HOD's saved department through staff_complaints.
The former department filter/column is removed and stale URL parameters are
discarded. API department query parameters cannot broaden access.

New visible cases appear unread in the inbox and bell. Neither fetching rows,
opening the menu nor receiving snapshots changes read state. Opening HOD details
updates that HOD's persistent read timestamp. A newer delivery alert makes the
case unread again. Each HOD has separate read state, including colleagues in the
same department. Reconnect snapshots reconcile missed cases and deduplicate IDs.
Historical StaffAlert records and case events remain unchanged. Read-only alert
endpoints also apply current department access.

Search is controlled and debounced 300ms, matching title or tracking ID. Aborted
older responses cannot replace newer results. All / Read / Unread filters and
pagination affect rows independently of badges. All Complaints, Needs Review,
Escalated and Resolved counts use the full accessible dataset across pages,
independent of search/read filters. Needs Review excludes closed/In Progress
and historically reviewed cases; Escalated counts still-open escalated cases.
Actual status changes refresh the snapshot, counts and visible list.

## Direct HOD workflow

Eligible open details offer exactly two workflow controls: Mark In Progress and
the red Resolve Complaint button. Mark In Progress becomes disabled once applied.
Resolution may be direct or follow In Progress. There is no remarks form, Record
Review action or separate Save/Update step. The shared action endpoint accepts
`in_progress` and `resolve` without notes or a prior reviewed_at timestamp.
Deprecated `review`/`action` requests are rejected. Existing review events and
reviewed_at values remain readable in the case history/progress.

The backend checks HOD role, current department access, acceptance eligibility,
allowed source status and terminal status while locking the complaint row.
Incoming escalated cases display Escalated without changing the initial
student-facing Submitted status. Mark In Progress/resolution record case events
and student-visible status updates. Resolved is terminal: no reopening, repeated
resolution or other workflow mutation is accepted. Concurrent resolution yields
one event and one resolved timestamp. The urgent 5-hour/standard 24-hour
escalation process remains unchanged.

## Migration and local setup

The additive migration creates `hod_complaint_reads` with a composite
`(hod_id, complaint_id)` primary key, cascading foreign keys and a non-null
`opened_at TIMESTAMP WITH TIME ZONE`. No old read history is invented: cases
begin unread until opened using the new HOD route. Existing complaints, staff,
notifications, accepted times and history are preserved.

From backend in PowerShell:

```powershell
& .\.venv\Scripts\python.exe -m staff.setup migrate
```

The canonical setup includes this migration. A targeted rerunnable alternative:

```powershell
& .\.venv\Scripts\python.exe -m staff.migrate_hod_inbox
```

Both were applied/verified on the owner's previously confirmed local test
database `localhost/complaint_portal` on December 18, 2026. Existing row counts
and content across 17 tables were verified unchanged. Read-only checks confirmed
the configured HOD list (one accessible unread case), live snapshot, startup and
/docs HTTP 200. No rerun is needed for that database. Restart the backend to
load the new routes/action schema. No .env/private upload was changed; the
existing escalation scheduler configuration was not changed.

## Checks

Passed: 36 isolated backend tests, 40 rendered frontend/helper tests, production
build and changed-component ESLint. Tests cover shared computed typography for
Student/Admin/HOD and all auth roles, bounded Admin columns/long-title links,
HOD reconnect deduplication, new arrivals/read persistence, department/role
permissions, search race handling, global tab counts independent of filters,
direct/terminal actions, student updates, history preservation, both escalation
deadlines, all guided categories and the shared form scroll rules.

The PostgreSQL integration check simulates the old schema without the HOD read
table, reruns migrations, authenticates both inbox WebSockets, persists HOD read
state across reconnects and races two direct resolutions (one success, one 409,
one resolution record). It also retains the existing concurrent escalation
checks and removes only its generated disposable database.

```powershell
# backend: SQLite isolation and temporary uploads; .env loading disabled
& .\.venv\Scripts\python.exe -m unittest discover -s tests -p 'test_*.py'
# backend: disposable local PostgreSQL DB, requires CREATEDB
& .\.venv\Scripts\python.exe tests/verify_postgres_admin_migration.py
# frontend
npm.cmd test
npm.cmd run build
```

Frontend verification uses jsdom/computed styles and CSS assertions; a manual
desktop/mobile browser visual inspection was not performed.

## Files changed

- backend/staff/models.py, hod_inbox.py, routes.py, presentation.py, setup.py
- backend/staff/migrate_hod_inbox.py (new)
- backend/tests/test_hod_workflow.py (new)
- backend/tests/test_admin_workflow.py, test_student_portal.py, verify_postgres_admin_migration.py
- frontend/src/App.jsx, App.css, typography.css, student.css, uetTheme.css
- frontend/src/components/AuthPage.jsx
- frontend/src/pages/accounts/Account.css
- frontend/src/components/staff/AdminInbox.jsx, AdminNotificationMenu.jsx, HodInbox.jsx
- frontend/src/components/staff/adminInbox.css, hodInbox.css
- frontend/src/services/useAdminLive.js
- frontend/src/services/useHodLive.js, useDebouncedSearch.js (new)
- frontend/tests/studentFlows.test.mjs
- TEXT_AND_WORKFLOW_UPDATES.md; HOD_PORTAL_UPDATES.md (this report)
