"""Run from backend: python student_migrate.py. Safe to repeat; no record rewrites."""
from auth import engine
import guided  # Register the existing complaint_updates FK target.
from student_models import StudentPhoto, StudentNotificationState


def migrate(bind=engine):
    with bind.begin() as connection:
        StudentPhoto.__table__.create(connection, checkfirst=True)
        StudentNotificationState.__table__.create(connection, checkfirst=True)
        from recovery.migrate import migrate_connection
        migrate_connection(connection)


if __name__ == "__main__":
    migrate()
    print("Student photo, notification and recovery tables are ready. Existing records and recovery setup flags preserved.")
