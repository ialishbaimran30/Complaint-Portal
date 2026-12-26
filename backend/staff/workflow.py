from fastapi import HTTPException
from datetime import timedelta
from sqlalchemy import and_, or_, select

from auth import User
from complaints import Complaint
from priority import escalation_hours
from guided import ComplaintUpdate, utc_now
from staff.models import AdminComplaintRead, EscalationRecipient, StaffAlert, StaffCase, StaffEvent
from staff.email_tracking import queue_email


CLOSED = ("resolved", "rejected")

STATUS_LABELS = {
    "submitted": "Submitted",
    "in_progress": "In progress",
    "awaiting_review": "Awaiting student review",
    "resolved": "Resolved",
    "rejected": "Rejected",
}


def staff_complaints(user):
    query = select(Complaint).outerjoin(StaffCase)
    if user.role == "hod":
        recorded = select(EscalationRecipient.complaint_id).where(EscalationRecipient.complaint_id == Complaint.id).exists()
        designated = select(EscalationRecipient.complaint_id).where(EscalationRecipient.complaint_id == Complaint.id,
            EscalationRecipient.recipient_id == user.id).exists()
        historical = or_(
            Complaint.assigned_to == user.department if user.department else False,
            and_(or_(Complaint.assigned_to.is_(None), Complaint.assigned_to == ''), Complaint.department == user.department,
                 StaffCase.escalated_at.is_not(None)) if user.department else False,
        )
        query = query.where(or_(and_(recorded, designated, StaffCase.escalated_at.is_not(None)), and_(~recorded, historical)))
    return query


def find_complaint(db, user, complaint_id, *, lock=False):
    query = staff_complaints(user).where(Complaint.id == complaint_id)

    if lock:
        query = query.with_for_update(of=Complaint)

    complaint = db.scalar(query)
    if complaint is None:
        raise HTTPException(404, "Complaint not found.")

    return complaint


def case_for(db, complaint):
    case = db.get(StaffCase, complaint.id)

    if case is None:
        case = StaffCase(
            complaint_id=complaint.id,
            screening="pending",
        )
        db.add(case)

    return case


def record_event(db, complaint, actor, kind, note):
    event = StaffEvent(
            complaint_id=complaint.id,
            actor_id=actor.id if actor else None,
            kind=kind,
            note=note,
            created_at=utc_now(),
        )
    db.add(event)
    return event


def change_status(db, complaint, status, message=None):
    if complaint.status == status:
        return

    complaint.status = status

    if status == "awaiting_review":
        complaint.student_reviewed = "no"

    db.add(
        ComplaintUpdate(
            complaint_id=complaint.id,
            event_type=status,
            message=message or f"Complaint status changed to {STATUS_LABELS[status]}.",
        )
    )


def notify_hods(db, complaint, kind, recipient_ids):
    query = select(User.id).where(User.role == "hod")
    query = query.where(User.id.in_(recipient_ids), User.is_active.is_(True))

    alerts = []
    for recipient_id in db.scalars(query.order_by(User.id)):
        alert = StaffAlert(
                recipient_id=recipient_id,
                complaint_id=complaint.id,
                kind=kind,
            )
        db.add(alert)
        alerts.append(alert)
    return alerts


