from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import Column, Integer, String, Text, DateTime, ForeignKey, func, Boolean, event, inspect
from priority import classify_priority
from sqlalchemy.orm import Session, relationship
from priority_ai.models import ComplaintPriority
from datetime import datetime, timezone

from auth import Base, engine, get_db, get_current_user


router = APIRouter(
    prefix="/api",
    tags=["Complaints"]
)


# -----------------------------------
# DATABASE MODEL
# -----------------------------------

class Complaint(Base):
    __tablename__ = "complaints"

    id = Column(Integer, primary_key=True, index=True)

    complaint_code = Column(String(30), unique=True, index=True, nullable=False)

    user_id = Column(
        Integer,
        ForeignKey("users.id"),
        nullable=False,
        index=True
    )

    title = Column(String(200), nullable=False)
    description = Column(Text, nullable=False)
    priority = Column(String(8), nullable=False, default="standard", server_default="standard")
    ai_priority = relationship(ComplaintPriority, uselist=False, lazy="selectin", passive_deletes=True, cascade="all, delete-orphan")

    department = Column(String(100), nullable=False)

    status = Column(
        String(50),
        default="submitted",
        nullable=False
    )

    assigned_to = Column(String(150), nullable=True)

    admin_response = Column(Text, nullable=True)

    student_reviewed = Column(
        String(10),
        default="no",
        nullable=False
    )
    
    is_anonymous = Column(
    Boolean,
    default=False,
    nullable=False
)

    created_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc)
    )

    updated_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc)
    )


@event.listens_for(Complaint, "before_insert")
def classify_new_complaint(_mapper, _connection, complaint):
    complaint.priority = classify_priority(complaint.title, complaint.description)


@event.listens_for(Complaint, "before_update")
def classify_changed_complaint(_mapper, _connection, complaint):
    state = inspect(complaint)
    if state.attrs.title.history.has_changes() or state.attrs.description.history.has_changes():
        complaint.priority = classify_priority(complaint.title, complaint.description)


# Create the complaints table.
# Existing user and authentication tables remain untouched.
# Tables are created together in main after all related models are registered.


# -----------------------------------
# DASHBOARD API
# -----------------------------------

@router.get("/dashboard")
def get_dashboard(
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user)
):

    # IMPORTANT:
    # Only retrieve complaints belonging to this user.

    complaints = (
        db.query(Complaint)
        .filter(Complaint.user_id == current_user.id)
        .order_by(Complaint.created_at.desc())
        .all()
    )

    # -----------------------------------
    # CALCULATE STATISTICS
    # -----------------------------------

    total = len(complaints)

    submitted = sum(
        1 for c in complaints
        if c.status == "submitted"
    )

    in_progress = sum(
        1 for c in complaints
        if c.status == "in_progress"
    )

    awaiting_review = sum(
        1 for c in complaints
        if c.status == "awaiting_review"
        and c.student_reviewed == "no"
    )

    # -----------------------------------
    # ACTION REQUIRED
    # -----------------------------------

    action_required = [
        {
            "id": c.id,
            "complaint_code": c.complaint_code,
            "title": c.title,
            "department": c.department,
            "response": c.admin_response,
            "updated_at": c.updated_at.isoformat()
            if c.updated_at else None
        }
        for c in complaints
        if c.status == "awaiting_review"
        and c.student_reviewed == "no"
    ]

    # -----------------------------------
    # ACTIVE COMPLAINTS
    # -----------------------------------

    active_complaints = [
        {
            "id": c.id,
            "complaint_code": c.complaint_code,
            "title": c.title,
            "department": c.department,
            "status": c.status,
            "assigned_to": c.assigned_to,
            "updated_at": c.updated_at.isoformat()
            if c.updated_at else None
        }
        for c in complaints
        if c.status in [
            "submitted",
            "in_progress",
            "awaiting_review"
        ]
    ]

    # -----------------------------------
    # LATEST UPDATES
    # -----------------------------------

    latest_updates = []

    for c in complaints:

        if c.status == "awaiting_review":
            message = "Resolution received. Your review is required."

        elif c.status == "in_progress":
            message = (
                f"Complaint assigned to {c.assigned_to}"
                if c.assigned_to
                else "Your complaint is being processed."
            )

        elif c.status == "resolved":
            message = "Your complaint has been resolved."

        elif c.status == "rejected":
            message = "Your complaint has been rejected."

        else:
            message = "Your complaint has been submitted."

        latest_updates.append({
            "id": c.id,
            "complaint_code": c.complaint_code,
            "title": c.title,
            "status": c.status,
            "message": message,
            "updated_at": c.updated_at.isoformat()
            if c.updated_at else None
        })

    return {
        "user": {
            "id": current_user.id,
            "email": current_user.email
        },

        "statistics": {
            "total": total,
            "submitted": submitted,
            "in_progress": in_progress,
            "awaiting_review": awaiting_review
        },

        "action_required": action_required[:3],

        "active_complaints": active_complaints[:5],

        "latest_updates": latest_updates[:5]
    }
