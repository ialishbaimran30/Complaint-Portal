# Admin/HOD accounts and shared password recovery

**Local migration completed in the follow-up:** the missing table was created
in `localhost/complaint_portal`, the two existing staff accounts were backfilled,
and actual authenticated HTTP checks now return 200 for both roles. Existing
credentials/roles/departments are unchanged. See `STAFF_ACCOUNT_MIGRATION_FIX.md`.

## Implemented flows

Both active portals now include Dashboard and Account Settings navigation at
`/admin/account` and `/hod/account`. A shared responsive page displays the
username, registered email, verification status and pending replacement. It
reuses the official UET Lahore image and navy/yellow theme, with separate Change
Username and Change Email cards and current values shown read-only.

Usernames are 3–40 characters, normalized to lowercase, and database-unique
across staff accounts. Existing users receive the unique initial username
`admin_<id>` or `hod_<id>`; their User IDs, names and registered emails are not
changed. The username is a display/account identifier; sign-in continues using
registered email. Password-confirmed username updates appear immediately.

Changing or verifying an email requires the current password. The address remains
pending until its secure email link is explicitly confirmed. The original email
and its verified recovery status stay active during replacement. Backend checks
and the existing database uniqueness constraint prevent duplicate registered
addresses, including concurrent verification. A confirmed replacement revokes
old sessions and old password-reset tokens; the user signs in with the new email.

The new shared staff ownership record is separate from Student backup addresses.
No migration claims that a historical email was ownership-verified. On the first
visit, an existing Admin/HOD should enter the current password in Change Email
and click **Verify Current Email** to activate recovery for that registered
address. Verification alone for an unchanged address does not sign the user out.
This one-time step is necessary because the project previously stored no proof
that a staff member owned their registered inbox. If they have already forgotten
the password before verifying, the existing trusted administrator provisioning
workflow is required; the public recovery form must not bypass ownership checks.

Staff Forgot Password accepts registered email and always returns the same
generic confirmation. Only an active staff account in the requested role with
the current registered address verified receives a reset link. Admin links
cannot reset a HOD or Student account, and vice versa. Tokens reuse the existing
random generation, SHA-256 hash storage, expiry and atomic consumption logic.
Reset tokens expire after 20 minutes, verification after 60 minutes; every reset
revokes all prior sessions and cancels pending email replacement/tokens.

Current-password confirmation is limited to 10 attempts/hour, email verification
to five attempts/hour with a 60-second resend cooldown, and password recovery
to three requests/email/role/hour and 20/IP/hour. Failed current-password attempts
are committed to the limiter. All mutation endpoints retain Origin and session
checks. Student access to staff settings is denied. APIs never accept a client
user ID as authority to edit another account.

Student, Admin and HOD recovery now share the same component: centered white
card, navy top accent, larger aspect-preserving official logo, full-width action,
left-arrow Back to Login button, loading/success/error states and separate
show/hide controls for both password fields. The Student identifier and delivery
destination remain university email and verified backup email respectively.
Existing sign-in pages retain their shared UET branding and promotional panel,
with consistent white card/navy accent styling and role-specific recovery links.

## Routes and API connections

Frontend:

- `/admin/account` and `/hod/account`: authenticated settings with existing role gates.
- `/staff/forgot-password?as=admin|hod`.
- `/staff/reset-password?as=admin|hod#token=...`.
- `/staff/verify-email?as=admin|hod#token=...`.
- Student `/forgot-password`, `/reset-password` and `/verify-backup-email` remain.

Backend:

- `GET /api/staff-account`: owner settings only.
- `PATCH /api/staff-account/username`: password-confirmed username update.
- `POST /api/staff-account/email`: password-confirmed initial verification,
  replacement or resend using the shared Brevo sender.
- `POST /api/staff-account/verify-email?role=admin|hod`: consume verification token.
- `POST /api/staff-account/forgot-password?role=admin|hod`.
- `POST /api/staff-account/reset-password?role=admin|hod`.

Email tokens stay in frontend URL fragments. Merely visiting a link does not
verify ownership or reset a password. The user explicitly confirms/submits on
the corresponding page. API errors and Brevo send failures remain visible;
the UI says sent only after provider acceptance. A failed verification send
never changes the registered email or marks it verified.

## Required one-time migration

The new `staff_accounts` table holds username, verified email/timestamp and
pending address, keyed by the existing User ID. The migration is additive and
rerunnable; it preserves users, password hashes, names, roles, email addresses,
complaints, profile fields, case history, alerts and tokens.

Runtime startup deliberately does not auto-create this table. Until migration,
Account Settings shows a clear service-unavailable migration message while
existing login, Student recovery and complaint workflows continue.

The initial implementation left this migration unapplied. The follow-up applied
it to the explicitly authorized **local** development database; no production
database was changed. For another approved database, run from `backend`:

```powershell
& .\.venv\Scripts\python.exe -m staff.migrate_accounts
```

For a fresh setup also needing the existing complaint/recovery schema, the
existing full migration command includes the new staff migration:

