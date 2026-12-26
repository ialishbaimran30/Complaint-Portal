import argparse
import traceback
from contextlib import redirect_stdout, redirect_stderr
from pathlib import Path
from datetime import timedelta, timezone

from sqlalchemy import select, func, or_
from fastapi import HTTPException

from auth import SessionLocal
from complaints import Complaint
from priority import escalation_hours
from guided import utc_now
from staff.models import StaffCase
from staff.workflow import CLOSED, case_for, escalate, escalation_available_at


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
                Complaint.status.in_(['submitted', 'accepted', 'escalated']),
                or_(Complaint.admin_response.is_(None), func.trim(Complaint.admin_response) == ''),
                StaffCase.reviewed_at.is_(None),
                StaffCase.resolved_at.is_(None),
            )
            .with_for_update(of=Complaint, skip_locked=True)
        )

        for complaint in db.scalars(query):
            case = case_for(db, complaint)
            case.escalation_due_at = escalation_available_at(case,complaint)
            if case.escalation_due_at > now:
                continue
            try:
                escalate(
                    db,
                    complaint,
                    case,
                    None,
                    "Automatically escalated because this urgent complaint reached its acceptance deadline." if escalation_hours(complaint)==4 else "Automatically escalated 24 hours after Admin acceptance without a progress response.",
                )
            except HTTPException as error:
                # Routing failures are persisted/logged only when their state
                # changes by escalate(), while every tick still retries them.
                if error.status_code != 409:
                    raise


def send_pending_escalation_emails():
    from staff.email_worker import send_pending
    send_pending()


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


async def _deadline_loop():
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


async def deadline_worker():
    import asyncio
    from staff.email_worker import run
    from staff.reminders import run as reminders
    await asyncio.gather(_deadline_loop(), run(), reminders())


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
