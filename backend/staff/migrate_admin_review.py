"""Add acceptance time and backfill only from recorded acceptance events."""
from sqlalchemy import inspect, text
from auth import engine
from staff.models import StaffCase, StaffEvent


def migrate_connection(connection):
    """Participate in the staff setup transaction, or the standalone migration.

    An audit event with kind='approve' is the durable acceptance evidence written
    by both historical Admin decision endpoints. Assignment, creation, review and
    escalation dates are not substitutes for the original acceptance time.
    """
    StaffCase.__table__.create(connection, checkfirst=True)
    StaffEvent.__table__.create(connection, checkfirst=True)
    if "accepted_at" not in {column["name"] for column in inspect(connection).get_columns("staff_cases")}:
        optional = "IF NOT EXISTS " if connection.dialect.name == "postgresql" else ""
        connection.execute(text(f"ALTER TABLE staff_cases ADD COLUMN {optional}accepted_at TIMESTAMP WITH TIME ZONE NULL"))
    result = connection.execute(text("""
        UPDATE staff_cases SET accepted_at = (
            SELECT MIN(created_at) FROM staff_events
            WHERE staff_events.complaint_id = staff_cases.complaint_id
              AND kind = 'approve' AND created_at IS NOT NULL
        ) WHERE accepted_at IS NULL AND screening = 'eligible'
          AND EXISTS (
            SELECT 1 FROM staff_events WHERE staff_events.complaint_id = staff_cases.complaint_id
              AND kind = 'approve' AND created_at IS NOT NULL
          )
    """))
    unknown = connection.scalar(text("SELECT COUNT(*) FROM staff_cases WHERE screening = 'eligible' AND accepted_at IS NULL"))
    return {"backfilled": result.rowcount, "unknown_acceptance_time": unknown}


def migrate(bind=engine):
    with bind.begin() as connection:
        return migrate_connection(connection)


if __name__ == "__main__":
    report = migrate()
    print(f"Admin review migration complete: {report['backfilled']} timestamps backfilled; "
          f"{report['unknown_acceptance_time']} eligible cases have no confirmed acceptance time and cannot escalate.")
