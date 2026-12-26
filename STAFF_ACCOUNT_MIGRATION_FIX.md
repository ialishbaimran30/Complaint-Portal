# Staff Account Settings 503 — local migration completed

## Confirmed root cause

`backend/staff/account_routes.py::ready()` executes
`inspect(db.connection()).has_table('staff_accounts')`. It returned false on
the configured PostgreSQL database, **localhost:5432/complaint_portal**, so the
authenticated API correctly returned the migration-required HTTP 503.

`StaffAccount` and `staff/migrate_accounts.py` already existed. The table was
neither in the wrong schema nor incorrectly detected: it was absent. The prior
implementation intentionally excluded tables marked `explicit_migration` from
runtime auto-creation and left this migration for manual application. It was
unapplied, not a failure of login, staff roles, email settings or password hashes.

The guard remains intact. The fix creates the required data through the actual
migration, rather than suppressing the guard or substituting placeholder data.

## Local database work actually completed

The target was checked before any write and restricted to the explicitly
authorized local `complaint_portal` database. The narrow migration:

- Created `staff_accounts` with its User foreign key, primary key, unique
  non-null username, verified-email/timestamp and pending-email fields.
- Added records for the **two existing staff users: one Admin and one HOD**.
- Kept all six pre-existing User rows byte-for-byte identical in the before/after
  comparison, including password hashes, email, roles, names and departments.
- Preserved existing mapped record counts checked during the transaction.
  Migration SQL only creates/backfills `staff_accounts`; it does not rewrite or
  delete complaints, user profiles, case history, assignments or credentials.
- Left verified-email fields unset because migration is not proof of inbox
  ownership. Existing credentials remain usable; no password was reset.

The migration was rerun successfully and reported:

```text
Staff accounts ready: created=False, backfilled=0, total=2.
Existing credentials, roles and assignments preserved.
```

**The local dependency is resolved; you do not need to run this migration again
on this local database.** No production database was accessed or migrated.

## Actual running-server verification

Authenticated requests were made to the existing server on port 8000 using
short-lived verification sessions for the two local accounts. Only those newly
created test sessions were removed afterward; pre-existing sessions, passwords
and account values were preserved. No real email was sent.

| Role | `/api/auth/me` | `/api/staff-account` | HOD workspace |
| --- | --- | --- | --- |
| Admin | 200 | 200, correct owner information | Not requested |
| HOD | 200 | 200, correct owner information | 200 |
| Anonymous | — | 401 | — |

An earlier in-process route check also verified both owners' actual database
information without changing credentials. The table is checked on each request,
so it became available without removing checks or restarting database pools.

## Additional fixes

`staff/migrate_accounts.py` now serializes concurrent PostgreSQL migration runs
with a transaction-scoped advisory lock, validates expected columns and reports
created/backfilled/total counts reliably. It refuses an incomplete unrelated
table with a specific error rather than silently calling it migrated. The
normal new-table migration remains additive and rerunnable.

Both backend Railway configurations now include the narrow pre-deploy command.
Concurrent web/worker deployment is covered by a PostgreSQL integration test:
one migration creates/backfills and the other safely observes the result.

`StaffAccountSettings.jsx` also had a stale-feedback issue: after a successful
focus/retry request, the old error state could remain displayed. Successful
loads now clear that state, and the initial failure view offers a working
**Retry Account Settings** button. Both Admin and HOD use that same component.
Returning focus to the portal or refreshing the page loads the migrated data.

The existing implementation was reused for username updates, verified email
changes and staff recovery. No parallel account API, reset system, sender,
logo, role model or UI was introduced.

## Account and recovery behavior verified

- Both portals show the actual username and registered email in the shared UET
  card layout. Current values are read-only; new values and current password
  are submitted to the real settings endpoints.
- Username updates require the current password, validate/normalize the format,
  enforce database uniqueness and persist without changing the login email.
- Email requests require current-password confirmation, enforce uniqueness and
  keep the current address active until verification. Concurrent claims of the
  same registered email allow only one successful confirmation.
- Existing staff can use **Verify Current Email** once to establish inbox
  ownership. That enables Forgot Password for the registered verified address.
  Migration never marks unproven addresses as verified.
- Verified replacement addresses work on subsequent sign-in. Confirmation of a
  replacement revokes old sessions and stale reset links.
- Admin/HOD Forgot Password returns generic responses, uses only the matching
  role's active verified registered email, reuses the Brevo sender and existing
  hash-only expiring/single-use token logic, and invalidates sessions on reset.
- Wrong-role, Student, expired and reused tokens are rejected. Password rules,
  rate limits, visibility controls and role-specific Back to Login/redirects
  remain. Student university-email/verified-backup recovery remains separate.
