"""Additive Student portal tables; existing users and complaint history stay intact."""
from datetime import datetime, timezone
from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, LargeBinary
from auth import Base


class StudentPhoto(Base):
    __tablename__ = "student_profile_photos"
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    image_data = Column(LargeBinary, nullable=False)
    updated_at = Column(DateTime(timezone=True), nullable=False,
                        default=lambda: datetime.now(timezone.utc))


class StudentNotificationState(Base):
    __tablename__ = "student_notification_states"
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    event_id = Column(Integer, ForeignKey("complaint_updates.id", ondelete="CASCADE"), primary_key=True)
    is_read = Column(Boolean, nullable=False, default=False)
    dismissed = Column(Boolean, nullable=False, default=False)
