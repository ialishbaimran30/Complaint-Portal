"""Rerunnable, add-only internal priority/deadline migration.

The version marker permits a one-time recalculation of unanswered accepted
deadlines, never from migration time. Keep the historical v3 marker name;
the shared policy now uses 24 hours normal and a four-hour urgent safeguard.
The v4 reminder migration also repairs databases that already applied v3.
"""
from datetime import timedelta
from sqlalchemy import inspect, select, text, or_, func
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
    marker = "accepted_email_deadlines_7d_4h_v3"
    if connection.scalar(text("SELECT name FROM univoice_migrations WHERE name=:name"), {"name": marker}):
        return {"escalation_deadlines_backfilled": 0}
    changed = 0
    with Session(bind=connection) as db:
        rows = db.execute(select(Complaint, StaffCase).join(StaffCase).where(
            StaffCase.accepted_at.is_not(None), StaffCase.escalated_at.is_(None),
            StaffCase.screening == "eligible", Complaint.status.in_(("submitted", "accepted", "escalated")),
            or_(StaffCase.escalation_due_at.is_(None), StaffCase.escalation_due_at != StaffCase.accepted_at),
            or_(Complaint.admin_response.is_(None), func.trim(Complaint.admin_response) == ''),
            StaffCase.reviewed_at.is_(None), StaffCase.resolved_at.is_(None)))
        for complaint, case in rows:
            case.escalation_due_at = case.accepted_at + timedelta(hours=escalation_hours(complaint))
            changed += 1
        db.flush()
    connection.execute(text("INSERT INTO univoice_migrations (name) VALUES (:name)"), {"name": marker})
    return {"escalation_deadlines_backfilled": changed}
