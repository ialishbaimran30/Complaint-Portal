from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from auth import User, get_current_user, get_db, require_frontend_origin
from complaints import Complaint
from text_limits import validate_words
from guided import (
    ComplaintAttachment,
    GuidedType,
    UPLOAD_DIR,
    complaint_detail_payload,
    serialize_complaint,
    utc_now,
)
from staff.models import StaffAlert, StaffCase, StaffEvent
from staff.presentation import (
    ACTION_LABELS,
    ALERT_LABELS,
    NOTE_REQUIRED,
    SCREENING_LABELS,
    action_fields,
    options,
    workspace_metadata,
)
from staff.workflow import (
    CLOSED,
    STATUS_LABELS,
    case_for,
    change_status,
    escalate,
    find_complaint,
    record_event,
    staff_complaints,
    screen_complaint,
    escalation_available_at,
    escalation_eligible,
)


router = APIRouter(prefix="/api/staff", tags=["Staff"])


class CaseAction(BaseModel):
    action: Literal[
        "approve", "reject", "status",
        "escalate", "in_progress", "resolve",
    ]
    note: str = Field(default="", max_length=3000)
    value: str = Field(default="", max_length=120)


ACTION_ROLES = {
    "approve": "admin",
    "reject": "admin",
    "status": "admin",
    "escalate": "admin",
    "in_progress": "hod",
    "resolve": "hod",
}


def staff_user(user: User = Depends(get_current_user)):
    if user.role not in ("admin", "hod"):
        raise HTTPException(403, "Staff account required.")
    return user


def departments(db):
    guided_departments = db.scalars(
        select(GuidedType.department).where(GuidedType.is_active)
    )
    hod_departments = db.scalars(
        select(User.department).where(
            User.role == "hod",
            User.department.is_not(None),
        )
    )
    return sorted(set(guided_departments) | set(hod_departments))


def case_fields(complaint, case):
    screening = case.screening if case else "pending"
    return {
        "screening": screening,
        "screening_label": SCREENING_LABELS[screening],
        "status_label": STATUS_LABELS.get(complaint.status, complaint.status),
        "escalated_at": case.escalated_at if case else None,
        "reviewed_at": case.reviewed_at if case else None,
        "resolved_at": case.resolved_at if case else None,
        "is_anonymous": complaint.is_anonymous,
        "accepted_at": case.accepted_at if case else None,
        "escalation_available_at": escalation_available_at(case, complaint),
        "can_escalate": escalation_eligible(complaint, case),
    }


@router.get("/workspace")
def workspace(user: User = Depends(staff_user)):
    return {
        "user": {"email": user.email, "role": user.role},
        **workspace_metadata(user),
    }


@router.get("/dashboard")
def dashboard(
    db: Session = Depends(get_db),
    user: User = Depends(staff_user),
):
    visible = (
        staff_complaints(user)
        .with_only_columns(
            Complaint.status,
            StaffCase.escalated_at,
            StaffCase.reviewed_at,
        )
        .subquery()
    )

    totals = select(
        func.count(),
        func.count().filter(visible.c.status == "submitted"),
        func.count().filter(
            visible.c.reviewed_at.is_(None),
            visible.c.status.not_in(CLOSED),
        ),
        func.count().filter(visible.c.status == "resolved"),
        func.count().filter(visible.c.escalated_at.is_not(None)),
    ).select_from(visible)

    total, submitted, unreviewed, resolved, escalated = db.execute(totals).one()

    cards = {
        "Total complaints": total,
        "Resolved": resolved,
        "Escalated": escalated,
    }

    if user.role == "admin":
        cards["Submitted"] = submitted
    else:
        cards["Awaiting staff review"] = unreviewed

    return {
        "cards": [
            {"label": label, "value": value}
            for label, value in cards.items()
        ]
    }


@router.get("/complaints")
def complaints(
    q: str = Query("", max_length=100),
    status: str = "",
    department: str = "",
    escalated: bool = False,
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    user: User = Depends(staff_user),
):
    query = staff_complaints(user)
    keyword = q.strip()

    if keyword:
        query = query.where(
            or_(
                Complaint.title.icontains(keyword, autoescape=True),
                Complaint.complaint_code.icontains(keyword, autoescape=True),
            )
        )

    if status:
        query = query.where(Complaint.status == status)

    if department and user.role != 'admin':
        query = query.where(
            or_(
                Complaint.assigned_to == department,
                Complaint.department == department,
            )
        )

    if escalated:
        query = query.where(StaffCase.escalated_at.is_not(None))

    total = db.scalar(select(func.count()).select_from(query.subquery()))

    rows = db.execute(
        query.add_columns(StaffCase)
        .order_by(Complaint.updated_at.desc().nulls_last(), Complaint.id.desc())
        .offset(offset)
        .limit(limit)
    ).all()

    return {
        "total": total,
        "limit": limit,
        "offset": offset,
        "filters": {
            "departments": options({name: name for name in departments(db)}),
            "statuses": options(STATUS_LABELS),
        },
        "items": [
            {**serialize_complaint(complaint), **case_fields(complaint, case)}
            for complaint, case in rows
        ],
    }


