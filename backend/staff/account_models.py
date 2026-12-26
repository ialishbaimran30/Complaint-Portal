"""Staff-only preferences and verified email ownership; no changes to User IDs."""
from sqlalchemy import Column, DateTime, ForeignKey, Integer, String
from auth import Base


class StaffAccount(Base):
    __tablename__ = 'staff_accounts'
    __table_args__ = {'info': {'explicit_migration': True}}
    user_id = Column(Integer, ForeignKey('users.id', ondelete='CASCADE'), primary_key=True)
    username = Column(String(40), nullable=False, unique=True)
    verified_email = Column(String(320))
    verified_at = Column(DateTime(timezone=True))
    pending_email = Column(String(320))
