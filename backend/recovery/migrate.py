from sqlalchemy import literal, select
from auth import User
from recovery.models import AccountToken, RecoveryThrottle, StudentRecovery


def migrate_connection(connection):
    for model in (StudentRecovery, AccountToken, RecoveryThrottle):
        model.__table__.create(connection, checkfirst=True)
    target = StudentRecovery.__table__
    existing = select(User.id, literal(False)).where(User.role == 'student',
        ~select(target.c.user_id).where(target.c.user_id == User.id).exists())
    connection.execute(target.insert().from_select(['user_id', 'requires_backup_verification'], existing, include_defaults=False))
