"""Seven-day inactivity reminders, separate from acceptance-based portal routing."""
import asyncio
import logging
import os
from datetime import timedelta, timezone
from sqlalchemy import func, select
from auth import SessionLocal, User
from complaints import Complaint
from guided import ComplaintUpdate, utc_now
from staff.models import ComplaintReminderEmail, EscalationEmail, EscalationRecipient, StaffCase, StaffEvent

# Reads, acknowledgements, routing, escalation, mail events and private notes
# do not represent progress. Repeated no-op status actions create no new event.
PROGRESS_EVENTS=('approve','in_progress','status','review','action','resolve','reopen')
PUBLIC_PROGRESS=('accepted','in_progress','awaiting_review','resolved','reopened')


def aware(stamp):
    return stamp.replace(tzinfo=timezone.utc) if stamp and stamp.tzinfo is None else stamp


def last_activity(db, complaint, case):
    staff=db.scalar(select(func.max(StaffEvent.created_at)).where(
        StaffEvent.complaint_id==complaint.id,StaffEvent.kind.in_(PROGRESS_EVENTS)))
    public=db.scalar(select(func.max(ComplaintUpdate.created_at)).where(
        ComplaintUpdate.complaint_id==complaint.id,ComplaintUpdate.event_type.in_(PUBLIC_PROGRESS)))
    return max(aware(value) for value in (case.accepted_at,case.reviewed_at,staff,public) if value is not None)


def recipient(db, complaint):
    from staff.workflow import staff_complaints
    recorded=db.get(EscalationRecipient,complaint.id)
    if recorded:
        users=[db.get(User,recorded.recipient_id)]
    else:
        historical_recipient=db.scalar(select(EscalationEmail.recipient_id).where(EscalationEmail.complaint_id==complaint.id))
        # Preserve historical department assignment/access without selecting an
        # arbitrary HOD. Ambiguous legacy recipients need operator attention.
        users=[db.get(User,historical_recipient)] if historical_recipient else list(db.scalars(select(User).where(User.role=='hod',User.is_active.is_(True))))
    allowed=[user for user in users if user and user.is_active and user.role=='hod' and
        db.scalar(staff_complaints(user).with_only_columns(Complaint.id).where(Complaint.id==complaint.id)) is not None]
    return allowed[0] if len(allowed)==1 else None


def eligible(db, job, stamp):
    # The same complaint lock is used by workflow actions: recheck under lock
    # immediately before sending, including a concurrent resolution/progress.
    complaint=db.scalar(select(Complaint).where(Complaint.id==job.complaint_id).with_for_update())
    case=db.get(StaffCase,job.complaint_id)
    if not complaint or complaint.status in {'resolved','rejected'} or not case or case.resolved_at or case.screening!='eligible' or not case.accepted_at:
        job.status,job.last_error='cancelled','complaint_closed_or_not_accepted'
        return None
    activity=last_activity(db,complaint,case)
    if activity!=aware(job.activity_at):
        job.status,job.last_error='cancelled','meaningful_progress_rescheduled_reminder'
        return None
    if stamp < aware(job.due_at):
        job.next_attempt_at=job.due_at
        return None
    hod=recipient(db,complaint)
    if not hod or hod.id!=job.recipient_id:
        job.last_error='assigned_recipient_unavailable'
        job.next_attempt_at=stamp+timedelta(minutes=5)
        return None
    return complaint,hod


def queue_due():
    stamp=utc_now()
    with SessionLocal.begin() as db:
        rows=db.scalars(select(Complaint).join(StaffCase).where(
            StaffCase.screening=='eligible',StaffCase.accepted_at.is_not(None),
            StaffCase.resolved_at.is_(None),
            Complaint.status.not_in(('resolved','rejected'))).with_for_update(of=Complaint,skip_locked=True))
        for complaint in rows:
            case=db.get(StaffCase,complaint.id)
            activity=last_activity(db,complaint,case)
            due=activity+timedelta(days=7)
            if stamp<due:continue
            if db.scalar(select(ComplaintReminderEmail.id).where(
                ComplaintReminderEmail.complaint_id==complaint.id,ComplaintReminderEmail.activity_at==activity)):
                continue
            hod=recipient(db,complaint)
            if not hod:continue  # Portal routing handles its Admin-only blocker.
            db.add(ComplaintReminderEmail(complaint_id=complaint.id,recipient_id=hod.id,
                recipient_email=hod.email,activity_at=activity,due_at=due))


def send_pending():
    from staff.email_worker import deliver_jobs
    from email_templates import reminder_message
    deliver_jobs(ComplaintReminderEmail,eligible,reminder_message)


def sweep():
    queue_due()
    send_pending()


async def run():
    while True:
        try:
            if os.getenv('UNIVOICE_REMINDER_EMAIL_ENABLED','false').lower()=='true':
                await asyncio.to_thread(sweep)
        except Exception as error:
            logging.getLogger(__name__).error('Inactivity reminder worker failed (%s)',type(error).__name__)
        await asyncio.sleep(5)


if __name__=='__main__':
    sweep()
