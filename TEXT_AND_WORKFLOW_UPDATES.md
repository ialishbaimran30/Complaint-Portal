# Assignment-free escalation and complaint text handling

Latest HOD workflow: [HOD_PORTAL_UPDATES.md](HOD_PORTAL_UPDATES.md) supersedes the
remarks/review form described below with two direct HOD actions and adds live
HOD read state, shared typography and scrolling for both guided steps.

The active Admin detail workflow is Open -> Acknowledge -> Accept -> Escalate,
with Reject as the alternative to Accept. Neither Admin action endpoint accepts
new `assign` actions, and action metadata/the UI no longer offer the department
button, selector or assignment form. Existing assignments, assignment audit
labels and historical student updates remain intact. Legacy assigned complaints
retain their status controls. The scheduler and manual escalation still route
to the saved assigned department when one exists, otherwise the complaint's
original department, using the existing matching HOD account. New complaints
need no Admin department choice. Urgent complaints use acceptance + 5 hours and
Standard complaints acceptance + 24 hours. Existing eligibility, exclusion,
row locking and notification retry protections are unchanged.

The Admin arrival banner and Show new complaints button are gone. The existing
authenticated WebSocket continues to refresh the list, counts, unread badge
and bell entries. Menu opening and checkbox selection do not mark complaints
read; opening their details does. New rows can still be highlighted in the list.

## Compact previews and complete details

CompactText now handles Student Dashboard updates/resolution cards, My Complaints,
update history, Student/Admin notification menus and Admin/HOD table titles.
It uses character-bounded previews plus CSS ellipsis/line clamping, detects actual
container overflow with ResizeObserver/window resize, and supplies an explicit
“… more” detail link when shortened. Student return-page state and staff list
context are preserved. Full detail text is never truncated. Shared UET styles
wrap long unbroken strings and constrain grid/flex children within their cards.

The shared rejection popup shows the tracking ID once per complaint and a bounded
preview. Its “… more” link closes the popup and opens that complaint's full
details; on the current detail page it focuses/scrolls to the description.
It cannot submit a rejection. Existing cancel, pending and failed-request handling
remain unchanged.

## New-input word limits

Each free-text input accepts at most 255 whitespace-separated words. Guided
written answers (including Tell us what happened), rejection reasons, Admin
notes and HOD notes are validated by the backend before recording changes.
Written answers are checked independently; the stored generated Q&A description
may also contain the question labels and other individually validated answers.
The generated complaint subject still uses its existing 100-character limit;
database-backed titles remain within their stricter existing character limits.
Short written answers retain 200 characters, longer answers 5,000 characters,
and staff notes/rejection reasons 3,000 characters. Email, phone, profile and
other format/character limits are unchanged; these shorter caps are already
stricter than 255 words.

WordLimitedTextarea shows a live word counter and clear validation message,
preserves entered text, and blocks invalid form submission. Rejection confirmation
is disabled above 255 words as well as for a blank reason. Python/JavaScript
counting agrees for ordinary and Unicode whitespace. Backend failures return
HTTP 422 with a field-specific limit/count message. The cap only validates new
input: existing long complaints, answers, rejection reasons and staff history
are not trimmed, migrated or revalidated when read or processed.

## Verification

Passed: **31 backend tests**, **35 frontend/helper tests**, production build,
changed-component ESLint and the separate PostgreSQL integration check.

- Acceptance/escalation without assignment, correct HOD visibility, denied new
  assignment requests, exact urgent 5-hour/standard 24-hour boundaries and retry safety.
- Authenticated live snapshots, reconnect reconciliation, bell unread behavior
  and removed banner, with incoming rows still visible on the current tab.
- Rejection preview navigation from inbox/details without a POST action,
  one tracking ID, cancel, failed-request reason retention and confirmation.
- 255 words accepted, 256 rejected for description, rejection and staff inputs;
  batch rejection validates before changing any selected complaint. Existing
  stricter character limits and long legacy record visibility are preserved.
- Long unbroken title/description rendering in Student/Admin/HOD compact and
  full views, bell menu previews, resize-triggered “… more” and preserved navigation.

Commands from the relevant folder:

```powershell
# frontend
npm.cmd test
npm.cmd run build
# backend: isolated SQLite and temporary uploads, no .env loading
& .\.venv\Scripts\python.exe -m unittest discover -s tests -p 'test_*.py'
# backend: separate disposable local PostgreSQL database; requires CREATEDB
& .\.venv\Scripts\python.exe tests/verify_postgres_admin_migration.py
```

The PostgreSQL check verifies the authenticated inbox/WebSocket, old-schema
migration reruns and concurrent scheduler/manual escalation with one event and
one HOD notification, then removes only its generated test database. Existing
local records, .env and private uploads were not modified. No new migration or
scheduler setup is required by this change; restart the backend to load the
new action schema and validation. The previously documented escalation task
must still be running for automatic sweeps. Frontend checks use jsdom and CSS
assertions; real-browser desktop/mobile visual inspection was not performed.

## Files changed

- backend/text_limits.py (new)
- backend/guided.py
- backend/staff/presentation.py
- backend/staff/routes.py
- backend/staff/admin_inbox.py
- backend/tests/test_admin_workflow.py
- backend/tests/test_student_portal.py
- frontend/src/components/CompactText.jsx (new)
- frontend/src/components/WordLimitedTextarea.jsx (new)
- frontend/src/components/StudentNotificationMenu.jsx
- frontend/src/components/staff/AdminInbox.jsx
- frontend/src/components/staff/AdminNotificationMenu.jsx
- frontend/src/components/staff/RejectionDialog.jsx
- frontend/src/components/staff/HodInbox.jsx
- frontend/src/pages/Dashboard.jsx
- frontend/src/pages/UpdateHistory.jsx
- frontend/src/pages/MyComplaints.jsx
- frontend/src/pages/GuidedComplaint.jsx
- frontend/src/services/textLimits.js (new)
- frontend/src/uetTheme.css
- frontend/tests/studentFlows.test.mjs
- frontend/tests/textLimits.test.mjs (new)
- PORTAL_INTERFACE_UPDATES.md
- TEXT_AND_WORKFLOW_UPDATES.md (this report)
