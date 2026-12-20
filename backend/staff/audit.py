"""Read-only, aggregate diagnostics; never print complaint text or identities."""
from sqlalchemy import inspect, select, text
from auth import SessionLocal, User, engine


def report():
    result = {'host': engine.url.host, 'database': engine.url.database}
    with SessionLocal() as db:
        db.execute(text('SET TRANSACTION READ ONLY'))
        inspector = inspect(db.connection())
        columns = inspector.get_columns('complaint_priorities')
        route = next((column for column in columns if column['name'] == 'escalation_route'), None)
        result['escalation_route'] = ({'type': str(route['type']), 'nullable': route['nullable'], 'default': route['default'],
            'constraints': inspector.get_check_constraints('complaint_priorities')} if route else {'missing': True})
        if route:
            result['route_values'] = [dict(row) for row in db.execute(text('SELECT escalation_route, count(*) AS records FROM complaint_priorities GROUP BY escalation_route')).mappings()]
        if 'is_active' not in {column['name'] for column in inspector.get_columns('users')}:
            result['migration_required'] = 'Run python -m staff.setup migrate to add active-account and designated-recipient support.'
            return result
        result['hod_units'] = [dict(row) for row in db.execute(text("SELECT department, count(*) AS accounts FROM users WHERE role='hod' GROUP BY department ORDER BY department")).mappings()]
        from staff.designation import designated_hod
        recipient = designated_hod(db) if inspector.has_table('staff_routing_config') else None
        result['designated_hod'] = {'configured': recipient is not None, 'account_id': recipient.id if recipient else None,
                                    'active_hod': bool(recipient and recipient.is_active and recipient.role == 'hod')}
        if not route or not inspector.has_table('escalation_routing_issues'):
            result['admin_snapshot'] = 'Run python -m staff.setup migrate before checking the updated snapshot.'
        else:
            from staff.admin_inbox import live_snapshot, inbox
            admin = db.scalar(select(User).where(User.role == 'admin').limit(1))
            if admin:
                snapshot = live_snapshot(db, admin)
                listing = inbox(tab='all', q='', read='all', department='', offset=0, limit=15, user=admin, db=db)
                result['admin_snapshot'] = {'rows': len(snapshot['items']), 'routing_issues': len(snapshot['routing_issues']), 'list_total': listing['total'], 'loaded': True}
            else:
                result['admin_snapshot'] = 'No Admin account configured.'
    return result