- Existing official logo, Student enlarged recovery logo, permissions,
  department assignments, complaint deadlines and WebSockets are preserved.

Live staff verification/reset mail was not sent in this task. Those workflows
were tested with mock delivery and controlled test accounts, avoiding changes
to existing real staff email addresses or passwords.

## Files changed in this follow-up

- `backend/staff/migrate_accounts.py`: serialized migration, schema checks and
  accurate migration reporting.
- `backend/railway.json`, `backend/railway.worker.json`: staff pre-deploy migration.
- `backend/tests/test_staff_accounts.py`: migration reporting/rerun and
  partial-schema safety assertions, alongside existing account/recovery tests.
- `backend/tests/verify_postgres_admin_migration.py`: concurrent migration checks.
- `frontend/src/pages/accounts/StaffAccountSettings.jsx`: clear stale error on
  success and connect Retry Account Settings.
- `frontend/tests/studentFlows.test.mjs`: reproduce migration failure, then
  verify recovery through retry/focus for both roles.
- `STAFF_ACCOUNT_SETUP.md`: update the previously unapplied local migration status.
- This report.

Private `.env`, secrets and official image assets were not changed or committed.
Unrelated pre-existing changes, including the guided complaint form, remain
untouched. Nothing was pushed or deployed to Railway.

## Commands and checks

The command already applied to your local development database, from backend:

```powershell
& .\.venv\Scripts\python.exe -m staff.migrate_accounts
```

It remains safe to repeat. The broader `staff.setup migrate` also includes it,
but is unnecessary solely to fix this account-table issue on a current install.

Checks actually run and passed:

- 13 staff-account backend tests with isolated data and mocked email: access,
  identity confirmation, uniqueness, persistence, verification/replacement,
  expiry/reuse, reset, throttling, session invalidation and migration safety.
- 12 relevant frontend integration tests: both account pages, connected changes,
  old-email preservation, password controls, correct role redirects, Student
  recovery, cooldowns, and clearing migration feedback after retry/focus.
- Isolated PostgreSQL integration in
  `univoice_admin_schema_test_0c3f8b998f0b41bc90925f92d93bdf51`, removed afterward.
  It covered concurrent migrations, concurrent username/email uniqueness and
  single-use resets, plus existing schema/Student recovery/HOD access/deadline/
  notification/outbox checks. No destructive test touched application records.
- Frontend production build, production SPA deep-link smoke checks, targeted
  Account Settings ESLint and scoped whitespace checks.
- Actual local running-server HTTP checks and migration rerun described above.

Repeat from backend:

```powershell
& .\.venv\Scripts\python.exe -m unittest discover -s tests -p test_staff_accounts.py
& .\.venv\Scripts\python.exe tests/verify_postgres_admin_migration.py
```

From frontend:

```powershell
node --test --test-name-pattern="recovery|backup|profile|verification cooldown|Save success and resend|account settings|staff settings recover" tests/studentFlows.test.mjs
npm.cmd run build
node deployment-check.mjs
npx.cmd eslint src/pages/accounts/StaffAccountSettings.jsx
```

The previously documented unrelated guided-form failures were not changed or
hidden. A complete frontend suite was not rerun in this follow-up; relevant
tests and the production build were used for these scoped changes.

## Remaining Railway deployment steps

No local migration step remains. For production, review/approve deployment to
the intended database, then:

1. Deploy the updated backend/frontend code. Ensure API and worker use the same
   intended `DATABASE_URL`; do not copy local credentials or commit `.env`.
2. Save **`python -m staff.migrate_accounts`** as the Pre-deploy Command in the
   Railway API and worker service settings. It runs before startup and stops
   deployment on migration failure. The repository's existing JSON configs
   include the same command for legacy configuration users.
   [Railway pre-deploy documentation](https://docs.railway.com/deployments/pre-deploy-command).
3. Do not rely solely on legacy `railway.json`: Railway currently documents its
   config-file cutoff as **2027-01-01**. Save service settings directly or use
   supported infrastructure configuration before that date.
   [Railway configuration reference](https://docs.railway.com/config-as-code/reference).
4. Retain the existing Brevo, `FRONTEND_URL`, frontend `VITE_API_URL`, database
   and secure-cookie settings. No new secret, email provider or logo is needed.
5. After deployment, check signed-in Admin/HOD `/api/staff-account` returns 200.
   Verify each registered inbox once from Account Settings, then test recovery
   with approved controlled inboxes. New verification links use the frontend's
   existing `/staff/verify-email` route; resets use `/staff/reset-password`.

You can now refresh the local Admin/HOD account page or use the connected Retry
button. Usernames and current registered emails load from the real local table.