def escalate(db, complaint, case, actor, note):
    if case.escalated_at is not None:
        return False

    if not escalation_eligible(complaint, case):
        raise HTTPException(409, "Escalation requires an accepted, open complaint whose scheduled deadline has arrived.")
    from staff.routing import recipients, blocked, clear
    department, hods = recipients(db, complaint)
    if not hods:
        from staff.designation import CONFIGURATION_MESSAGE
        message = CONFIGURATION_MESSAGE
        blocked(db, complaint, department, message)
        raise HTTPException(409, message)

    case.escalated_at = utc_now()
    db.add(EscalationRecipient(complaint_id=complaint.id, recipient_id=hods[0].id))
    db.flush()
    # Recipient selection and inbox access must agree before committing delivery.
    if any(db.scalar(staff_complaints(hod).with_only_columns(Complaint.id).where(Complaint.id == complaint.id)) is None for hod in hods):
        case.escalated_at = None
        db.delete(db.get(EscalationRecipient, complaint.id))
        db.flush()
        message = "The configured HOD cannot access the routed complaint. Staff must repair routing; automatic retries remain active."
        blocked(db, complaint, department, message)
        raise HTTPException(409, message)
    clear(db, complaint.id)
    event = record_event(db, complaint, actor, "escalation", note)
    alerts = notify_hods(db, complaint, "escalation", recipient_ids=[hods[0].id])
    for identity in db.scalars(select(User.id).where(User.role=='admin',User.is_active.is_(True))):
        db.add(StaffAlert(complaint_id=complaint.id,recipient_id=identity,kind='admin_escalation'))
    queue_email(db, complaint, event, alerts)
    return True


def escalation_available_at(case, complaint=None):
    # Legacy cases without a confirmed acceptance event have no deadline. Never
    # substitute complaint creation, migration time or the current time here.
    if not case or not case.accepted_at:
        return None
    # Cap stale recorded seven-day deadlines even before an upgrade is applied.
    hours=escalation_hours(complaint)
    safeguard=case.accepted_at+timedelta(hours=hours)
    if hours==24:
        return safeguard
    return min(case.escalation_due_at,safeguard) if case.escalation_due_at else safeguard


def escalation_eligible(complaint, case, now=None):
    due = escalation_available_at(case, complaint)
    return bool(due and case.screening == "eligible" and case.escalated_at is None
                and unanswered(complaint, case) and (now or utc_now()) >= due)


def unanswered(complaint, case):
    return (complaint.status in {'submitted', 'accepted', 'escalated'}
            and not (complaint.admin_response or '').strip()
            and not (case and (case.reviewed_at or case.resolved_at)))


def acknowledged(db, complaint_id):
    return db.scalar(select(StaffEvent.id).where(StaffEvent.complaint_id == complaint_id,
                     StaffEvent.kind == "acknowledge").limit(1)) is not None


def require_opened(db, user, complaint):
    if db.get(AdminComplaintRead, (user.id, complaint.id)) is None:
        raise HTTPException(409, "Open the complaint before acknowledging or deciding it.")


def require_review_sequence(db, user, complaint):
    require_opened(db, user, complaint)
    if not acknowledged(db, complaint.id):
        raise HTTPException(409, "Acknowledge the complaint before accepting or rejecting it.")


def screen_complaint(db, user, complaint, case, action, note):
    require_review_sequence(db, user, complaint)
    if complaint.status in CLOSED or case.screening != "pending":
        raise HTTPException(409, "This complaint has already been screened or closed.")
    if action == "reject":
        if not note.strip():
            raise HTTPException(422, "Enter a reason for rejection.")
        case.screening = "screened_out"
        complaint.admin_response = note.strip()
        message = f"Rejected by Admin. Reason: {note.strip()}"
        change_status(db, complaint, "rejected", message=message)
    else:
        case.screening = "eligible"
        case.accepted_at = utc_now()
        case.escalation_due_at = acceptance_deadline(complaint,case.accepted_at)
        message = "Accepted by Admin"
        db.add(ComplaintUpdate(complaint_id=complaint.id, event_type="accepted",
                               message=message, created_at=case.accepted_at))
    record_event(db, complaint, user, action, note if action == "reject" else message)
    if action != 'reject' and escalation_hours(complaint)==4 and case.escalation_due_at <= case.accepted_at:
        try:
            escalate(db,complaint,case,user,'Automatically escalated immediately after urgent Admin acceptance.')
        except HTTPException as error:
            if error.status_code!=409:raise
            # Acceptance and the persisted routing issue commit; the existing
            # scheduler retries the due case when its authorized HOD is ready.
    return message


def acceptance_deadline(complaint,stamp):
    return stamp if escalation_hours(complaint)==4 else stamp+timedelta(hours=24)
