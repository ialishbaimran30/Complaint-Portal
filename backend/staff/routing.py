"""Designated HOD routing; historical complaint metadata is never a recipient selector."""
import logging
from sqlalchemy import select
from auth import User
from guided import utc_now
from complaints import Complaint
from staff.models import AdminRoutingRead, EscalationRoutingIssue, StaffCase


def recipients(db, complaint):
    from staff.designation import designated_hod
    recipient = designated_hod(db, lock=True)
    return 'designated_hod', [recipient] if recipient else []


def blocker(db, complaint, case):
    if complaint.status in ('resolved', 'rejected') or (case and case.escalated_at):
        return None
    from staff.designation import CONFIGURATION_MESSAGE, designated_hod
    if designated_hod(db) is None:
        return CONFIGURATION_MESSAGE
    return None


def blocked(db, complaint, unit, message):
    unit = unit or '(unset)'
    row = db.get(EscalationRoutingIssue, complaint.id)
    if row is None:
        row = EscalationRoutingIssue(complaint_id=complaint.id, routing_unit=unit or '(unset)', message=message)
        db.add(row)
        changed = True
    else:
        changed = row.routing_unit != unit or row.message != message
        if changed:
            row.routing_unit, row.message, row.changed_at = unit or '(unset)', message, utc_now()
    if changed:
        logging.getLogger(__name__).warning('Escalation blocked for %s: %s', complaint.complaint_code, message)


def clear(db, complaint_id):
    row = db.get(EscalationRoutingIssue, complaint_id)
    if row:
        db.delete(row)


def issues(db, admin=None):
    rows = db.execute(select(EscalationRoutingIssue, Complaint.complaint_code).join(Complaint).join(StaffCase).where(
        Complaint.status.not_in(('resolved','rejected')), StaffCase.screening == 'eligible',
        StaffCase.accepted_at.is_not(None), StaffCase.escalated_at.is_(None)).order_by(EscalationRoutingIssue.first_seen_at))
    seen = {row.complaint_id: row.seen_change_at for row in db.scalars(select(AdminRoutingRead).where(AdminRoutingRead.admin_id == admin.id))} if admin else {}
    return [{'complaint_id': row.complaint_id, 'complaint_code': code, 'routing_unit': row.routing_unit,
             'is_read': seen.get(row.complaint_id) == row.changed_at,
             'message': row.message, 'first_seen_at': row.first_seen_at.isoformat(), 'changed_at': row.changed_at.isoformat()}
            for row, code in rows]
