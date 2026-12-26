from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, WebSocket
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from auth import User, get_current_user, get_db, require_frontend_origin
from complaints import Complaint
from text_limits import validate_words
from guided import ComplaintUpdate, serialize_complaint
from staff.models import AdminComplaintRead, AdminDashboardRemoval, AdminRoutingRead, EscalationRoutingIssue, StaffAlert, StaffAlertRead, StaffCase, StaffEvent
from staff.routes import CaseAction, apply_action, case_fields, departments, details
from staff.workflow import (CLOSED, acknowledged, case_for, find_complaint, record_event,
                            require_opened, require_review_sequence, screen_complaint, staff_complaints)
from realtime import stream_snapshots

router = APIRouter(prefix="/api/admin-inbox", tags=["Admin inbox"])

READ_FILTERS = {"all": "All", "read": "Read", "unread": "Unread"}
ReadFilter = Literal["all", "read", "unread"]

TABS = {
    "all": "All Complaints",
    "escalated": "Escalated",
    "resolved": "Resolved",
    "rejected": "Rejected",
}
Tab = Literal["all", "pending", "open", "escalated", "resolved", "rejected"]
ORDER = (Complaint.created_at.desc().nulls_last(), Complaint.id.desc())
COPY = {
    "brand": "UniVoice", "heading": "Complaints", "logout": "Sign out",
    "search": "Search by title or tracking ID", "department": "Department",
    "all_departments": "All departments", "filter": "Apply filters",
    "tracking": "Tracking ID", "complaint": "Complaint", "status": "Status",
    "screening": "Screening", "received": "Received", "empty": "No complaints match this view.",
    "previous": "Previous", "next": "Next", "loading": "Loading…",
    "anon": "Anonymous", "progress": "Complaint progress", "evidence": "Evidence",
    "history": "Case history", "details": "Complaint details", "actions": "Actions",
    "acknowledge": "Acknowledge", "accept": "Accept", "reject": "Reject",
    "note": "Staff note", "reason": "Reason for rejection", "save": "Save",
    "cancel": "Cancel", "choose": "Choose an option", "escalated": "Escalated",
    "filed_by": "Filed by", "unknown_student": "Student details unavailable",
    "anonymous_student": "This complaint was submitted anonymously.",
    "not_provided": "Not provided", "current_status": "Current status",
    "acknowledge_complaint": "Acknowledge complaint", "screening_decision": "Screening decision",
    "description": "Description", "date_time": "Date & time",
    "read": "Read", "unread": "Unread", "read_filter": "Read status",
    "select_page": "Select eligible complaints on this page",
    "select_complaint": "Select complaint", "selected": "selected",
    "confirm_reject": "Confirm Rejection",
}


def admin_user(user: User = Depends(get_current_user)):
    if user.role != "admin":
        raise HTTPException(403, "Admin account required.")
    return user


PROFILE_FIELDS = (
    ("full_name", "Full name"),
    ("email", "University email"),
    ("student_id", "Student ID"),
    ("department", "Department"),
    ("program", "Program"),
    ("phone_number", "Phone number"),
)


def complaint_submitter(db, complaint_id):
    profile_columns = [getattr(User, name) for name, _ in PROFILE_FIELDS]
    profile = db.execute(
        select(*profile_columns)
        .select_from(User)
        .join(Complaint, Complaint.user_id == User.id)
        .where(Complaint.id == complaint_id, Complaint.is_anonymous.is_(False))
    ).mappings().one_or_none()
    if profile is None:
        return None
    return [
        {"key": key, "label": label, "value": profile[key]}
        for key, label in PROFILE_FIELDS
    ]


def tab_filters():
    return {
        "all": Complaint.id.is_not(None),
        "escalated": StaffCase.escalated_at.is_not(None),
        "resolved": Complaint.status == "resolved",
        "rejected": Complaint.status == "rejected",
    }


def read_by(admin_id):
    return select(AdminComplaintRead.complaint_id).where(
        AdminComplaintRead.admin_id == admin_id,
        AdminComplaintRead.complaint_id == Complaint.id,
    ).correlate(Complaint).exists()


def admin_status(complaint, case):
    if complaint.status == "submitted":
        return "Accepted" if case and case.screening == "eligible" else "Pending review"
    return case_fields(complaint, case)["status_label"]