@router.get("/complaints/{complaint_id}")
def details(
    complaint_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(staff_user),
):
    from staff.routing import blocker
    complaint = find_complaint(db, user, complaint_id)
    payload = complaint_detail_payload(db, complaint)

    if complaint.is_anonymous:
        payload["attachments"] = []
    else:
        for attachment in payload["attachments"]:
            attachment["preview_url"] = f"/api/staff/attachments/{attachment['id']}"

    case = db.get(StaffCase, complaint.id)
    events = db.scalars(
        select(StaffEvent)
        .where(StaffEvent.complaint_id == complaint.id)
        .where(StaffEvent.kind != "critical_priority", ~StaffEvent.kind.like("priority%"))
        .order_by(StaffEvent.id.desc())
    )

    return {
        **payload,
        **case_fields(complaint, case),
        "available_actions": action_fields(user, complaint, case, departments(db), blocker(db, complaint, case) if user.role == 'admin' else None),
        "action_url": f"/api/staff/complaints/{complaint.id}/actions",
        "staff_history": [
            {
                "id": event.id,
                "kind": event.kind,
                "label": ACTION_LABELS.get(event.kind, event.kind),
                "note": event.note,
                "created_at": event.created_at,
            }
            for event in events
        ],
    }


@router.get("/attachments/{attachment_id}")
def evidence(
    attachment_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(staff_user),
):
    attachment = db.get(ComplaintAttachment, attachment_id)

    if attachment is None:
        raise HTTPException(404, "Evidence not found.")

    complaint = find_complaint(db, user, attachment.complaint_id)
    path = UPLOAD_DIR / attachment.stored_filename

    if complaint.is_anonymous or not path.is_file():
        raise HTTPException(404, "Evidence not found.")

    return FileResponse(
        path,
        media_type=attachment.content_type,
        filename=attachment.original_filename,
    )


@router.post(
    "/complaints/{complaint_id}/actions",
    dependencies=[Depends(require_frontend_origin)],
)
def apply_action(
    complaint_id: int,
    data: CaseAction,
    db: Session = Depends(get_db),
    user: User = Depends(staff_user),
):
    action = data.action
    note = data.note.strip()
    validate_words(note, "Rejection reason" if action == "reject" else "Staff note")

    if ACTION_ROLES[action] != user.role:
        raise HTTPException(403, "This account cannot perform that action.")
    if action == "status":
        raise HTTPException(403, "Admin progress editing is disabled. Only authorized HOD workflow actions may change complaint progress.")

    complaint = find_complaint(db, user, complaint_id, lock=True)
    case = case_for(db, complaint)

    if complaint.status in CLOSED:
        raise HTTPException(409, "This complaint is closed.")

    if action in NOTE_REQUIRED and not note:
        raise HTTPException(422, "Enter a note for this action.")

    if action in ("approve", "reject"):
        message = screen_complaint(db, user, complaint, case, action, note)
        db.commit()
        return {"message": message}

    elif action == "escalate":
        if case.escalated_at is not None:
            return {"message": "Complaint is already escalated."}

        escalate(db, complaint, case, user, note or "Escalated after Admin acceptance at the scheduled deadline.")
        db.commit()
        return {"message": "Escalation recorded."}

    elif action in ("in_progress", "resolve"):
        if case.screening != "eligible" or complaint.status not in {"submitted", "escalated", "in_progress", "awaiting_review"}:
            raise HTTPException(409, "Only accepted, open complaints can be processed by the HOD.")
        if action == "in_progress":
            if complaint.status == "in_progress":
                return {"message": "Complaint is already In Progress."}
            change_status(db, complaint, "in_progress", "Complaint marked In Progress by the HOD.")
            note = note or "Marked In Progress by HOD."
        else:
            case.resolved_at = utc_now()
            change_status(db, complaint, "resolved", "Complaint resolved by the HOD.")
            note = note or "Resolved by HOD."

    record_event(db, complaint, user, action, note or ACTION_LABELS[action])
    db.commit()
    return {"message": "Complaint updated."}


@router.get("/alerts")
def alerts(
    db: Session = Depends(get_db),
    user: User = Depends(staff_user),
):
    rows = db.execute(
        select(StaffAlert, Complaint.complaint_code)
        .join(Complaint)
        .where(StaffAlert.recipient_id == user.id)
        .where(StaffAlert.kind != "critical_priority")
        .where(StaffAlert.complaint_id.in_(staff_complaints(user).with_only_columns(Complaint.id)))
        .order_by(StaffAlert.id.desc())
        .limit(30)
    )

    return [
        {
            "id": alert.id,
            "complaint_id": alert.complaint_id,
            "code": code,
            "kind": alert.kind,
            "label": ALERT_LABELS[alert.kind],
            "path": f"/{user.role}/complaints/{alert.complaint_id}",
            "created_at": alert.created_at,
        }
        for alert, code in rows
    ]
