"""Database-only lookup. This module never calls embeddings or a language model."""
from sqlalchemy import func, inspect, select
from complaints import Complaint
from guided import ComplaintUpdate
from staff.models import EscalationEmail, StaffAlert, StaffCase
from staff.workflow import CLOSED, STATUS_LABELS, escalation_available_at, staff_complaints
from staff.admin_inbox import admin_status
from staff.hod_inbox import hod_status

EVENTS = {
    "hod_email_sent": ("sent", "HOD notification email sent"),
    "hod_email_delivered": ("delivered", "HOD notification email delivered"),
    "hod_email_open_detected": ("open_detected", "HOD email open detected"),
    "hod_complaint_viewed": ("portal_view", "HOD viewed your complaint"),
}


def iso(value):
    return value.isoformat() if value else None


def visible_email_events(db, complaint_id):
    found = {}
    for event in db.scalars(select(ComplaintUpdate).where(ComplaintUpdate.complaint_id == complaint_id,
            ComplaintUpdate.event_type.in_(EVENTS)).order_by(ComplaintUpdate.created_at, ComplaintUpdate.id)):
        kind, label = EVENTS[event.event_type]
        if kind not in found:
            found[kind] = {"kind": kind, "label": label, "at": iso(event.created_at)}
    # Tracking is optional: older deployments may not have provider tables.
    inspector = inspect(db.connection())
    columns = {column["name"] for column in inspector.get_columns("escalation_emails")} if inspector.has_table("escalation_emails") else set()
    names = {"complaint_id", "accepted_at", "delivered_at", "opened_at", "viewed_at"}
    if names.issubset(columns):
        job = db.execute(select(EscalationEmail.accepted_at, EscalationEmail.delivered_at,
            EscalationEmail.opened_at, EscalationEmail.viewed_at).where(EscalationEmail.complaint_id == complaint_id)).first()
        if job:
            for value, kind, label in zip(job, ["sent", "delivered", "open_detected", "portal_view"],
                    ["HOD notification email sent", "HOD notification email delivered", "HOD email open detected", "HOD viewed your complaint"]):
                if value and kind not in found:
                    found[kind] = {"kind": kind, "label": label, "at": iso(value)}
    # A legacy SMTP send stamp establishes sending only, never delivery/open/view.
    sent_at = db.scalar(select(func.min(StaffAlert.email_sent_at)).where(StaffAlert.complaint_id == complaint_id,
        StaffAlert.kind == "escalation", StaffAlert.email_sent_at.is_not(None)))
    if sent_at and "sent" not in found:
        found["sent"] = {"kind": "sent", "label": "HOD notification email sent (legacy send record)", "at": iso(sent_at)}
    order = {"sent": 0, "delivered": 1, "open_detected": 2, "portal_view": 3}
    return sorted(found.values(), key=lambda event: (event["at"] or "", order[event["kind"]]))


def lookup(db, user, language, tracking_id=None, latest=False):
    query = select(Complaint).where(Complaint.user_id == user.id) if user.role == "student" else staff_complaints(user)
    if latest and user.role == "student":
        query = query.order_by(Complaint.created_at.desc().nulls_last(), Complaint.id.desc()).limit(1)
    else:
        query = query.where(func.lower(Complaint.complaint_code) == tracking_id.lower())
    complaint = db.scalar(query)
    if complaint is None:
        answer = ("Is tracking ID par aap ke access ki koi complaint nahin mili." if language == "ur" else
                  "I couldn't find a complaint you can access with that tracking ID.")
        if latest and user.role == "student":
            answer = "Aap ke account ki koi complaint nahin mili." if language == "ur" else "No complaints were found for your account."
        return {"kind": "tracking", "source": "database", "language": language, "found": False, "answer": answer, "links": []}
    case = db.get(StaffCase, complaint.id)
    label = STATUS_LABELS.get(complaint.status, complaint.status)
    if user.role == "admin":
        label = admin_status(complaint, case)
    elif user.role == "hod":
        label = hod_status(complaint, case)
    update = db.scalar(select(ComplaintUpdate).where(ComplaintUpdate.complaint_id == complaint.id)
        .order_by(ComplaintUpdate.created_at.desc(), ComplaintUpdate.id.desc()).limit(1))
    latest_update = {"message": update.message, "at": iso(update.created_at)} if update else None
    if case and case.escalated_at and (not update or case.escalated_at > update.created_at):
        latest_update = {"message": "Complaint escalated to the designated HOD.", "at": iso(case.escalated_at)}
    events = visible_email_events(db, complaint.id)
    due = escalation_available_at(case, complaint) if complaint.status not in CLOSED else None
    escalation = {"escalated_at": iso(case.escalated_at) if case else None,
                  "eligible_at": iso(due) if not case or not case.escalated_at else None}
    root = "/complaint" if user.role == "student" else f"/{user.role}/complaints"
    path = f"{root}/{complaint.id}"
    lines = [f"Tracking ID: {complaint.complaint_code}", f"{'Maujooda status' if language == 'ur' else 'Current status'}: {label}"]
    timestamp = iso(complaint.updated_at or complaint.created_at)
    if timestamp:
        lines.append(f"{'Case ka aakhri update waqt' if language == 'ur' else 'Case last updated'}: {timestamp}")
    if latest_update:
        lines.append(f"{'Aakhri visible update' if language == 'ur' else 'Latest visible update'}: {latest_update['message']} ({latest_update['at']})")
    else:
        lines.append("Abhi koi visible update nahin." if language == "ur" else "No visible update is available yet.")
    if escalation["escalated_at"]:
        lines.append(f"HOD escalation: {escalation['escalated_at']}")
    elif escalation["eligible_at"]:
        lines.append(f"{'Escalation eligible hone ka waqt' if language == 'ur' else 'Escalation eligible from'}: {escalation['eligible_at']}")
    else:
        lines.append("Koi active escalation deadline available nahin." if language == "ur" else "No active escalation deadline is available.")
    lines.extend(f"{event['label']}: {event['at']}" for event in events)
    if not any(event["kind"] != "portal_view" for event in events):
        lines.append("Koi email tracking update available nahin." if language == "ur" else "No email tracking update is available.")
    if any(event["kind"] == "open_detected" for event in events):
        lines.append("Email open sirf tracking signal hai; yeh HOD ke complaint parhne ya review karne ka saboot nahin." if language == "ur" else
            "An email open is only a tracking signal; it does not confirm that the HOD read or reviewed the complaint.")
    return {"kind": "tracking", "source": "database", "language": language, "found": True, "answer": "\n".join(lines),
        "tracking": {"tracking_id": complaint.complaint_code, "status": complaint.status, "status_label": label,
                     "timestamp": timestamp,
                     "latest_update": latest_update, "escalation": escalation, "events": events, "details_path": path},
        "links": [{"label": "Full complaint details" if language == "en" else "Complaint ki full details", "path": path}]}