def dashboard_complaints(user):
    hidden = select(AdminDashboardRemoval.complaint_id).where(
        AdminDashboardRemoval.complaint_id == Complaint.id).correlate(Complaint).exists()
    return staff_complaints(user).where(~hidden)


def live_snapshot(db, user):
    from staff.routing import issues
    ack = select(StaffEvent.id).where(StaffEvent.complaint_id == Complaint.id,
                StaffEvent.kind == "acknowledge").correlate(Complaint).exists()
    rows = db.execute(dashboard_complaints(user).add_columns(StaffCase, read_by(user.id).label("is_read"), ack)
                      .order_by(*ORDER))
    items = [{"id": complaint.id, "status": complaint.status, "is_read": is_read,
              "title": complaint.title, "complaint_code": complaint.complaint_code,
              "created_at": complaint.created_at.isoformat() if complaint.created_at else None,
              "updated_at": complaint.updated_at.isoformat() if complaint.updated_at else None,
              "screening": case.screening if case else "pending",
              "accepted_at": case.accepted_at.isoformat() if case and case.accepted_at else None,
              "escalated": bool(case and case.escalated_at), "acknowledged": is_acknowledged}
             for complaint, case, is_read, is_acknowledged in rows]
    routing = issues(db, user)
    notifications = [{**item, 'notification_id': f"complaint:{item['id']}", 'kind': 'complaint'} for item in items]
    notifications += [{'id': item['complaint_id'], 'complaint_code': item['complaint_code'],
        'notification_id': f"routing:{item['complaint_id']}", 'kind': 'routing', 'title': item['message'],
        'created_at': item['changed_at'], 'is_read': item['is_read']} for item in routing]
    visible={item['id']:item for item in items}
    for alert in db.scalars(select(StaffAlert).where(StaffAlert.recipient_id==user.id,
            StaffAlert.kind=='admin_escalation')):
        if alert.complaint_id in visible:
            notifications.append({**visible[alert.complaint_id],
                'notification_id':f'alert:{alert.id}','kind':'escalation',
                'created_at':alert.created_at.isoformat(),'is_read':db.get(StaffAlertRead,(alert.id,user.id)) is not None})
    notifications.sort(key=lambda item: item['created_at'] or '', reverse=True)
    return {"items": items, "routing_issues": routing, 'notifications': notifications,
            'unread_count': sum(not item['is_read'] for item in notifications), "counts": {"all": len(items),
            "escalated": sum(item["escalated"] for item in items),
            "resolved": sum(item["status"] == "resolved" for item in items),
            "rejected": sum(item["status"] == "rejected" for item in items)}}


@router.websocket("/live")
async def live_inbox(websocket: WebSocket):
    await stream_snapshots(websocket, "admin", live_snapshot, "admin_inbox")


def search_query(user, keyword, department, read="all"):
    query = dashboard_complaints(user).select_from(Complaint)
    if read != "all":
        read_status = read_by(user.id)
        query = query.where(read_status if read == "read" else ~read_status)
    if keyword.strip():
        query = query.where(or_(
            Complaint.title.icontains(keyword.strip(), autoescape=True),
            Complaint.complaint_code.icontains(keyword.strip(), autoescape=True),
        ))
    # Ignore obsolete department filters from cached Admin URLs/clients.
    return query


