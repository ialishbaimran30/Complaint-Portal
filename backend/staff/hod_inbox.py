from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Query, WebSocket
from sqlalchemy import func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session
from auth import User, get_current_user, get_db
from complaints import Complaint
from guided import serialize_complaint, utc_now
from realtime import stream_snapshots
from staff.models import HodComplaintRead, StaffAlert, StaffCase
from staff.routes import alerts as staff_alerts, case_fields, details
from staff.workflow import CLOSED, find_complaint, staff_complaints

router = APIRouter(prefix="/api/hod-inbox", tags=["HOD inbox"])
Tab = Literal["all", "review", "escalated", "resolved"]
ReadFilter = Literal["all", "read", "unread"]
TABS = {"all": "All Complaints", "review": "Needs Review", "escalated": "Escalated", "resolved": "Resolved"}
COPY = {
    "brand": "UniVoice", "heading": "Complaints", "role": "HOD",
    "logout": "Sign out", "search": "Search by title or tracking ID", "department": "Department",
    "tracking": "Tracking ID", "complaint": "Complaint", "status": "Status", "received": "Received",
    "empty": "No complaints match this view.", "previous": "Previous", "next": "Next",
    "alerts": "Notifications", "no_alerts": "No unread complaints.", "back": "Complaints",
    "case_info": "Case info", "details": "Complaint details", "evidence": "Evidence",
    "actions": "Complaint actions", "history": "Case history", "progress": "Progress",
    "escalated": "Escalated", "reviewed": "Reviewed", "resolved": "Resolved", "assigned": "Assigned",
    "anonymous": "Anonymous complaint", "no_history": "No staff updates yet.", "loading": "Loading...",
}
ORDER = (Complaint.created_at.desc().nulls_last(), Complaint.id.desc())


def hod_user(user: User = Depends(get_current_user)):
    if user.role != "hod":
        raise HTTPException(403, "HOD access required.")
    return user


def tab_filters():
    return {
        "all": Complaint.id.is_not(None),
        "review": Complaint.status.not_in((*CLOSED, "in_progress")) & StaffCase.reviewed_at.is_(None),
        "escalated": StaffCase.escalated_at.is_not(None) & Complaint.status.not_in(CLOSED),
        "resolved": Complaint.status == "resolved",
    }


def read_by(user):
    # A new delivery after a previous opening is unread again. Historical alerts
    # remain unchanged; read state belongs to this HOD and this complaint only.
    delivered_at = select(func.max(StaffAlert.created_at)).where(
        StaffAlert.complaint_id == Complaint.id, StaffAlert.recipient_id == user.id,
        StaffAlert.kind != "critical_priority",
    ).correlate(Complaint).scalar_subquery()
    return select(HodComplaintRead.complaint_id).where(
        HodComplaintRead.hod_id == user.id,
        HodComplaintRead.complaint_id == Complaint.id,
        HodComplaintRead.opened_at >= func.coalesce(delivered_at, Complaint.created_at, HodComplaintRead.opened_at),
    ).correlate(Complaint).exists()


def counts(db, user):
    conditions = tab_filters()
    row = db.execute(staff_complaints(user).with_only_columns(
        *(func.count().filter(condition) for condition in conditions.values()),
        maintain_column_froms=True,
    )).one()
    return dict(zip(conditions, row))


def hod_status(complaint, case):
    if case and case.escalated_at and complaint.status in {"submitted", "escalated"}:
        return "Escalated"
    return case_fields(complaint, case)["status_label"]


