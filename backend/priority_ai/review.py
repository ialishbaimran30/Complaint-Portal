"""Authorized backend-only priority review; no portal controls or chat mutations."""
from sqlalchemy import select
from fastapi import HTTPException
from auth import User
from complaints import Complaint
from priority_ai.models import ComplaintPriority, PriorityAudit
from staff.models import StaffCase
from staff.workflow import staff_complaints, unanswered
from guided import utc_now
from datetime import timedelta
from text_limits import validate_words


def scope(user):
    if not user.is_active or user.role not in {'admin','hod'}:raise HTTPException(403,'Active staff reviewer required')
    return staff_complaints(user)


def review(db,user,identity,level,reason):
    complaint=db.scalar(scope(user).where(Complaint.id==identity).with_for_update(of=Complaint))
    if complaint is None:raise HTTPException(404,'Complaint not found')
    if level not in {'urgent','normal'} or not reason.strip():raise HTTPException(422,'Priority and non-blank correction reason required')
    validate_words(reason,'Correction reason')
    row=db.get(ComplaintPriority,identity)
    if row is None:
        row=ComplaintPriority(complaint_id=identity,ai_priority_reason='Not classified',priority_review_status='not_classified')
        db.add(row)
    old=row.priority_override or row.priority_level
    chosen='HIGH' if level=='urgent' else 'MEDIUM'
    stamp=utc_now()
    db.add(PriorityAudit(complaint_id=identity,reviewed_by=user.id,reviewed_at=stamp,previous_priority=old,new_priority=chosen,reason=reason.strip()))
    row.priority_override,row.reviewed_by,row.reviewed_at,row.override_reason=chosen,user.id,stamp,reason.strip()
    row.priority_review_status='reviewed'
    case=db.get(StaffCase,identity)
    if case and case.accepted_at and not case.escalated_at and unanswered(complaint,case):
        case.escalation_due_at=case.accepted_at if level=='urgent' else case.accepted_at+timedelta(hours=24)
    # Original AI label, score, explanation/version and all previous audits stay intact.


if __name__=='__main__':
    import argparse
    from getpass import getpass
    from auth import SessionLocal,password_hasher
    parser=argparse.ArgumentParser();parser.add_argument('--reviewer',required=True)
    commands=parser.add_subparsers(dest='command',required=True)
    commands.add_parser('list')
    change=commands.add_parser('set');change.add_argument('complaint_id',type=int);change.add_argument('level',choices=['urgent','normal']);change.add_argument('--reason',required=True)
    args=parser.parse_args()
    try:
        with SessionLocal.begin() as db:
            user=db.scalar(select(User).where(User.email==args.reviewer.lower()))
            password=getpass('Current staff password: ')
            if not user or not password_hasher.verify(password,user.password_hash):raise SystemExit('Staff authentication failed')
            if args.command=='list':
                query=scope(user).join(ComplaintPriority).where(ComplaintPriority.priority_review_status.in_(('pending','not_classified')))
                for complaint in db.scalars(query):print(complaint.complaint_code,complaint.id)
            else:
                review(db,user,args.complaint_id,args.level,args.reason)
                print('Internal correction recorded with audit history; scheduler uses updated eligibility.')
    except HTTPException as error:raise SystemExit(error.detail)