@router.get("/complaints")
def inbox(
    tab: Tab = "all", q: str = Query("", max_length=100), read: ReadFilter = "all",
    department: str = Query("", max_length=120), offset: int = Query(0, ge=0),
    limit: int = Query(15, ge=1, le=50), user: User = Depends(admin_user),
    db: Session = Depends(get_db),
):
    from staff.routing import issues
    conditions = tab_filters()
    tab = tab if tab in conditions else "all"  # Preserve legacy pending/open URLs.
    query = search_query(user, q, department, read)
    counts = db.execute(dashboard_complaints(user).with_only_columns(
        *(func.count().filter(condition) for condition in conditions.values()),
        maintain_column_froms=True,
    )).one()
    counts_by_tab = dict(zip(conditions, counts))
    filtered = query.where(conditions[tab])
    total = db.scalar(select(func.count()).select_from(filtered.subquery()))
    offset = min(offset // limit * limit, ((total - 1) // limit) * limit) if total else 0
    rows = db.execute(filtered.add_columns(StaffCase, read_by(user.id).label("is_read"))
                      .order_by(*ORDER).offset(offset).limit(limit))
    return {
        "routing_issues": issues(db, user),
        "copy": COPY, "user": {"email": user.email}, "offset": offset,
        "limit": limit, "total": total, "departments": departments(db),
        "read_filters": [{"id": key, "label": label} for key, label in READ_FILTERS.items()],
        "tabs": [{"id": key, "label": label, "count": counts_by_tab[key]}
                 for key, label in TABS.items()],
        "items": [
            {
                **serialize_complaint(complaint),
                **case_fields(complaint, case),
                "is_read": is_read,
                "status_label": admin_status(complaint, case),
                "is_acknowledged": acknowledged(db, complaint.id),
                "can_select": complaint.status not in CLOSED
                and (case is None or case.screening == "pending"),
                "can_screen": bool(is_read and acknowledged(db, complaint.id)
                and complaint.status not in CLOSED and (case is None or case.screening == "pending")),
            }
            for complaint, case, is_read in rows
        ],
    }


@router.get("/complaints/{complaint_id}")
def case_detail(
    complaint_id: int, tab: Tab = "all", q: str = Query("", max_length=100),
    read: ReadFilter = "all",
    department: str = Query("", max_length=120), user: User = Depends(admin_user),
    db: Session = Depends(get_db),
):
    tab = tab if tab in TABS else "all"
    payload = details(complaint_id, db=db, user=user)
    events = {event["kind"]: event for event in reversed(payload["staff_history"])}
    actions = []
    pending = {action["action"] for action in payload["available_actions"]}
    was_acknowledged = "acknowledge" in events
    if "approve" in pending:
        if "acknowledge" not in events:
            actions.append({"action": "acknowledge", "label": COPY["acknowledge_complaint"]})
        actions.extend((
            {"action": "approve", "label": COPY["accept"], "enabled": was_acknowledged},
            {"action": "reject", "label": COPY["reject"], "note_required": True, "enabled": was_acknowledged},
        ))
    actions += [action for action in payload["available_actions"]
                if action["action"] not in {"approve", "reject"}]

    ordered = (
        search_query(user, q, department, read).where(tab_filters()[tab])
        .with_only_columns(
            Complaint.id.label("id"), func.row_number().over(order_by=ORDER).label("position"),
            func.count().over().label("total"),
            func.lag(Complaint.id).over(order_by=ORDER).label("previous_id"),
            func.lead(Complaint.id).over(order_by=ORDER).label("next_id"),
            maintain_column_froms=True,
        ).subquery()
    )
    position = db.execute(select(ordered).where(ordered.c.id == complaint_id)).mappings().first()
    progress = [{"label": "Submitted", "at": payload["created_at"]}]
    for kind, label in (
        ("acknowledge", "Acknowledged"), ("approve", "Accepted"),
        ("assign", "Assigned"), ("escalation", "Escalated"), ("resolve", "Resolved"), ("reject", "Rejected"),
    ):
        if kind in events:
            progress.append({"label": label, "at": events[kind]["created_at"]})
    progress.sort(key=lambda step: step["at"].isoformat() if hasattr(step["at"], "isoformat")
                  else (step["at"] or ""))
    mark_read(complaint_id, user=user, db=db)
    complaint = db.get(Complaint, complaint_id)
    return {
        **payload, "copy": COPY, "user": {"email": user.email}, "actions": actions,
        "status_label": admin_status(complaint, db.get(StaffCase, complaint_id)),
        "progress": progress, "position": dict(position) if position else None,
        "submitter": None if payload["is_anonymous"] else complaint_submitter(db, complaint_id),
        "is_read": True,
        "action_url": f"/api/admin-inbox/complaints/{complaint_id}/actions",
    }


@router.post("/complaints/{complaint_id}/read", dependencies=[Depends(require_frontend_origin)])
def mark_read(complaint_id: int, user: User = Depends(admin_user), db: Session = Depends(get_db)):
    find_complaint(db, user, complaint_id, lock=True)
    db.execute(insert(AdminComplaintRead).values(
        admin_id=user.id, complaint_id=complaint_id,
    ).on_conflict_do_nothing())
    for identity in db.scalars(select(StaffAlert.id).where(StaffAlert.recipient_id==user.id,
            StaffAlert.complaint_id==complaint_id,StaffAlert.kind=='admin_escalation')):
        db.execute(insert(StaffAlertRead).values(alert_id=identity,user_id=user.id).on_conflict_do_nothing())
    issue = db.get(EscalationRoutingIssue, complaint_id)
    if issue:
        statement = insert(AdminRoutingRead).values(admin_id=user.id, complaint_id=complaint_id, seen_change_at=issue.changed_at)
        db.execute(statement.on_conflict_do_update(index_elements=['admin_id', 'complaint_id'], set_={'seen_change_at': issue.changed_at}))
    db.commit()
    return {"is_read": True}


class ScreeningBatch(BaseModel):
    complaint_ids: list[int] = Field(min_length=1, max_length=50)
    action: Literal["approve", "reject"]
    note: str = Field("", max_length=3000)


@router.post("/complaints/{complaint_id}/dashboard-removal", dependencies=[Depends(require_frontend_origin)])
def remove_from_dashboard(complaint_id: int, user: User = Depends(admin_user), db: Session = Depends(get_db)):
    complaint = find_complaint(db, user, complaint_id, lock=True)
    # The complaint lock serializes retries and concurrent Admin removals.
    if db.get(AdminDashboardRemoval, complaint_id) is None:
        db.add(AdminDashboardRemoval(complaint_id=complaint_id, removed_by=user.id))
        record_event(db, complaint, user, "dashboard_remove", "Removed from Admin dashboard; complaint workflow preserved.")
    db.commit()
    return {"message": "Complaint removed from dashboard."}


def pending_case(db, user, complaint_id):
    complaint = find_complaint(db, user, complaint_id, lock=True)
    case = case_for(db, complaint)
    if complaint.status in CLOSED or (case.screening or "pending") != "pending":
        raise HTTPException(409, f"Complaint {complaint.complaint_code} has already been screened or closed.")
    return complaint, case


def record_screening(db, user, complaint, case, action, note):
    return screen_complaint(db, user, complaint, case, action, note)


@router.post("/screening", dependencies=[Depends(require_frontend_origin)])
def screen_selected(data: ScreeningBatch, user: User = Depends(admin_user), db: Session = Depends(get_db)):
    ids = sorted(set(data.complaint_ids))
    note = data.note.strip()
    validate_words(note, "Rejection reason" if data.action == "reject" else "Staff note")
    if data.action == "reject" and not note:
        raise HTTPException(422, "Enter a reason for rejection.")
    # Lock in sorted order and validate the whole selection before recording decisions.
    cases = [pending_case(db, user, complaint_id) for complaint_id in ids]
    for complaint, _case in cases:
        require_review_sequence(db, user, complaint)
    for complaint, case in cases:
        record_screening(db, user, complaint, case, data.action, note)
    db.commit()
    decision = "accepted" if data.action == "approve" else "rejected"
    return {"message": f"{len(cases)} selected complaint(s) {decision}."}


class InboxAction(BaseModel):
    action: Literal["acknowledge", "approve", "reject", "status", "escalate"]
    note: str = Field("", max_length=3000)
    value: str = Field("", max_length=120)


@router.post("/complaints/{complaint_id}/actions", dependencies=[Depends(require_frontend_origin)])
def update_case(
    complaint_id: int, data: InboxAction, user: User = Depends(admin_user),
    db: Session = Depends(get_db),
):
    validate_words(data.note, "Rejection reason" if data.action == "reject" else "Staff note")
    if data.action not in {"acknowledge", "approve", "reject"}:
        return apply_action(complaint_id, CaseAction(**data.model_dump()), db=db, user=user)

    note = data.note.strip()
    if data.action == "reject" and not note:
        raise HTTPException(422, "Enter a reason for rejection.")

    complaint, case = pending_case(db, user, complaint_id)
    if data.action == "acknowledge":
        require_opened(db, user, complaint)
        previous = db.scalar(select(StaffEvent.id).where(
            StaffEvent.complaint_id == complaint_id, StaffEvent.kind == "acknowledge",
        ).limit(1))
        if previous is not None:
            return {"message": "Complaint is already acknowledged."}
        message = "Your complaint was acknowledged by the Admin."
        record_event(db, complaint, user, data.action, message)
        db.add(ComplaintUpdate(complaint_id=complaint_id, event_type="acknowledged", message=message))
    else:
        message = record_screening(db, user, complaint, case, data.action, note)

    db.commit()
    return {"message": message}
