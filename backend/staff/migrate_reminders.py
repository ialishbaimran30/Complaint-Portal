"""Add-only reminder/read-state tables and acceptance-based portal deadline repair."""
from datetime import timedelta
from sqlalchemy import select, text
from sqlalchemy.orm import Session
from auth import engine
from complaints import Complaint
from priority import escalation_hours
from staff.models import ComplaintReminderEmail, StaffAlertRead, StaffCase


def migrate_connection(connection):
    if connection.dialect.name=='postgresql':
        connection.execute(text('SELECT pg_advisory_xact_lock(846992348)'))
    ComplaintReminderEmail.__table__.create(connection,checkfirst=True)
    StaffAlertRead.__table__.create(connection,checkfirst=True)
    connection.execute(text('CREATE TABLE IF NOT EXISTS univoice_migrations (name VARCHAR(100) PRIMARY KEY, applied_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP)'))
    marker='portal_24h_urgent_safeguard_reminders_v4'
    if connection.scalar(text('SELECT name FROM univoice_migrations WHERE name=:name'),{'name':marker}):
        return {'portal_deadlines_corrected':0}
    changed=0
    with Session(bind=connection) as db:
        for complaint,case in db.execute(select(Complaint,StaffCase).join(StaffCase).where(
            StaffCase.screening=='eligible',StaffCase.accepted_at.is_not(None),StaffCase.escalated_at.is_(None),
            Complaint.status.in_(('submitted','accepted','escalated')))):
            from staff.workflow import unanswered
            if not unanswered(complaint,case):continue
            hours=escalation_hours(complaint)
            due=case.accepted_at+timedelta(hours=hours)
            if case.escalation_due_at is None or case.escalation_due_at>due or (hours==24 and case.escalation_due_at!=due):
                case.escalation_due_at=due
                changed+=1
        db.flush()
    connection.execute(text('INSERT INTO univoice_migrations (name) VALUES (:name)'),{'name':marker})
    return {'portal_deadlines_corrected':changed}


if __name__=='__main__':
    with engine.begin() as connection:result=migrate_connection(connection)
    print('Portal deadlines and independent reminder tables ready:',result)