def live_snapshot(db, user):
    rows = db.execute(staff_complaints(user).add_columns(StaffCase, read_by(user).label("is_read")).order_by(*ORDER))
    items = [{"id": complaint.id, "title": complaint.title, "complaint_code": complaint.complaint_code,
              "created_at": complaint.created_at.isoformat() if complaint.created_at else None,
              "updated_at": complaint.updated_at.isoformat() if complaint.updated_at else None,
              "status": complaint.status, "status_label": hod_status(complaint, case), "is_read": is_read,
              "escalated": bool(case and case.escalated_at)}
             for complaint, case, is_read in rows]
    deliveries = dict(db.execute(select(StaffAlert.complaint_id, func.max(StaffAlert.created_at)).where(
        StaffAlert.recipient_id == user.id, StaffAlert.kind == 'escalation').group_by(StaffAlert.complaint_id)).all())
    notifications = [{**item, 'notification_id': f"escalation:{item['id']}", 'kind': 'escalation',
        'created_at': deliveries[item['id']].isoformat()} for item in items if item['id'] in deliveries]
    notifications.sort(key=lambda item: item['created_at'], reverse=True)
    return {"items": items, 'notifications': notifications,
            'unread_count': sum(not item['is_read'] for item in notifications), "counts": counts(db, user)}


@router.websocket("/live")
async def live_inbox(websocket: WebSocket):
    await stream_snapshots(websocket, "hod", live_snapshot, "hod_inbox")


@router.get("/workspace")
def workspace(user: User = Depends(hod_user)):
    return {"copy": COPY, "email": user.email}


@router.get("/complaints")
def inbox(tab: Tab = "all", q: str = Query("", max_length=100), read: ReadFilter = "all",
          offset: int = Query(0, ge=0), limit: int = Query(15, ge=1, le=50),
          db: Session = Depends(get_db), user: User = Depends(hod_user)):
    conditions = tab_filters()
    counts_by_tab = counts(db, user)
    query = staff_complaints(user).select_from(Complaint)
    if q.strip():
        query = query.where(or_(Complaint.title.icontains(q.strip(), autoescape=True),
                                Complaint.complaint_code.icontains(q.strip(), autoescape=True)))
    if read != "all":
        query = query.where(read_by(user) if read == "read" else ~read_by(user))
    query = query.where(conditions[tab])
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    offset = min(offset // limit * limit, ((total - 1) // limit) * limit) if total else 0
    rows = db.execute(query.add_columns(StaffCase, read_by(user).label("is_read")).order_by(*ORDER).offset(offset).limit(limit))
    return {
        "tabs": [{"id": key, "label": label, "count": counts_by_tab[key]} for key, label in TABS.items()],
        "read_filters": [{"id": key, "label": label} for key, label in [("all", "All"), ("read", "Read"), ("unread", "Unread")]],
        "total": total, "offset": offset, "limit": limit,
        "items": [{**serialize_complaint(complaint), **case_fields(complaint, case),
                   "status_label": hod_status(complaint, case), "is_read": is_read} for complaint, case, is_read in rows],
    }


@router.get("/complaints/{complaint_id}")
def complaint_detail(complaint_id: int, db: Session = Depends(get_db), user: User = Depends(hod_user)):
    complaint = find_complaint(db, user, complaint_id, lock=True)
    payload = details(complaint_id, db=db, user=user)
    case = db.get(StaffCase, complaint_id)
    milestones = [("Submitted", payload.get("created_at")), ("Assigned", case.assigned_at if case else None),
                  ("Escalated", payload.get("escalated_at")), ("Reviewed", payload.get("reviewed_at")),
                  ("In Progress", next((event["created_at"] for event in payload["staff_history"] if event["kind"] == "in_progress"), None)),
                  ("Resolved", payload.get("resolved_at"))]
    progress = [{"label": label, "at": at} for label, at in milestones if at]
    progress.sort(key=lambda step: step["at"].isoformat() if hasattr(step["at"], "isoformat") else step["at"])
    statement = insert(HodComplaintRead).values(hod_id=user.id, complaint_id=complaint_id, opened_at=utc_now())
    db.execute(statement.on_conflict_do_update(index_elements=["hod_id", "complaint_id"],
                                              set_={"opened_at": statement.excluded.opened_at}))
    result = {**payload, "progress": progress, "status_label": hod_status(complaint, case), "is_read": True}
    db.commit()
    return result


@router.get("/alerts")
def alerts(db: Session = Depends(get_db), user: User = Depends(hod_user)):
    return staff_alerts(db=db, user=user)
