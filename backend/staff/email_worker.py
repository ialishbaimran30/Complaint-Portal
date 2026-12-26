"""Committed Brevo outbox; row locks, durable claims and conservative deduplication."""
import json
import logging
from datetime import timedelta, timezone
from sqlalchemy import select, or_, update
from auth import SessionLocal, User
from complaints import Complaint
from guided import utc_now
from priority import escalation_hours
from staff.models import EscalationEmail, StaffAlert, StaffCase
from staff.workflow import staff_complaints, unanswered
from staff.email_tracking import public_event
from email_service import send_email, failure_code, EmailDeliveryError
from email_templates import escalation_message


def _due(case, complaint):
    if not case or not case.accepted_at: return None
    stamp=case.accepted_at
    if stamp.tzinfo is None: stamp=stamp.replace(tzinfo=timezone.utc)
    due=case.escalation_due_at or stamp+timedelta(hours=escalation_hours(complaint))
    return due.replace(tzinfo=timezone.utc) if due.tzinfo is None else due


def _eligible(db, job, stamp):
    complaint=db.scalar(select(Complaint).where(Complaint.id==job.complaint_id).with_for_update())
    case=db.get(StaffCase,job.complaint_id)
    if not complaint or not unanswered(complaint,case):
        job.status,job.last_error='cancelled','complaint_answered_or_closed'
        return None
    if not case or case.screening != 'eligible' or not case.escalated_at:
        job.last_error='accepted_escalation_required'
        job.next_attempt_at=stamp+timedelta(minutes=5)
        return None
    due=_due(case,complaint)
    if due is None:
        job.last_error='confirmed_acceptance_required'
        job.next_attempt_at=stamp+timedelta(minutes=5)
        return None
    if stamp < due:
        job.next_attempt_at=due
        return None
    recipient=db.get(User,job.recipient_id)
    if (not recipient or not recipient.is_active or recipient.role!='hod'
        or db.scalar(staff_complaints(recipient).with_only_columns(Complaint.id).where(Complaint.id==complaint.id)) is None):
        job.last_error='recipient_not_authorized'
        job.next_attempt_at=stamp+timedelta(minutes=5)
        return None
    return complaint,recipient


def deliver_jobs(model, eligible, message, sent=None):
    """Shared durable claim/retry sender for escalation notices and reminders."""
    with SessionLocal.begin() as db:
        # Never automatically resend a potentially accepted request after a crash.
        db.execute(update(model).where(model.status=='sending',
            model.lease_until<=utc_now()).values(status='delivery_uncertain',last_error='worker_interrupted_outcome_unknown'))
    for _ in range(100):
        stamp=utc_now()
        with SessionLocal.begin() as db:
            job=db.scalar(select(model).where(model.status.in_(['queued','retry']),
                or_(model.next_attempt_at.is_(None),model.next_attempt_at<=stamp))
                .order_by(model.created_at).with_for_update(skip_locked=True).limit(1))
            if job is None: return
            alert=db.get(StaffAlert,job.alert_id) if getattr(job,'alert_id',None) else None
            if alert and alert.email_sent_at:
                job.status,job.accepted_at='sent',alert.email_sent_at
                continue
            context=eligible(db,job,stamp)
            if context is None: continue
            complaint,recipient=context
            if not job.payload_json:
                try: subject,body=message(db,complaint,job)
                except ValueError:
                    job.last_error='invalid_public_frontend_url'
                    job.next_attempt_at=stamp+timedelta(minutes=5)
                    continue
                job.recipient_email=recipient.email
                job.payload_json=json.dumps({'recipient':recipient.email,'subject':subject,'body':body})
            if job.recipient_email != recipient.email:
                job.status,job.last_error='delivery_uncertain','recipient_changed_requires_review'
                continue
            job.status='sending'
            job.attempts+=1
            job.first_attempt_at=job.first_attempt_at or stamp
            job.lease_until=stamp+timedelta(minutes=5)
            identity=job.id
        with SessionLocal.begin() as db:
            job=db.scalar(select(model).where(model.id==identity).with_for_update())
            # Lock and recheck the complaint immediately before the HTTP request.
            # A concurrent HOD action cannot commit a response during this send.
            if eligible(db,job,utc_now()) is None:
                if job.status=='sending': job.status='retry'
                continue
            payload=json.loads(job.payload_json)
            try:
                result=send_email(payload['recipient'],payload['subject'],payload['body'],idempotency_key=job.id)
            except Exception as error:
                code=failure_code(error)
                retryable=isinstance(error,EmailDeliveryError) and (error.retryable or code in {'brevo_not_configured','brevo_http_400','brevo_http_401','brevo_http_403','brevo_http_422'})
                job.status='retry' if retryable else 'delivery_uncertain'
                job.last_error=code
                delay=max(getattr(error,'retry_after',60),min(3600,60*2**min(job.attempts-1,6)))
                job.next_attempt_at=utc_now()+timedelta(seconds=delay)
                logging.getLogger(__name__).warning('Complaint mail failed (%s); queue=%s state=%s',code,model.__tablename__,job.status)
                continue
            job.status,job.accepted_at,job.last_error='sent',utc_now(),None
            job.provider_message_id=result.get('message_id') if isinstance(result,dict) else None
            if getattr(job,'alert_id',None):
                db.get(StaffAlert,job.alert_id).email_sent_at=job.accepted_at
            if sent: sent(db,job)


def send_pending():
    deliver_jobs(EscalationEmail,_eligible,lambda db,c,j:escalation_message(db,c),
                 lambda db,j:public_event(db,j,'sent'))


async def run():
    import asyncio, os
    while True:
        try:
            if os.getenv('UNIVOICE_ESCALATION_EMAIL_ENABLED','false').lower()=='true':
                await asyncio.to_thread(send_pending)
        except Exception as error:
            logging.getLogger(__name__).error('Escalation email worker failed (%s)',type(error).__name__)
        await asyncio.sleep(5)
