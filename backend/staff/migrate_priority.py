"""Data-preserving, rerunnable priority and Admin dashboard visibility migration."""
from sqlalchemy import inspect, select, text
from auth import engine
from complaints import Complaint
from priority import classify_priority
from staff.models import AdminDashboardRemoval


def migrate_connection(connection):
    added = "priority" not in {c["name"] for c in inspect(connection).get_columns("complaints")}
    if added:
        connection.execute(text("ALTER TABLE complaints ADD COLUMN priority VARCHAR(8) NOT NULL DEFAULT 'standard'"))
    # Backfill only when introducing the legacy column. Never overwrite existing
    # historical urgency decisions while adding the independent AI schema.
    changed = 0
    rows = connection.execute(select(Complaint.id, Complaint.title, Complaint.description, Complaint.priority)).all()
    for row in rows:
        priority = classify_priority(row.title, row.description)
        if added and row.priority != priority:
            connection.execute(text("UPDATE complaints SET priority = :priority WHERE id = :id"),
                {"priority": priority, "id": row.id})
            changed += 1
    AdminDashboardRemoval.__table__.create(connection, checkfirst=True)
    return {"priority_backfilled": len(rows) if added else changed}


def migrate(bind=engine):
    with bind.begin() as connection:
        return migrate_connection(connection)


if __name__ == "__main__":
    print(migrate())
