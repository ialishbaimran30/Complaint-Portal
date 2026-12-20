# Authentication and Admin/Student interface updates

Latest workflow/text changes: [TEXT_AND_WORKFLOW_UPDATES.md](TEXT_AND_WORKFLOW_UPDATES.md)
documents removal of manual assignment/the arrival banner, shared text previews,
safe detail wrapping, and the 255-word input cap.

The active components remain shared AuthPage, AdminInbox/ComplaintCase under
`/admin/*`, and GuidedComplaint at `/file-complaint` inside StudentLayout.

- AuthPage again displays the existing API-supplied welcome heading, supporting
  paragraph, and feature bullets. The local official UET logo remains centered
  above the copy in the shared Student/Admin/HOD side panel.
- Admin headers use an icon-only red Sign out button with an accessible label
  and native tooltip. Student sign-out styling/labels remain unchanged.
- AdminNotificationMenu uses the active authenticated Admin WebSocket snapshot.
  The existing hook serves both the list and header; details also establish one
  connection for their header. Snapshots now include title, tracking ID and
  creation time. The bell lists unread complaints and derives its count from
  their existing per-Admin read state. Opening the menu makes no read request;
  following a complaint link opens the existing detail endpoint that marks it
  read. Reconnect snapshots reconcile missed entries without duplicate rows.
- Department and Screening columns are removed from the Admin table. Their
  underlying data and department assignment workflow remain available in details.
  The Priority selector and backend inbox filtering behavior are removed.
  Stale priority query parameters are replaced out of the browser URL and omitted
  from list/detail requests and navigation context. Urgent classification,
  badges and 5-hour/24-hour escalation rules remain unchanged.
- Rejection popups show at most 180 characters per selected complaint's text.
  A shortened preview offers an explicit “… more” link. It closes the popup and
  navigates to that complaint's details/description anchor; when already there,
  it closes the popup, scrolls to and focuses the description section. Neither
  path sends a rejection or confirms the current reason. Existing confirmation,
  cancel, required-reason and error-retention behavior is preserved.
- Details use a generic Complaint details heading above tracking ID/status,
  rather than repeating a long complaint title there. Full narrative and Q&A
  remain in the details section. A distinct legacy subject is retained there.
- On desktop (width at least 901px and height at least 560px), the concern picker
  fills the remaining StudentLayout grid row after the actual header/toggle
  rows. The concern list scrolls internally and supports keyboard focus. Narrow
  or short viewports use natural document scrolling with no clipped options.

## Checks

Passed: 28 rendered frontend/helper tests, 27 isolated backend tests, production
build, and ESLint for changed components. Functional tests cover restored copy
on all four authentication URLs, icon sign-out, live bell/unread behavior,
priority URL/request cleanup, rejection “… more” from inbox and details without
POST actions, description focus, all four concern choices, and existing rejection
failure/cancel/confirm behavior. Backend tests validate WebSocket metadata,
role permissions/read behavior, ignored legacy priority filters and unchanged
urgent/standard escalation boundaries. The separate PostgreSQL integration check
verifies the authenticated inbox/WebSocket, persistent hiding, migrations and
concurrent escalation in a disposable local database.

```powershell
# frontend
npm.cmd test
npm.cmd run build
# backend (isolated test database and temporary uploads)
& .\.venv\Scripts\python.exe -m unittest discover -s tests -p 'test_*.py'
# backend (disposable local PostgreSQL DB; requires CREATEDB)
& .\.venv\Scripts\python.exe tests/verify_postgres_admin_migration.py
```

No new schema migration or scheduler command is required for these interface
updates. Restart the backend to serve the enriched WebSocket snapshots. Existing
database records, .env and private uploads were not modified. Desktop/mobile
visual inspection in a real browser was not performed; frontend checks use jsdom.

## Files changed

- frontend/src/components/AuthPage.jsx
- frontend/src/components/SignOutButton.jsx
- frontend/src/components/staff/AdminInbox.jsx
- frontend/src/components/staff/AdminNotificationMenu.jsx (new)
- frontend/src/components/staff/RejectionDialog.jsx
- frontend/src/services/useAdminLive.js
- frontend/src/pages/GuidedComplaint.jsx
- frontend/src/student.css
- frontend/src/uetTheme.css
- backend/staff/admin_inbox.py
- backend/tests/test_admin_workflow.py
- backend/tests/verify_postgres_admin_migration.py
- frontend/tests/studentFlows.test.mjs
- ADMIN_PRIORITY_SETUP.md
- PORTAL_INTERFACE_UPDATES.md (this report)
