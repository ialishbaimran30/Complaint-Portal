from datetime import datetime, timezone
from sqlalchemy import CheckConstraint, Column, DateTime, Float, ForeignKey, Integer, String, Text
from auth import Base


def now():
    return datetime.now(timezone.utc)


class ComplaintPriority(Base):
    __tablename__ = "complaint_priorities"
    __table_args__ = (CheckConstraint("escalation_route IN ('urgent', 'standard')", name="ck_complaint_priorities_escalation_route"),)
    complaint_id = Column(Integer, ForeignKey("complaints.id", ondelete="CASCADE"), primary_key=True)
    priority_level = Column(String(10), nullable=True)
    ai_priority_score = Column(Float, nullable=True)
    ai_priority_reason = Column(Text, nullable=False)
    ai_classified_at = Column(DateTime(timezone=True), nullable=True)
    priority_review_status = Column(String(24), nullable=False, default="not_classified")
    priority_override = Column(String(10), nullable=True)
    reviewed_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    reviewed_at = Column(DateTime(timezone=True), nullable=True)
    override_reason = Column(Text, nullable=True)
    model_version = Column(String(180), nullable=True)
    escalation_route = Column(String(8), nullable=False, default="standard", server_default="standard")


class PriorityAudit(Base):
    __tablename__ = "priority_audit"
    id = Column(Integer, primary_key=True)
    complaint_id = Column(Integer, ForeignKey("complaints.id", ondelete="CASCADE"), nullable=False, index=True)
    reviewed_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    reviewed_at = Column(DateTime(timezone=True), nullable=False, default=now)
    previous_priority = Column(String(10), nullable=True)
    new_priority = Column(String(10), nullable=False)
    reason = Column(Text, nullable=False)


class CriticalNotice(Base):
    __tablename__ = "priority_critical_notices"
    complaint_id = Column(Integer, ForeignKey("complaints.id", ondelete="CASCADE"), primary_key=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=now)
    delivered_at = Column(DateTime(timezone=True), nullable=True)
    routing_error = Column(Text, nullable=True)
    attempts = Column(Integer, nullable=False, default=0)


class CriticalDelivery(Base):
    __tablename__ = "priority_critical_deliveries"
    complaint_id = Column(Integer, ForeignKey("complaints.id", ondelete="CASCADE"), primary_key=True)
    recipient_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    alert_id = Column(Integer, ForeignKey("staff_alerts.id", ondelete="CASCADE"), nullable=False, unique=True)
