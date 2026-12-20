"""Transactional escalation outbox and public milestones (no network calls)."""
from sqlalchemy import select
from auth import User
from guided import ComplaintUpdate, utc_now
from staff.models import EscalationEmail, ResendReceipt

PUBLIC_EVENTS = {
    "sent": ("hod_email_sent", "HOD notification email sent"),
    "delivered": ("hod_email_delivered", "HOD notification email delivered"),
    "opened": ("hod_email_open_detected", "HOD email open detected"),
    "viewed": ("hod_complaint_viewed", "HOD viewed your complaint"),
}


def public_event(db, job, kind):
    event_type, message = PUBLIC_EVENTS[kind]
    db.add(ComplaintUpdate(complaint_id=job.complaint_id, event_type=event_type, message=message))


def queue_email(db, complaint, event, alerts):
    # New escalations contain exactly the recorded designated recipient. Keep
    # the legacy selection stable for already-queued historical messages.
    intended = min(alerts, key=lambda alert: alert.recipient_id)
    recipient = db.get(User, intended.recipient_id)
    db.flush()
    db.add(EscalationEmail(complaint_id=complaint.id, escalation_event_id=event.id,
        alert_id=intended.id, recipient_id=recipient.id, recipient_email=recipient.email))


def record_hod_view(db, user, complaint):
    from staff.workflow import staff_complaints
    job = db.scalar(select(EscalationEmail).where(EscalationEmail.complaint_id == complaint.id).with_for_update())
    if (job is not None and job.viewed_at is None and user.role == "hod"
            and user.id == job.recipient_id and user.is_active
            and db.scalar(staff_complaints(user).with_only_columns(complaint.__class__.id).where(complaint.__class__.id == complaint.id)) is not None):
        job.viewed_at = utc_now()
        public_event(db, job, "viewed")


def apply_receipt(db, job, receipt):
    if receipt.processed_at is not None:
        return
    fields = {"email.delivered": "delivered_at", "email.opened": "opened_at",
              "email.bounced": "bounced_at", "email.failed": "failed_at"}
    field = fields[receipt.event_type]
    previous = getattr(job, field)
    if previous is None:
        setattr(job, field, receipt.occurred_at)
        if receipt.event_type in {"email.delivered", "email.opened"}:
            public_event(db, job, "delivered" if receipt.event_type == "email.delivered" else "opened")
    elif receipt.occurred_at < previous:
        # Keep earliest provider timestamps without emitting duplicate milestones.
        setattr(job, field, receipt.occurred_at)
    if receipt.failure_detail:
        job.last_error = receipt.failure_detail
    receipt.processed_at = utc_now()


def reconcile_receipts(db, job):
    if not job.provider_message_id:
        return
    rows = db.scalars(select(ResendReceipt).where(
        ResendReceipt.provider_message_id == job.provider_message_id,
        ResendReceipt.processed_at.is_(None)).order_by(ResendReceipt.occurred_at, ResendReceipt.event_id).with_for_update())
    for receipt in rows:
        apply_receipt(db, job, receipt)


def tracking_payload(db, complaint_id):
    job = db.scalar(select(EscalationEmail).where(EscalationEmail.complaint_id == complaint_id))
    if job is None:
        return None
    return {key: getattr(job, key) for key in ("status", "recipient_id", "provider_message_id", "attempts",
        "accepted_at", "delivered_at", "opened_at", "bounced_at", "failed_at", "viewed_at", "last_error")}
