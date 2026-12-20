"""Rerunnable, add-only internal priority/deadline migration.

The version marker permits a one-time recalculation of still-open legacy
deadlines from the original acceptance time, never from migration time.
"""
from datetime import timedelta
from sqlalchemy import inspect, select, text
from sqlalchemy.orm import Session
from complaints import Complaint
from priority import escalation_hours
from priority_ai.models import ComplaintPriority
from staff.models import StaffCase


def migrate_connection(connection):
    if "escalation_route" not in {c["name"] for c in inspect(connection).get_columns("complaint_priorities")}:
        connection.execute(text("ALTER TABLE complaint_priorities ADD COLUMN escalation_route VARCHAR(8)"))
    if "escalation_due_at" not in {c["name"] for c in inspect(connection).get_columns("staff_cases")}:
        connection.execute(text("ALTER TABLE staff_cases ADD COLUMN escalation_due_at TIMESTAMPTZ"))
    connection.execute(text("CREATE INDEX IF NOT EXISTS ix_staff_cases_escalation_due_at ON staff_cases (escalation_due_at)"))
    connection.execute(text("CREATE TABLE IF NOT EXISTS univoice_migrations (name VARCHAR(100) PRIMARY KEY, applied_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP)"))
    marker = "internal_priority_acceptance_deadlines_v2"
    if connection.scalar(text("SELECT name FROM univoice_migrations WHERE name=:name"), {"name": marker}):
        return {"escalation_deadlines_backfilled": 0}
    changed = 0
    with Session(bind=connection) as db:
        rows = db.execute(select(Complaint, StaffCase).join(StaffCase).where(
            StaffCase.accepted_at.is_not(None), StaffCase.escalated_at.is_(None),
            StaffCase.screening == "eligible", Complaint.status.not_in(("resolved", "rejected"))))
        for complaint, case in rows:
            case.escalation_due_at = case.accepted_at + timedelta(hours=escalation_hours(complaint))
            changed += 1
        db.flush()
    connection.execute(text("INSERT INTO univoice_migrations (name) VALUES (:name)"), {"name": marker})
    return {"escalation_deadlines_backfilled": changed}
