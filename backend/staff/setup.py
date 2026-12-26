import argparse
from getpass import getpass

from pydantic import EmailStr, TypeAdapter, ValidationError
from sqlalchemy import select, text

from auth import Base, SessionLocal, User, engine, password_hasher
from staff import models  # Import the staff tables before creating them.
from staff.migrate_admin_review import migrate_connection
from staff.migrate_priority import migrate_connection as migrate_priority
from staff.migrate_hod_inbox import migrate_connection as migrate_hod
from priority_ai.migrate import migrate_connection as migrate_ai
from staff.migrate_deadlines import migrate_connection as migrate_deadlines
from staff.migrate_escalation_compat import migrate_connection as migrate_compat
from staff.migrate_designation import ensure_active_column, migrate_connection as migrate_designation
from recovery.migrate import migrate_connection as migrate_recovery
from staff.migrate_accounts import migrate_connection as migrate_accounts
from staff.migrate_reminders import migrate_connection as migrate_reminders


def migrate(bind=engine):
    with bind.begin() as connection:
        if connection.dialect.name=='postgresql':
            # Web and worker pre-deploy steps can run concurrently.
            connection.execute(text('SELECT pg_advisory_xact_lock(846992340)'))
        connection.execute(text("""
            ALTER TABLE users
            ADD COLUMN IF NOT EXISTS role VARCHAR(12)
            NOT NULL DEFAULT 'student'
            CHECK (role IN ('student', 'admin', 'hod'))
        """))
        ensure_active_column(connection)
        Base.metadata.create_all(connection)
        report = migrate_connection(connection)
        report.update(migrate_priority(connection))
        migrate_hod(connection)
        report.update(migrate_ai(connection))
        migrate_compat(connection)
        report.update(migrate_deadlines(connection))
        migrate_designation(connection)
        migrate_recovery(connection)
        migrate_accounts(connection)
        report.update(migrate_reminders(connection))
        return report


def create_staff(role, email, name, department):
    with SessionLocal() as db:
        existing_id = db.scalar(select(User.id).where(User.email == email))
        if existing_id is not None:
            raise SystemExit(
                "This email is already registered. Use a dedicated staff account."
            )

        password = getpass("Password: ")
        confirmation = getpass("Confirm password: ")

        if not 8 <= len(password) <= 128 or password != confirmation:
            raise SystemExit("Enter matching passwords of 8 to 128 characters.")

        db.add(
            User(
                role=role,
                email=email,
                full_name=name,
                department=department,
                password_hash=password_hasher.hash(password),
            )
        )
        db.commit()

    print(f"Created {role} account for {email}.")


def main():
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)

    commands.add_parser("migrate")
    commands.add_parser("audit", help="Read-only schema/routing diagnostics without identities or complaint content")
    designate = commands.add_parser('designate-hod', help='Use one existing active HOD for future escalations across all concerns')
    designate.add_argument('email')

    create = commands.add_parser("create")
    create.add_argument("role", choices=["admin", "hod"])
    create.add_argument("email")
    create.add_argument("--name", required=True)
    create.add_argument("--department")

    args = parser.parse_args()
    if args.command == 'designate-hod':
        from staff.designation import configure
        try:
            with SessionLocal.begin() as db:
                recipient = configure(db, args.email)
                print(f'Designated active HOD: {recipient.email}. Existing recipients/history unchanged; overdue cases retry automatically.')
        except ValueError as error:
            raise SystemExit(str(error))
        return
    if args.command == "audit":
        import json
        from staff.audit import report
        print(json.dumps(report(), indent=2, default=str))
        return
    if args.command == "migrate":
        report = migrate()
        print(f"Staff schema ready: {report['backfilled']} acceptance timestamps backfilled; "
              f"{report['unknown_acceptance_time']} eligible cases remain without a confirmed acceptance time.")
        print(f"Priority schema ready: {report['priority_backfilled']} complaints classified; Admin dashboard removals ready.")
        print(f"AI priority schema ready: {report['ai_priority_legacy_pending']} legacy complaints marked not classified; historical urgency preserved.")
        print('Student recovery tables ready; existing account completion, pending/verified emails and token state preserved.')
        return

    name = args.name.strip()
    department = args.department.strip() if args.department else None

    if args.role == "hod" and not department:
        parser.error("HOD accounts require --department.")

    if not name or len(name) > 150 or (department and len(department) > 100):
        parser.error(
            "Enter a name up to 150 characters and a department up to 100 characters."
        )

    try:
        email = TypeAdapter(EmailStr).validate_python(args.email).lower()
    except ValidationError:
        parser.error("Enter a valid email address.")

    create_staff(args.role, email, name, department)


if __name__ == "__main__":
    main()
