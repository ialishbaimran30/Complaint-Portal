from datetime import datetime, timezone
from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, String
from auth import Base


def now():
    return datetime.now(timezone.utc)


class StudentRecovery(Base):
    __tablename__ = 'student_recovery'
    user_id = Column(Integer, ForeignKey('users.id', ondelete='CASCADE'), primary_key=True)
    requires_backup_verification = Column(Boolean, nullable=False, default=False, server_default='false')
    verified_email = Column(String(320))
    verified_at = Column(DateTime(timezone=True))
    pending_email = Column(String(320))


class AccountToken(Base):
    __tablename__ = 'student_account_tokens'
    token_hash = Column(String(64), primary_key=True)
    user_id = Column(Integer, ForeignKey('users.id', ondelete='CASCADE'), nullable=False, index=True)
    purpose = Column(String(20), nullable=False)
    email = Column(String(320), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=now)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    consumed_at = Column(DateTime(timezone=True))


class RecoveryThrottle(Base):
    __tablename__ = 'student_recovery_throttle'
    key_hash = Column(String(64), primary_key=True)
    bucket_start = Column(DateTime(timezone=True), nullable=False)
    count = Column(Integer, nullable=False)
