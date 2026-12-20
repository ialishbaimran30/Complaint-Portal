Student portal update
=====================

For the newer branding, photo and persistent notification changes, follow
STUDENT_PORTAL_REALTIME.md, including its additive migration command.

The active Student routes now share StudentLayout. AdminInbox and HodInbox retain
their own layouts. Only new Student signups require an email such as
2024ce71@student.uet.edu.pk; existing Student/Admin/HOD logins remain valid.

Full Name is the existing required editable profile field. The Account dot is
derived from the saved name, rather than a browser flag. Phone remains optional.
Reading a profile no longer writes defaults over existing profile data.

Complaint deletion retains the existing owner-only, all-status policy. The list
uses the API's can_delete flag and asks for confirmation before calling DELETE.
Public complaint events use ComplaintUpdate; StaffEvent notes remain private.

Local setup
-----------

From backend, using a working Python 3.10+ environment:

    python -m pip install -r requirements.txt
    python seed_guided.py

The seed command is safe to rerun. It updates the four categories in existing
databases and seeds fresh ones. It keeps old summary question rows and all
submission answer JSON. The form/validation exclude summary even before reseeding.
No schema migration is required for this update. Restart the API after deploying.

On Windows, install requirements using the existing backend/.venv interpreter:
`& .\.venv\Scripts\python.exe -m pip install -r requirements.txt` (from backend).
Keep your .env and private_uploads folder in place.

Verification
------------

    cd frontend
    npm run build
    npm test

The React integration tests use the jsdom development dependency. Run `npm install`
when updating an existing frontend checkout. These tests render the active
application against mocked API responses and verify signup/login/logout, sidebar
controls, saved profile completion, details, deletion confirmation/list refresh,
and the 60-second notice through polling and remounting. They do not replace a
visual browser check.

From backend with test requirements installed:

    python -m pip install -r tests/requirements.txt
    python tests/test_student_portal.py

The backend tests disable .env loading, use SQLite in memory, and redirect uploads
to a temporary folder. They cover signup/login including legacy/staff accounts,
profile completion, all four submission categories, legacy answer preservation,
public update history, ownership/origin checks and deletion/counts. They do not
access the existing PostgreSQL database or read private uploads.

Files changed
-------------

- Frontend routing/layout: src/App.jsx, src/components/StudentLayout.jsx,
  src/components/AuthPage.jsx, src/student.css.
- Student screens: src/pages/Dashboard.jsx, GuidedComplaint.jsx,
  MyComplaints.jsx, ComplaintDetails.jsx, and accounts/Account.jsx and
  accounts/EditProfile.jsx. Removed accounts/LoginActivity.jsx.
- Frontend helpers/tests: src/services/studentPresentation.js, tests/*.test.mjs,
  package.json and package-lock.json (jsdom and npm test).
- Backend: auth.py, account.py, guided.py, seed_guided.py, requirements.txt,
  and staff/routes.py (generic public acceptance/assignment events only).
- Isolated API tests: tests/student_sandbox.py, tests/test_student_portal.py,
  tests/requirements.txt.

Completed checks: production frontend build, 7 frontend tests, 9 API tests,
Python syntax compilation, and ESLint on changed frontend sources. Full-project
lint still reports existing issues in staff/ComplaintList.jsx,
staff/ComplaintDetails.jsx, and staff/staffData.jsx. Browser access was unavailable;
visual browser and live PostgreSQL checks were not run.
