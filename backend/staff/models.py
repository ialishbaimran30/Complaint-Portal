from sqlalchemy import Column, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from uuid import uuid4

from auth import Base
from guided import utc_now


class StaffCase(Base):
    __tablename__ = "staff_cases"

    complaint_id = Column(
        Integer,
        ForeignKey("complaints.id", ondelete="CASCADE"),
        primary_key=True,
    )
    screening = Column(String(20), nullable=False, default="pending")
    assigned_at = Column(DateTime(timezone=True))
    accepted_at = Column(DateTime(timezone=True), nullable=True)
    escalation_due_at = Column(DateTime(timezone=True), nullable=True, index=True)
    reviewed_at = Column(DateTime(timezone=True))
    resolved_at = Column(DateTime(timezone=True))
    escalated_at = Column(DateTime(timezone=True))


class StaffRoutingConfig(Base):
    __tablename__ = 'staff_routing_config'
    id = Column(Integer, primary_key=True)
    designated_hod_id = Column(Integer, ForeignKey('users.id', ondelete='SET NULL'), nullable=True)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)


class EscalationRecipient(Base):
    """Immutable recipient boundary for new escalations; absent for legacy cases."""
    __tablename__ = 'escalation_recipients'
    complaint_id = Column(Integer, ForeignKey('complaints.id', ondelete='CASCADE'), primary_key=True)
    recipient_id = Column(Integer, ForeignKey('users.id', ondelete='RESTRICT'), nullable=False, index=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)


class EscalationRoutingIssue(Base):
    __tablename__ = "escalation_routing_issues"
    complaint_id = Column(Integer, ForeignKey("complaints.id", ondelete="CASCADE"), primary_key=True)
    routing_unit = Column(String(150), nullable=False)
    message = Column(Text, nullable=False)
    first_seen_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)
    changed_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)


class StaffEvent(Base):
    __tablename__ = "staff_events"

    id = Column(Integer, primary_key=True)
    complaint_id = Column(
        Integer,
        ForeignKey("complaints.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    actor_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"))
    kind = Column(String(30), nullable=False)
    note = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)


class StaffAlert(Base):
    __tablename__ = "staff_alerts"

    id = Column(Integer, primary_key=True)
    complaint_id = Column(
        Integer,
        ForeignKey("complaints.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    recipient_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    kind = Column(String(20), nullable=False)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)
    email_sent_at = Column(DateTime(timezone=True))


class AdminComplaintRead(Base):
    __tablename__ = "admin_complaint_reads"
    admin_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    complaint_id = Column(Integer, ForeignKey("complaints.id", ondelete="CASCADE"), primary_key=True)


class StaffAlertRead(Base):
    __tablename__ = 'staff_alert_reads'
    alert_id = Column(Integer, ForeignKey('staff_alerts.id', ondelete='CASCADE'), primary_key=True)
    user_id = Column(Integer, ForeignKey('users.id', ondelete='CASCADE'), primary_key=True)


class AdminRoutingRead(Base):
    """Read state for the current persisted routing issue, per Admin."""
    __tablename__ = "admin_routing_reads"
    admin_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    complaint_id = Column(Integer, ForeignKey("complaints.id", ondelete="CASCADE"), primary_key=True)
    seen_change_at = Column(DateTime(timezone=True), nullable=False)


class AdminDashboardRemoval(Base):
    """Global Admin dashboard visibility only; independent of case lifecycle."""
    __tablename__ = "admin_dashboard_removals"
    complaint_id = Column(Integer, ForeignKey("complaints.id", ondelete="CASCADE"), primary_key=True)
    removed_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    removed_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)


class HodComplaintRead(Base):
    __tablename__ = "hod_complaint_reads"
    hod_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    complaint_id = Column(Integer, ForeignKey("complaints.id", ondelete="CASCADE"), primary_key=True)
    opened_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)


class EscalationEmail(Base):
    __tablename__ = "escalation_emails"
    id = Column(String(36), primary_key=True, default=lambda: str(uuid4()))
    complaint_id = Column(Integer, ForeignKey("complaints.id", ondelete="CASCADE"), nullable=False, unique=True)
    escalation_event_id = Column(Integer, ForeignKey("staff_events.id", ondelete="CASCADE"), nullable=False, unique=True)
    alert_id = Column(Integer, ForeignKey("staff_alerts.id", ondelete="CASCADE"), nullable=False, unique=True)
    recipient_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    recipient_email = Column(String(320), nullable=False)
    status = Column(String(24), nullable=False, default="queued")
    provider_message_id = Column(String(128), nullable=True, unique=True)
    payload_json = Column(Text)
    attempts = Column(Integer, nullable=False, default=0)
    first_attempt_at = Column(DateTime(timezone=True))
    lease_until = Column(DateTime(timezone=True))
    lease_token = Column(String(36))
    next_attempt_at = Column(DateTime(timezone=True))
    accepted_at = Column(DateTime(timezone=True))
    delivered_at = Column(DateTime(timezone=True))
    opened_at = Column(DateTime(timezone=True))
    bounced_at = Column(DateTime(timezone=True))
    failed_at = Column(DateTime(timezone=True))
    viewed_at = Column(DateTime(timezone=True))
    last_error = Column(Text)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)


class ResendReceipt(Base):
    __tablename__ = "resend_webhook_receipts"
    event_id = Column(String(128), primary_key=True)
    provider_message_id = Column(String(128), nullable=False, index=True)
    event_type = Column(String(40), nullable=False)
    occurred_at = Column(DateTime(timezone=True), nullable=False)
    received_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)
    processed_at = Column(DateTime(timezone=True))
    body_hash = Column(String(64), nullable=False)
    failure_detail = Column(Text)


class ComplaintReminderEmail(Base):
    """One durable message per meaningful-activity window, independent of escalation."""
    __tablename__ = 'complaint_reminder_emails'
    __table_args__ = (UniqueConstraint('complaint_id','activity_at',name='uq_reminder_activity'),)
    id = Column(String(36), primary_key=True, default=lambda: str(uuid4()))
    complaint_id = Column(Integer, ForeignKey('complaints.id', ondelete='CASCADE'), nullable=False, index=True)
    recipient_id = Column(Integer, ForeignKey('users.id', ondelete='CASCADE'), nullable=False)
    recipient_email = Column(String(320), nullable=False)
    activity_at = Column(DateTime(timezone=True), nullable=False)
    due_at = Column(DateTime(timezone=True), nullable=False, index=True)
    status = Column(String(24), nullable=False, default='queued')
    provider_message_id = Column(String(128), unique=True)
    payload_json = Column(Text)
    attempts = Column(Integer, nullable=False, default=0)
    first_attempt_at = Column(DateTime(timezone=True))
    lease_until = Column(DateTime(timezone=True))
    next_attempt_at = Column(DateTime(timezone=True))
    accepted_at = Column(DateTime(timezone=True))
    last_error = Column(Text)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)