```powershell
& .\.venv\Scripts\python.exe -m staff.setup migrate
```

Use the narrow command for this feature on an otherwise current installation.
The full setup command also runs the project's other existing migrations.
No new dependency or private environment setting is required.

Restart after applying the approved migration:

```powershell
& .\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000 --reload
```

On Railway, deploy API/frontend code, approve/run `python -m staff.migrate_accounts`
in the backend service's environment, then restart/redeploy. Keep the existing
server-side `BREVO_API_KEY`, `BREVO_SENDER_EMAIL`, `BREVO_SENDER_NAME`,
`FRONTEND_URL`, `DATABASE_URL` and production cookie settings. The existing
production SPA host supports the staff recovery links. Rebuild the frontend
with the correct `VITE_API_URL`; never expose Brevo credentials to Vite.
The backend web and worker Railway configs now include that narrow migration as
a pre-deploy command. Also save it in Railway service settings, so the deployment
does not depend solely on legacy config-file support. No production deployment
or production migration was performed in the follow-up.

## Files changed for this task

- New: `backend/staff/account_models.py`, `account_routes.py`,
  `migrate_accounts.py`, `backend/tests/test_staff_accounts.py`.
- Backend integration: `backend/main.py`, `auth.py`, `staff/setup.py`,
  `recovery/routes.py`, `recovery/service.py`. Shared token locking accepts an
  explicit permitted-role set; Student callers retain their Student-only default.
- PostgreSQL verification: `backend/tests/verify_postgres_admin_migration.py`.
- New shared frontend: `frontend/src/pages/accounts/StaffAccountSettings.jsx`,
  `staffAccount.css`, `components/staff/StaffAccountNavigation.jsx`.
- Active routing/layout integration: `frontend/src/App.jsx`,
  `components/staff/AdminInbox.jsx`, `HodInbox.jsx`, `components/AuthPage.jsx`.
- Shared recovery presentation: `frontend/src/pages/StudentRecovery.jsx`,
  `studentRecovery.css`, `frontend/src/uetTheme.css`.
- Frontend integration tests: `frontend/tests/studentFlows.test.mjs`.
- Production deep-link checks: `frontend/deployment-check.mjs`.
- This setup report.

No credentials, `.env`, official logo asset or private uploads were changed.
Existing unrelated edits, including `GuidedComplaint.jsx`, were preserved.
Nothing was committed, pushed, deployed or sent to real recipients in this task.

## Tests and manual verification

From backend:

```powershell
& .\.venv\Scripts\python.exe -m unittest discover -s tests -p 'test_*.py'
& .\.venv\Scripts\python.exe tests/verify_postgres_admin_migration.py
```

The PostgreSQL script creates/drops only its own generated local test database;
mail delivery is mocked. It requires CREATEDB locally. New checks cover migration
reruns without inventing email verification, concurrent username/email uniqueness
and single-use concurrent HOD reset. Existing migration, 4-hour/7-day escalation,
WebSocket permissions, email-outbox and Student recovery checks also passed.
The backend regression run passed **112 tests**; all **12 focused staff account
tests** passed after adding the explicit-migration gating test. PostgreSQL checks
used `univoice_admin_schema_test_639cefb1de6f42478c04a2229f79a92f`, which was
removed after verification. No migration was run against application data.

From frontend:

```powershell
node --test --test-name-pattern="recovery|backup|profile|verification cooldown|Save success and resend|account settings" tests/studentFlows.test.mjs
npm.cmd run build
node deployment-check.mjs
npx.cmd eslint src/pages/accounts/StaffAccountSettings.jsx src/pages/StudentRecovery.jsx src/components/staff/StaffAccountNavigation.jsx
```

The 11 targeted UI tests passed, including connected settings for both roles,
password-confirmed requests, pending replacement preservation, error feedback,
correct recovery endpoints/login redirects and password visibility controls.
Production build, route smoke checks and targeted ESLint passed. The full
frontend suite was run: 51 passed and four existing guided complaint tests
failed around submission notice, viewport, word count and concern selection.
Those unrelated local form edits were not changed to conceal the failures.

After migration, manually test with controlled accounts/inboxes only:

1. Sign in separately as Admin and HOD. Open Account Settings; update username
   with the current password, then try a duplicate/invalid name and wrong password.
2. If registered email is unverified, use Verify Current Email and confirm the
   link. Verify the recovery indicator becomes Verified after returning/focusing.
3. Request a replacement, confirm the old email stays active, then use its link.
   Expect existing sessions to end and sign-in with the new registered address.
4. For each role, use Forgot Password with that registered email, open the role's
   reset link, use visibility toggles, confirm a new password and sign in again.
   Old sessions and reused links must fail. Wrong-role and Student tokens fail.
5. Repeat Student recovery with university email and verified backup destination;
   confirm its larger official logo, Back to Login button and unchanged security.

Live staff email receipt remains a manual check: this task used mocked Brevo
delivery, as requested, and did not use real account records for tests.
