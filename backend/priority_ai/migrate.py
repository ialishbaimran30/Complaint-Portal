"""Add-only, rerunnable migration; old urgency values and timestamps stay intact."""
from sqlalchemy import select, literal
from complaints import Complaint
from priority_ai.models import ComplaintPriority, PriorityAudit, CriticalNotice, CriticalDelivery


def migrate_connection(connection):
    for table in (ComplaintPriority.__table__, PriorityAudit.__table__, CriticalNotice.__table__, CriticalDelivery.__table__):
        table.create(connection, checkfirst=True)
    target = ComplaintPriority.__table__
    missing = select(Complaint.id, literal("Never AI classified; human priority review required."), literal("not_classified")).where(
        ~select(target.c.complaint_id).where(target.c.complaint_id == Complaint.id).exists())
    # Do not let new ORM Python defaults add not-yet-migrated columns to this
    # legacy INSERT. The compatibility migration adds/hardens the route next.
    result = connection.execute(target.insert().from_select(["complaint_id", "ai_priority_reason", "priority_review_status"], missing, include_defaults=False).returning(target.c.complaint_id))
    return {"ai_priority_legacy_pending": len(result.all())}
