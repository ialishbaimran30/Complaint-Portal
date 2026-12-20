import os
import smtplib
import ssl
import argparse
import traceback
from contextlib import redirect_stdout, redirect_stderr
from pathlib import Path
from datetime import timedelta, timezone
from email.message import EmailMessage

from sqlalchemy import select, func, or_
from fastapi import HTTPException

from auth import FRONTEND_ORIGIN, SessionLocal, User
from complaints import Complaint
from priority import escalation_hours
from guided import utc_now
from staff.models import StaffAlert, StaffCase
from staff.workflow import CLOSED, case_for, escalate


def flag_overdue():
    now = utc_now()

    with SessionLocal.begin() as db:
        query = (
            select(Complaint)
            .join(StaffCase)
            .where(
                Complaint.status.not_in(CLOSED),
                StaffCase.escalated_at.is_(None),
                StaffCase.screening == "eligible",
                StaffCase.accepted_at.is_not(None),
                or_(StaffCase.escalation_due_at <= now, StaffCase.escalation_due_at.is_(None)),
            )
            .with_for_update(of=Complaint, skip_locked=True)
        )

        for complaint in db.scalars(query):
            case = case_for(db, complaint)
            if case.escalation_due_at is None:
                case.escalation_due_at = case.accepted_at + timedelta(hours=escalation_hours(complaint))
            if case.escalation_due_at > now:
                continue
            try:
                escalate(
                    db,
                    complaint,
                    case,
                    None,
                    "Automatically escalated after Admin acceptance at the scheduled deadline.",
                )
            except HTTPException as error:
                # Routing failures are persisted/logged only when their state
                # changes by escalate(), while every tick still retries them.
                if error.status_code != 409:
                    raise


def send_pending_escalation_emails():
    host = os.getenv("UNIVOICE_SMTP_HOST")
    sender = os.getenv("UNIVOICE_SMTP_FROM")

    if not host or not sender:
        print("SMTP settings absent. Escalation emails are queued.")
        return

    port = int(os.getenv("UNIVOICE_SMTP_PORT", "587"))
    smtp_user = os.getenv("UNIVOICE_SMTP_USER")
    smtp_password = os.getenv("UNIVOICE_SMTP_PASSWORD")

    if smtp_user and not smtp_password:
        raise SystemExit("Set UNIVOICE_SMTP_PASSWORD for the configured SMTP user.")

    with SessionLocal() as db:
        pending = (
            select(StaffAlert.id)
            .join(User, User.id == StaffAlert.recipient_id)
            .where(
                StaffAlert.kind == "escalation",
                StaffAlert.email_sent_at.is_(None),
                User.role == "hod",
            )
            .order_by(StaffAlert.id)
            .limit(100)
        )
        alert_ids = list(db.scalars(pending))

    failed = 0

    for alert_id in alert_ids:
        try:
            with SessionLocal.begin() as db:
                alert = db.scalar(
                    select(StaffAlert)
                    .where(
                        StaffAlert.id == alert_id,
                        StaffAlert.email_sent_at.is_(None),
                    )
                    .with_for_update(skip_locked=True)
                )

                if alert is None:
                    continue

                recipient = db.get(User, alert.recipient_id)
                complaint = db.get(Complaint, alert.complaint_id)

                if recipient is None or recipient.role != "hod" or not recipient.is_active or complaint is None or complaint.status in CLOSED:
                    continue
                from staff.workflow import staff_complaints
                if db.scalar(staff_complaints(recipient).with_only_columns(Complaint.id).where(Complaint.id == complaint.id)) is None:
                    continue

                case_url = (
                    f"{FRONTEND_ORIGIN.rstrip('/')}/hod/complaints/{complaint.id}"
                )

                message = EmailMessage()
                message["From"] = sender
                message["To"] = recipient.email
                message["Subject"] = f"UniVoice escalation: {complaint.complaint_code}"
                message.set_content(
                    f"Complaint {complaint.complaint_code} was escalated.\n"
                    f"Open the protected case at {case_url}"
                )

                from email_service import send_smtp
                send_smtp(message)

                alert.email_sent_at = utc_now()

        except (OSError, smtplib.SMTPException):
            failed += 1

    if failed:
        raise SystemExit(f"{failed} escalation email(s) could not be sent and will be retried.")


def main():
    flag_overdue()
    send_pending_escalation_emails()


def next_delay():
    """Wake at the exact nearest future deadline; recheck new acceptances each second.

    Overdue routing gaps retry once/second. No minute-sized polling lateness is
    added. Database/OS availability and transaction latency still bound delivery.
    """
    now = utc_now()
    with SessionLocal() as db:
        due = db.scalar(select(func.min(StaffCase.escalation_due_at)).join(Complaint).where(
            StaffCase.screening == "eligible", StaffCase.escalated_at.is_(None),
            Complaint.status.not_in(CLOSED), StaffCase.escalation_due_at > now))
    if due and due.tzinfo is None:  # SQLite test aggregates omit the UTC offset.
        due = due.replace(tzinfo=timezone.utc)
    return max(.01, min(1., (due - now).total_seconds())) if due else 1.


async def deadline_worker():
    import asyncio
    import logging
    while True:
        try:
            await asyncio.to_thread(flag_overdue)  # Includes overdue restart catch-up.
            delay = await asyncio.to_thread(next_delay)
        except Exception:
            logging.getLogger(__name__).exception("Escalation worker failed; retrying")
            delay = 1.
        await asyncio.sleep(delay)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--log-file")
    parser.add_argument("--worker", action="store_true", help="Continuously process acceptance deadlines; catch up immediately on restart")
    args = parser.parse_args()
    if args.worker:
        import asyncio
        if args.log_file:
            with Path(args.log_file).open("a", encoding="utf-8") as output, redirect_stdout(output), redirect_stderr(output):
                asyncio.run(deadline_worker())
        else:
            asyncio.run(deadline_worker())
        raise SystemExit(0)
    if args.log_file:
        with Path(args.log_file).open("a", encoding="utf-8") as output, redirect_stdout(output), redirect_stderr(output):
            print(f"{utc_now().isoformat()} escalation sweep")
            try:
                main()
            except (Exception, SystemExit):
                traceback.print_exc()
                raise
    else:
        main()
