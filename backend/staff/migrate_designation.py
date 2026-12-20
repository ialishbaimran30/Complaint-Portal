"""Add-only designated-recipient migration. Never assign historical cases."""
from sqlalchemy import inspect, text
from staff.models import EscalationRecipient, StaffRoutingConfig


def ensure_active_column(connection):
    if 'is_active' not in {c['name'] for c in inspect(connection).get_columns('users')}:
        connection.execute(text('ALTER TABLE users ADD COLUMN is_active BOOLEAN NOT NULL DEFAULT TRUE'))


def migrate_connection(connection):
    ensure_active_column(connection)
    StaffRoutingConfig.__table__.create(connection, checkfirst=True)
    EscalationRecipient.__table__.create(connection, checkfirst=True)
