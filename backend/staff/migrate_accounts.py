"""Rerunnable staff account migration. Never assert unproven email ownership."""
from sqlalchemy import literal, select, cast, String, inspect, text, func
from auth import User, engine
from staff.account_models import StaffAccount


def migrate_connection(connection):
    # Web/worker deployments can start together. Serialize schema creation and
    # backfill, retaining one transaction and a rerunnable migration.
    if connection.dialect.name == 'postgresql':
        connection.execute(text('SELECT pg_advisory_xact_lock(846992347)'))
    created = not inspect(connection).has_table(StaffAccount.__tablename__)
    StaffAccount.__table__.create(connection, checkfirst=True)
    columns = {column['name'] for column in inspect(connection).get_columns(StaffAccount.__tablename__)}
    required = set(StaffAccount.__table__.columns.keys())
    if required - columns:
        # Never silently treat a partial or unrelated table as a finished
        # migration, or overwrite existing identities to make it pass.
        raise RuntimeError('Incomplete staff_accounts schema; missing columns: ' + ', '.join(sorted(required - columns)))
    table = StaffAccount.__table__
    missing = select(User.id, User.role + literal('_') + cast(User.id, String)).where(
        User.role.in_(['admin', 'hod']), ~select(table.c.user_id).where(table.c.user_id == User.id).exists())
    inserted = connection.execute(table.insert().from_select(['user_id', 'username'], missing, include_defaults=False).returning(table.c.user_id))
    return {'created': created, 'backfilled': len(inserted.all()),
            'total_accounts': connection.scalar(select(func.count()).select_from(table))}


if __name__ == '__main__':
    with engine.begin() as connection: report = migrate_connection(connection)
    print(f"Staff accounts ready: created={report['created']}, backfilled={report['backfilled']}, total={report['total_accounts']}. Existing credentials, roles and assignments preserved.")
