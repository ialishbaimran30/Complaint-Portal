"""Match the verified manual repair, without rewriting original classifications."""
from sqlalchemy import inspect, text
from staff.models import AdminRoutingRead, EscalationRoutingIssue


def migrate_connection(connection):
    inspector = inspect(connection)
    columns = {column['name']: column for column in inspector.get_columns('complaint_priorities')}
    if 'escalation_route' not in columns:
        connection.execute(text('ALTER TABLE complaint_priorities ADD COLUMN escalation_route VARCHAR(8)'))
    invalid = connection.scalar(text("SELECT count(*) FROM complaint_priorities WHERE escalation_route IS NOT NULL AND escalation_route NOT IN ('urgent','standard')"))
    if invalid:
        raise ValueError(f"{invalid} invalid internal escalation_route values; migration rolled back. Resolve these through an authorized internal review before retrying.")
    connection.execute(text("""UPDATE complaint_priorities SET escalation_route = CASE
        WHEN priority_override IN ('LOW','MEDIUM','STANDARD') THEN 'standard'
        WHEN priority_override IN ('HIGH','CRITICAL','URGENT') THEN 'urgent'
        WHEN priority_review_status NOT IN ('pending','not_classified') AND priority_level IN ('LOW','MEDIUM') THEN 'standard'
        ELSE 'urgent' END WHERE escalation_route IS NULL"""))
    connection.execute(text('ALTER TABLE complaint_priorities ALTER COLUMN escalation_route TYPE VARCHAR(8)'))
    # A database default is not an affirmative urgency classification.
    connection.execute(text("ALTER TABLE complaint_priorities ALTER COLUMN escalation_route SET DEFAULT 'standard'"))
    connection.execute(text('ALTER TABLE complaint_priorities ALTER COLUMN escalation_route SET NOT NULL'))
    checks = {check['name'] for check in inspect(connection).get_check_constraints('complaint_priorities')}
    if 'ck_complaint_priorities_escalation_route' not in checks:
        connection.execute(text("ALTER TABLE complaint_priorities ADD CONSTRAINT ck_complaint_priorities_escalation_route CHECK (escalation_route IN ('urgent','standard'))"))
    connection.execute(text('ALTER TABLE complaint_priorities VALIDATE CONSTRAINT ck_complaint_priorities_escalation_route'))
    EscalationRoutingIssue.__table__.create(connection, checkfirst=True)
    AdminRoutingRead.__table__.create(connection, checkfirst=True)
