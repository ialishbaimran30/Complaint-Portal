"""Authenticated, owner-scoped public updates. StaffEvent notes never enter this feed.

WebSockets tail committed database history, so multiple API workers and external
staff processes work without an in-process event bus. Reconnect snapshots are
authoritative and include persisted read/dismissal state.
"""
from fastapi import APIRouter, Depends, HTTPException, WebSocket
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session
from auth import get_current_student, get_db, require_frontend_origin
from realtime import stream_snapshots
from complaints import Complaint
from guided import ComplaintUpdate, serialize_update
from student_models import StudentNotificationState

router = APIRouter(prefix="/api/student", tags=["Student notifications"])


def snapshot(db, user_id):
    rows = db.execute(
        select(ComplaintUpdate, Complaint, StudentNotificationState)
        .join(Complaint, Complaint.id == ComplaintUpdate.complaint_id)
        .outerjoin(StudentNotificationState,
                   (StudentNotificationState.event_id == ComplaintUpdate.id) &
                   (StudentNotificationState.user_id == user_id))
        .where(Complaint.user_id == user_id)
        .order_by(ComplaintUpdate.created_at.desc(), ComplaintUpdate.id.desc())
    )
    items = [{**serialize_update(event, complaint), "is_read": bool(state and state.is_read)}
             for event, complaint, state in rows if not state or not state.dismissed]
    return {"items": items, "unread_count": sum(not item["is_read"] for item in items)}


@router.get("/notifications")
def notifications(db: Session = Depends(get_db), user=Depends(get_current_student)):
    return snapshot(db, user.id)


class NotificationAction(BaseModel):
    action: str


@router.patch("/notifications/{event_id}", dependencies=[Depends(require_frontend_origin)])
def update_notification(event_id: int, data: NotificationAction,
                        db: Session = Depends(get_db), user=Depends(get_current_student)):
    if data.action not in {"read", "dismiss"}:
        raise HTTPException(422, "Choose read or dismiss.")
    # Serialize first-write races between tabs by locking the owning event.
    event = db.scalar(select(ComplaintUpdate).join(Complaint)
                      .where(ComplaintUpdate.id == event_id, Complaint.user_id == user.id)
                      .with_for_update(of=ComplaintUpdate))
    if event is None:
        raise HTTPException(404, "Notification not found.")
    state = db.get(StudentNotificationState, (user.id, event_id))
    if state is None:
        state = StudentNotificationState(user_id=user.id, event_id=event_id)
        db.add(state)
    state.is_read = True
    if data.action == "dismiss":
        state.dismissed = True
    db.commit()
    return snapshot(db, user.id)


@router.websocket("/notifications/ws")
async def notification_socket(websocket: WebSocket):
    await stream_snapshots(websocket, "student", lambda db, user: snapshot(db, user.id), "notifications")
