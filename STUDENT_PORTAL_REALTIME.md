Student branding, profiles and notifications
===========================================

For the newer Admin review sequence, live inbox and acceptance-based escalation,
follow ADMIN_REVIEW_SETUP.md before restarting the API.

Student routes share the deep blue, butter yellow and white theme. The local
official UET Lahore logo is used in the header and login/signup. Welcome, Admin
and HOD reuse the same UET palette/logo while retaining their layouts and permissions.

Dashboard has Total Complaints, In Progress and Issues Resolved. Its preview is
limited to the four newest public events (timestamp descending, then ID descending).
View All opens /updates with 15 events per page and complete history, including events dismissed
from the bell. Complaint subjects are ellipsized in the list and remain complete
on the details page. Below 1100px, the table becomes labeled complaint cards.
My Complaints shows ten filtered complaints per page; tab/search changes reset the
page, and deletion clamps the visible page to the remaining data. Student details
receive the source page in navigation state, preserving list search/tab/page query
parameters on Back; a direct visit falls back to My Complaints. The sidebar toggle
is below the header and stays visible when collapsed. Successful profile saves
show a green "Changes saved successfully" toast for six seconds in the shared
layout, including after navigation to My Account.

Admin lists keep All Complaints, Escalated, Resolved and Rejected. Badge totals use
the complete permitted complaints dataset and are independent of page/search/read
filters. Escalated can overlap a resolved/rejected status. Search and Read/Unread
filter rows and their pagination total. The Department list filter is removed;
the column and department assignment actions remain. Old pending/open tab links
fall back to All Complaints.

Profile setup reminders use the existing required Full Name field stored in the
database. Phone and photo remain optional. The header prompt and sidebar dot
disappear only when saved required data is complete; they survive reload/sign-in.
Profile setup saves name, phone and optional photo together. Photos must decode
as JPEG, PNG or WEBP, match their declared MIME, be at most 2 MB and 16 megapixels.
They are re-encoded as PNG up to 512px with source metadata removed and stored in
student_profile_photos. The authenticated photo endpoint serves only the current
student's photo with no browser caching. Private complaint uploads are unaffected.

Data-preserving local migration
------------------------------

From the project root in PowerShell, with a working Python 3.10+ environment:

    Set-Location .\backend
    python -m pip install -r requirements.txt
    python .\student_migrate.py

This creates only student_profile_photos and student_notification_states if
missing. It can be repeated and never rewrites user/complaint records. Existing
complaint events initially appear unread unless a state row says otherwise.
Fresh API setups also register these tables during normal table creation.
Run the migration before restarting the existing API. No reseed is required.
On Windows, use backend/.venv and install requirements with its Python executable:
`& .\.venv\Scripts\python.exe -m pip install -r requirements.txt` (from backend).
The .env files are unchanged.

Frontend:

    Set-Location ..\frontend
    npm install
    npm run dev

Real-time operation
-------------------

GET /api/student/notifications returns the student's visible bell items/unread
count. PATCH /api/student/notifications/{event_id} accepts read or dismiss and
checks complaint ownership. Read/dismissed states are separate from immutable
public update history. Staff notes are never queried for notifications.

/api/student/notifications/ws authenticates the existing HttpOnly session cookie,
requires the configured FRONTEND_ORIGIN, and rejects non-student accounts. It
rechecks the session while connected, including logout/expiration. It tails only
committed owner-scoped ComplaintUpdate rows about once per second, so separate
staff processes and multiple API workers work without an in-process broadcaster.
Do not add authentication tokens to the WebSocket URL. Deploying behind a reverse
proxy requires forwarding WebSocket Upgrade requests on this path.

The client uses ws/wss matching VITE_API_URL, reloads saved/missed notifications
before reconnecting with exponential backoff, deduplicates snapshots by event ID,
and preserves confirmed read/dismiss actions against older in-flight snapshots.
The bell's state also reconciles changes made in another tab.

Verification
------------

Frontend: npm test; npm run build; ESLint on changed Student sources.
Backend: install tests/requirements.txt and run python tests/test_student_portal.py.
Completed checks: 15 frontend tests, 16 API tests, production frontend build and
ESLint on the changed Student sources passed. Full-project lint reports the same
four existing staff component errors in ComplaintList.jsx, ComplaintDetails.jsx
and staffData.jsx; these files were not changed by this update.
API tests disable .env loading and use SQLite in memory plus temporary uploads.
They cover existing Student/Admin/HOD auth, legacy submissions, public event
privacy, owner-only notifications/photos, image validation, persisted read/dismiss
states, automatic WebSocket delivery, reconnects, logout revocation, and repeatable
additive migration. Frontend tests use rendered React with mock APIs/WebSockets.
Live PostgreSQL migration and visual browser verification must be done locally;
the connected browser access host is unavailable in this session.

Navigation, pagination, toast and shared-theme update files
--------------------------------------------------------

- Student pages/layout: frontend/src/components/StudentLayout.jsx,
  frontend/src/student.css, frontend/src/pages/Dashboard.jsx, UpdateHistory.jsx,
  MyComplaints.jsx, ComplaintDetails.jsx and accounts/EditProfile.jsx.
- Shared code: frontend/src/components/Pagination.jsx, UetLogo.jsx,
  frontend/src/services/pagination.js, complaintNavigation.js,
  frontend/src/uetTheme.css and frontend/src/App.jsx.
- Branding/list controls: frontend/src/pages/Welcome.jsx,
  frontend/src/components/AuthPage.jsx and components/staff/AdminInbox.jsx,
  HodInbox.jsx.
- API: backend/guided.py (four-event preview), backend/staff/admin_inbox.py
  (four tabs/global badge counts).
- Tests: frontend/tests/studentFlows.test.mjs, backend/tests/test_student_portal.py,
  backend/tests/requirements.txt (httpx2 required by the installed Starlette test client).

No database changes or migration are needed for this navigation/pagination update.
