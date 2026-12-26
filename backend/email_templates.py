"""Account and authorized staff mail text; never embed identity or attachments."""
import os
from runtime_config import value
from urllib.parse import urlsplit
from auth import FRONTEND_ORIGIN


def frontend_url(path):
    base = (value('FRONTEND_URL') or value('UNIVOICE_PUBLIC_FRONTEND_URL') or FRONTEND_ORIGIN).rstrip('/')
    parsed = urlsplit(base)
    if (parsed.scheme not in {'http', 'https'} or not parsed.hostname or parsed.username
            or parsed.password or parsed.query or parsed.fragment or parsed.path not in {'', '/'}):
        raise ValueError('Invalid public frontend URL')
    return base + path


def escalation_message(db, complaint):
    from sqlalchemy import select
    from guided import GuidedSubmission, GuidedType
    from staff.models import StaffCase
    category = db.scalar(select(GuidedType.name).join(GuidedSubmission, GuidedSubmission.type_id == GuidedType.id)
                         .where(GuidedSubmission.complaint_id == complaint.id)) or 'Not specified'
    case = db.get(StaffCase, complaint.id)
    date = case.escalated_at.isoformat() if case and case.escalated_at else 'Not recorded'
    from priority import escalation_hours
    priority = 'Urgent' if escalation_hours(complaint) == 4 else 'Normal'
    submitted = complaint.created_at.isoformat() if complaint.created_at else 'Not recorded'
    # Anonymous free text can itself reveal identity: keep that text behind login.
    title = 'Confidential complaint (sign in to view title)' if complaint.is_anonymous else complaint.title
    return (f'UniVoice escalation: {complaint.complaint_code}',
            f'UniVoice | UET Lahore\n\nA complaint has been escalated for your attention.\n'
            f'Tracking ID: {complaint.complaint_code}\nTitle: {title}\nCategory: {category}\n'
            f'Priority: {priority}\nSubmission date: {submitted}\nEscalation date: {date}\n\nSign in to review the protected complaint:\n'
            f'{frontend_url(f"/hod/complaints/{complaint.id}")}\n\n'
            'Confidential: intended for the authorized HOD only. Do not forward this email.\n'
            'Descriptions, student account details, attachments and private notes are available only in the portal.')


def reminder_message(db,complaint,job):
    from priority import escalation_hours
    priority='Urgent' if escalation_hours(complaint)==4 else 'Normal/medium'
    title='Confidential complaint (sign in to view title)' if complaint.is_anonymous else complaint.title
    return (f'UniVoice attention required: {complaint.complaint_code}',
        'UniVoice | UET Lahore\n\nThis unresolved complaint requires attention. '
        'No meaningful status or progress update has been recorded for seven days.\n'
        f'Tracking ID: {complaint.complaint_code}\nTitle: {title}\nPriority: {priority}\n'
        f'Last meaningful update: {job.activity_at.isoformat()}\n\n'
        f'Sign in to review: {frontend_url(f"/hod/complaints/{complaint.id}")}\n\n'
        'Confidential: for the assigned authorized HOD only. Student account details, descriptions, '
        'attachments and private notes are available only in the portal. Do not forward.')
