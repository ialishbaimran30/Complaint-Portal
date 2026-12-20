"""Backend-only designation; no implicit choice, department alias or global inbox."""
from sqlalchemy import select
from auth import User
from guided import utc_now
from staff.models import StaffRoutingConfig

CONFIGURATION_MESSAGE = 'The designated HOD is missing, inactive, or is not a HOD account. Configure an active HOD with python -m staff.setup designate-hod <email>. Eligible complaints remain pending for automatic retry.'


def designated_hod(db, lock=False):
    query = select(StaffRoutingConfig).where(StaffRoutingConfig.id == 1)
    if lock:
        query = query.with_for_update(read=True)
    config = db.scalar(query)
    if not config or not config.designated_hod_id:
        return None
    query = select(User).where(User.id == config.designated_hod_id, User.role == 'hod', User.is_active.is_(True))
    return db.scalar(query.with_for_update(read=True) if lock else query)


def configure(db, email):
    recipient = db.scalar(select(User).where(User.email == email.strip().lower()).with_for_update(read=True))
    if not recipient or recipient.role != 'hod' or not recipient.is_active:
        raise ValueError('Designate an existing active HOD account; no account or permission was changed.')
    row = db.get(StaffRoutingConfig, 1)
    if row is None:
        row = StaffRoutingConfig(id=1)
        db.add(row)
    row.designated_hod_id, row.updated_at = recipient.id, utc_now()
    return recipient
