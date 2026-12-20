r"""Explicit PostgreSQL integration check; creates/drops only its own local test DB.

From backend: .\.venv\Scripts\python.exe tests/verify_postgres_admin_migration.py
Uses configured local PostgreSQL credentials, without modifying the configured DB.
Requires CREATEDB. Deliberately excluded from automatic unittest discovery.
"""
import sys
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import auth
from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.orm import sessionmaker


def verify():
    configured = auth.engine
    if configured.url.host not in {"localhost", "127.0.0.1", "::1"}:
        raise SystemExit("Refusing to provision a test database on a non-local server.")
    name = "univoice_admin_schema_test_" + uuid4().hex
    print("Isolated database:", name)
    with configured.connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
        connection.execute(text(f'CREATE DATABASE "{name}"'))
    test_engine = create_engine(configured.url.set(database=name))
    try:
        # Rebind before importing any module that creates tables or captures these
        # references. No application startup or fixture writes hit complaint_portal.
        auth.engine = test_engine
        auth.SessionLocal = sessionmaker(bind=test_engine, autocommit=False, autoflush=False)
        # Workflow fixtures control classifications; do not load a second ML
        # model or spend Windows memory on inference in a schema/socket test.
        os.environ['PRIORITY_MODEL_ENABLED'] = 'false'
        import main
        import guided
        from fastapi.testclient import TestClient
        from staff import models, setup
        from staff.escalation import flag_overdue
        from staff.migrate_admin_review import migrate
        from staff.workflow import escalation_available_at, escalation_eligible

        password = "MigrationTest123!"
        with auth.SessionLocal.begin() as db:
            for email, role, department in [("admin@example.com", "admin", None),
                    ("student@example.com", "student", None),
                    ("hod@example.com", "hod", "Academic Affairs")]:
                db.add(auth.User(email=email, role=role, department=department,
                                password_hash=auth.password_hasher.hash(password)))
            db.flush()
            from staff.designation import configure
            configure(db, 'hod@example.com')
            student_id = db.scalar(select(auth.User.id).where(auth.User.role == "student"))
            ids = []
            for index in range(4):
                row = guided.Complaint(user_id=student_id, complaint_code=f"MIG-{index}",
                    title=f"{'URGENT: ' if index in (0, 3) else ''}Migration fixture {index}", description="Test only",
                    department="Academic Affairs", status="submitted", student_reviewed="no")
                db.add(row)
                db.flush()
                ids.append(row.id)
            confirmed, unknown, pending, fresh = ids
            for complaint_id, screening in [(confirmed, "eligible"), (unknown, "eligible"), (pending, "pending")]:
                db.add(models.StaffCase(complaint_id=complaint_id, screening=screening))
            stamp = datetime(2026, 1, 1, tzinfo=timezone.utc)
            for complaint_id, kind, date in [(confirmed, "approve", stamp),
                    (confirmed, "approve", stamp + timedelta(hours=1)),
                    (unknown, "assign", stamp), (unknown, "acknowledge", stamp),
                    (unknown, "escalation", stamp), (pending, "acknowledge", stamp)]:
                db.add(models.StaffEvent(complaint_id=complaint_id, kind=kind, note="Legacy test evidence", created_at=date))
        with test_engine.begin() as connection:
            for table in ('student_account_tokens', 'student_recovery_throttle', 'student_recovery'):
                connection.execute(text(f'DROP TABLE {table}'))
            connection.execute(text('ALTER TABLE users DROP COLUMN is_active'))
            connection.execute(text("ALTER TABLE staff_cases DROP COLUMN accepted_at"))
            connection.execute(text("ALTER TABLE staff_cases DROP COLUMN escalation_due_at"))
            connection.execute(text("ALTER TABLE complaints DROP COLUMN priority"))
            connection.execute(text("DROP TABLE admin_dashboard_removals"))
            connection.execute(text("DROP TABLE hod_complaint_reads"))
            for table in ("priority_critical_deliveries", "priority_critical_notices", "priority_audit", "complaint_priorities"):
                connection.execute(text(f"DROP TABLE {table}"))
        # Exercise the canonical setup command's implementation on the OLD schema.
        migration_report = setup.migrate(test_engine)
        assert migration_report == {"backfilled": 1, "unknown_acceptance_time": 1, "priority_backfilled": 4, "ai_priority_legacy_pending": 4, "escalation_deadlines_backfilled": 1}, migration_report
        assert migrate(test_engine) == {"backfilled": 0, "unknown_acceptance_time": 1}
        assert setup.migrate(test_engine)["backfilled"] == 0
        from priority_ai.models import ComplaintPriority
        from priority_ai.classifier import select_result, LABELS
        with auth.SessionLocal.begin() as db:
            row = db.get(ComplaintPriority, fresh)
            assert row.priority_level is None and row.ai_priority_score is None and row.ai_classified_at is None
            assert row.priority_review_status == "not_classified"
            result = select_result({k: .94 if k == "CRITICAL" else .02 for k in LABELS}, "Immediate threat", "Academic Affairs")
            for key, value in result.items():
                setattr(row, key, value)
        # Upgrade an existing AI-era schema too, preserving the original result,
        # override audit and any historical keyword classification.
        from priority_ai.models import PriorityAudit
        with auth.SessionLocal.begin() as db:
            row = db.get(ComplaintPriority, fresh)
            original_classified = row.ai_classified_at
            row.priority_override = "HIGH"
            reviewer = db.scalar(select(auth.User.id).where(auth.User.role == "hod"))
            db.add(PriorityAudit(complaint_id=fresh, reviewed_by=reviewer, previous_priority="CRITICAL", new_priority="HIGH", reason="Original verified staff audit"))
        with test_engine.begin() as connection:
            connection.execute(text("ALTER TABLE complaint_priorities DROP COLUMN escalation_route"))
            from sqlalchemy.exc import ProgrammingError
            try:
                with connection.begin_nested():
                    connection.execute(text('SELECT complaint_priorities.escalation_route FROM complaint_priorities LIMIT 0'))
            except ProgrammingError as error:
                assert error.orig.sqlstate == '42703'
                print('Reproduced old-schema error:', type(error.orig).__name__, error.orig.sqlstate, str(error.orig).splitlines()[0])
            else:
                raise AssertionError('Missing route column did not reproduce UndefinedColumn')
            connection.execute(text("DELETE FROM univoice_migrations WHERE name='internal_priority_acceptance_deadlines_v2'"))
            connection.execute(text("UPDATE complaints SET priority='urgent' WHERE id=:id"), {"id": unknown})
        setup.migrate(test_engine)
        route = next(c for c in inspect(test_engine).get_columns('complaint_priorities') if c['name'] == 'escalation_route')
        assert not route['nullable'] and route['type'].length == 8 and 'urgent' in route['default']
        assert any(c['name'] == 'ck_complaint_priorities_escalation_route' for c in inspect(test_engine).get_check_constraints('complaint_priorities'))
        assert setup.migrate(test_engine)["escalation_deadlines_backfilled"] == 0
        with auth.SessionLocal() as db:
            row = db.get(ComplaintPriority, fresh)
            assert row.priority_level == "CRITICAL" and row.ai_priority_score == .94
            assert row.ai_classified_at == original_classified and row.priority_override == "HIGH"
            assert db.query(PriorityAudit).filter_by(complaint_id=fresh).count() == 1
            assert db.get(guided.Complaint, unknown).priority == "urgent"
        assert "hod_complaint_reads" in inspect(test_engine).get_table_names()
        column = next(c for c in inspect(test_engine).get_columns("staff_cases") if c["name"] == "accepted_at")
        assert column["nullable"] and column["default"] is None and column["type"].timezone
        with auth.SessionLocal() as db:
            assert db.get(models.StaffCase, confirmed).accepted_at == stamp
            legacy = db.get(models.StaffCase, unknown)
            assert legacy.accepted_at is None and escalation_available_at(legacy) is None
            assert not escalation_eligible(db.get(guided.Complaint, unknown), legacy)
            assert db.get(models.StaffCase, pending).accepted_at is None
            assert db.query(guided.Complaint).count() == 4
            assert db.query(models.StaffEvent).count() == 6
            assert db.query(auth.User).count() == 3
            assert db.get(guided.Complaint, confirmed).priority == "urgent"
            assert db.get(guided.Complaint, unknown).priority == "urgent"
        print("PASS: PostgreSQL old-schema upgrade, reruns, exact type, confirmed-only backfill, preserved records")

        origin = {"Origin": auth.FRONTEND_ORIGIN}
        with TestClient(main.app, headers=origin, base_url="https://testserver") as client:
            assert client.get("/docs").status_code == 200
            assert client.post("/api/auth/login", json={"email": "admin@example.com", "password": password}).status_code == 200
            assert client.get("/api/admin-inbox/complaints").status_code == 200
            with client.websocket_connect("/api/admin-inbox/live", headers=origin) as ws:
                snapshot = ws.receive_json()
                assert len(snapshot["items"]) == 4
                assert all(not item["is_read"] for item in snapshot["items"])
            assert client.get(f"/api/admin-inbox/complaints/{fresh}").status_code == 200
            endpoint = f"/api/admin-inbox/complaints/{fresh}/actions"
            assert client.post(endpoint, json={"action": "acknowledge"}).status_code == 200
            before = datetime.now(timezone.utc)
            assert client.post(endpoint, json={"action": "approve"}).status_code == 200
            with auth.SessionLocal() as db:
                accepted = db.get(models.StaffCase, fresh).accepted_at
                assert before <= accepted <= datetime.now(timezone.utc)
                assert db.get(guided.Complaint, fresh).status == "submitted"
                event = db.scalar(select(guided.ComplaintUpdate).where(
                    guided.ComplaintUpdate.complaint_id == fresh,
                    guided.ComplaintUpdate.event_type == "accepted"))
                assert event.created_at == accepted
            boundary = accepted + timedelta(hours=4)
            with patch("staff.escalation.utc_now", return_value=boundary - timedelta(microseconds=1)), \
                    patch("staff.workflow.utc_now", return_value=boundary - timedelta(microseconds=1)):
                assert client.post(endpoint, json={"action": "escalate"}).status_code == 409
                flag_overdue()
                with auth.SessionLocal() as db:
                    assert db.get(models.StaffCase, fresh).escalated_at is None
            with patch("staff.escalation.utc_now", return_value=boundary), patch("staff.workflow.utc_now", return_value=boundary):
                from staff.workflow import find_complaint, case_for, escalate
                def manual_escalate():
                    with auth.SessionLocal.begin() as db:
                        admin = db.scalar(select(auth.User).where(auth.User.role == "admin"))
                        row = find_complaint(db, admin, fresh, lock=True)
                        escalate(db, row, case_for(db, row), admin, "Concurrent manual escalation test")
                with ThreadPoolExecutor(max_workers=3) as pool:
                    futures = [pool.submit(flag_overdue), pool.submit(flag_overdue), pool.submit(manual_escalate)]
                    for future in futures:
                        future.result(timeout=20)
                assert client.post(endpoint, json={"action": "escalate"}).status_code == 200
            with auth.SessionLocal() as db:
                assert db.get(models.StaffCase, unknown).escalated_at is None
                assert db.query(models.StaffEvent).filter_by(complaint_id=fresh, kind="escalation").count() == 1
                assert db.query(models.StaffAlert).filter_by(complaint_id=fresh, kind="escalation").count() == 1
            # Rerunning after new acceptance cannot overwrite the recorded time.
            migrate(test_engine)
            with auth.SessionLocal() as db:
                assert db.get(models.StaffCase, fresh).accepted_at == accepted
            removal = f"/api/admin-inbox/complaints/{fresh}/dashboard-removal"
            assert client.post(removal).status_code == 200
            assert client.post(removal).status_code == 200
            assert client.get("/api/admin-inbox/complaints?priority=urgent").json()["total"] == 3
            with client.websocket_connect("/api/admin-inbox/live", headers=origin) as ws:
                assert fresh not in {item["id"] for item in ws.receive_json()["items"]}
            assert client.post("/api/auth/login", json={"email": "hod@example.com", "password": password}).status_code == 200
            with client.websocket_connect("/api/hod-inbox/live", headers=origin) as ws:
                snapshot = ws.receive_json()
                assert fresh in {item["id"] for item in snapshot["items"]}
                assert not next(item for item in snapshot["items"] if item["id"] == fresh)["is_read"]
            assert client.get(f"/api/hod-inbox/complaints/{fresh}").json()["status_label"] == "Escalated"
            with client.websocket_connect("/api/hod-inbox/live", headers=origin) as ws:
                assert next(item for item in ws.receive_json()["items"] if item["id"] == fresh)["is_read"]
            from staff.routes import apply_action, CaseAction
            from fastapi import HTTPException
            def resolve_concurrently():
                try:
                    with auth.SessionLocal() as db:
                        hod = db.scalar(select(auth.User).where(auth.User.role == "hod"))
                        apply_action(fresh, CaseAction(action="resolve"), db=db, user=hod)
                    return 200
                except HTTPException as error:
                    return error.status_code
            with ThreadPoolExecutor(max_workers=2) as pool:
                outcomes = list(pool.map(lambda _: resolve_concurrently(), range(2)))
            assert sorted(outcomes) == [200, 409]
            with auth.SessionLocal() as db:
                assert db.query(models.StaffEvent).filter_by(complaint_id=fresh, kind="resolve").count() == 1
                assert db.get(models.StaffCase, fresh).reviewed_at is None
            assert client.get(f"/api/hod-inbox/complaints/{fresh}").json()["available_actions"] == []
            # Ask UniVoice uses this disposable database and must not contact AI
            # or alter portal read state during a status lookup.
            with patch("assistant.config.enabled", return_value=True), patch("assistant.index.retrieve", side_effect=AssertionError("Tracking must not call RAG")) as rag:
                payload = client.post("/api/assistant/ask", json={"message": "Check status", "tracking_id": "MIG-3"}).json()
                assert payload["tracking"]["status_label"] == "Resolved"
                assert payload["tracking"]["details_path"] == f"/hod/complaints/{fresh}"
                assert "No email tracking update is available" in payload["answer"]
                with auth.SessionLocal.begin() as db:
                    db.add(auth.User(email="other-student@example.com", role="student", password_hash=auth.password_hasher.hash(password)))
                    db.add(auth.User(email="other-hod@example.com", role="hod", department="Student Support", password_hash=auth.password_hasher.hash(password)))
                for email in ("other-student@example.com", "other-hod@example.com"):
                    assert client.post("/api/auth/login", json={"email": email, "password": password}).status_code == 200
                    forbidden = client.post("/api/assistant/ask", json={"message": "Check status", "tracking_id": "MIG-3"}).json()
                    unknown = client.post("/api/assistant/ask", json={"message": "Check status", "tracking_id": "MIG-MISSING"}).json()
                    assert forbidden == unknown and not forbidden["found"]
                assert client.post("/api/auth/login", json={"email": "student@example.com", "password": password}).status_code == 200
                latest = client.post("/api/assistant/ask", json={"message": "Check my latest complaint status"}).json()
                assert latest["tracking"]["tracking_id"] == "MIG-3"
                rag.assert_not_called()
        # A separate confident standard case uses the shared 24-hour route.
        standard_stamp = datetime.now(timezone.utc)
        with auth.SessionLocal.begin() as db:
            row = guided.Complaint(user_id=student_id, complaint_code="MIG-STANDARD", title="Routine maintenance next month",
                description="Synthetic standard route fixture", department="Academic Affairs", status="submitted", student_reviewed="no")
            db.add(row); db.flush(); standard_id = row.id
            db.add(ComplaintPriority(complaint_id=row.id, priority_level="MEDIUM", ai_priority_score=.9,
                ai_priority_reason="Controlled standard route", priority_review_status="auto_classified", escalation_route="standard"))
            db.add(models.StaffCase(complaint_id=row.id, screening="eligible", accepted_at=standard_stamp,
                                   escalation_due_at=standard_stamp + timedelta(hours=24)))
        for at, ready in [(standard_stamp + timedelta(hours=24) - timedelta(microseconds=1), False),
                          (standard_stamp + timedelta(hours=24), True)]:
            with patch("staff.escalation.utc_now", return_value=at), patch("staff.workflow.utc_now", return_value=at):
                flag_overdue(); flag_overdue()
            with auth.SessionLocal() as db:
                assert bool(db.get(models.StaffCase, standard_id).escalated_at) == ready
                assert db.query(models.StaffAlert).filter_by(complaint_id=standard_id, kind="escalation").count() == int(ready)
        # Missing-recipient retry/recovery, no arbitrary department fallback, and
        # a live authenticated HOD socket that observes the committed delivery.
        from staff.models import EscalationRoutingIssue
        missing_stamp = datetime.now(timezone.utc)
        with auth.SessionLocal.begin() as db:
            db.get(models.StaffRoutingConfig, 1).designated_hod_id = None
            row = guided.Complaint(user_id=student_id, complaint_code='MIG-NO-HOD', title='Missing routing fixture',
                description='Synthetic only', department='Student Affairs', status='submitted', student_reviewed='no')
            db.add(row); db.flush(); missing_id = row.id
            db.add(models.StaffCase(complaint_id=row.id, screening='eligible', accepted_at=missing_stamp-timedelta(hours=4), escalation_due_at=missing_stamp))
        with patch('staff.workflow.utc_now', return_value=missing_stamp), patch('staff.escalation.utc_now', return_value=missing_stamp), patch('staff.routing.logging.getLogger') as logger:
            flag_overdue(); flag_overdue()
            assert logger.return_value.warning.call_count == 1
        with auth.SessionLocal() as db:
            assert db.get(EscalationRoutingIssue, missing_id).routing_unit == 'designated_hod'
            assert db.get(models.StaffCase, missing_id).escalated_at is None
            assert not db.query(models.StaffAlert).filter_by(complaint_id=missing_id).count()
        # With an Admin browser connected, routing failures are bell-only,
        # persisted and unread until opening full details, not opening the bell.
        with TestClient(main.app, headers=origin, base_url='https://testserver') as admin_client:
            assert admin_client.post('/api/auth/login', json={'email':'admin@example.com','password':password}).status_code == 200
            with admin_client.websocket_connect('/api/admin-inbox/live', headers=origin) as ws:
                snapshot = ws.receive_json()
                notification = next(item for item in snapshot['notifications'] if item['notification_id'] == f'routing:{missing_id}')
                assert not notification['is_read']
            detail = admin_client.get(f'/api/admin-inbox/complaints/{missing_id}').json()
            manual = next(action for action in detail['actions'] if action['action'] == 'escalate')
            assert not manual['enabled'] and 'designated HOD' in manual['blocked_reason']
            assert not any(action['action'] == 'status' for action in detail['actions'])
            assert admin_client.post(f'/api/admin-inbox/complaints/{missing_id}/actions', json={'action':'escalate'}).status_code == 409
            with admin_client.websocket_connect('/api/admin-inbox/live', headers=origin) as ws:
                assert next(item for item in ws.receive_json()['notifications'] if item['notification_id'] == f'routing:{missing_id}')['is_read']
        # No Admin connection remains open during provisioning and retry below.
        # Provisioning is represented only by synthetic test accounts.
        with auth.SessionLocal.begin() as db:
            db.add(auth.User(email='recovery-hod@example.com', role='hod', department='Student Affairs', password_hash=auth.password_hasher.hash(password)))
            db.flush()
            configure(db, 'recovery-hod@example.com')
        with TestClient(main.app, headers=origin, base_url='https://testserver') as client:
            assert client.post('/api/auth/login', json={'email':'recovery-hod@example.com','password':password}).status_code == 200
            with client.websocket_connect('/api/hod-inbox/live', headers=origin) as ws:
                # Lifespan worker may already catch up; both cases are valid.
                initial = ws.receive_json()
                with ThreadPoolExecutor(max_workers=2) as pool:
                    list(pool.map(lambda _: flag_overdue(), range(2)))
                observed = initial
                if missing_id not in {item['id'] for item in initial['items']}:
                    observed = ws.receive_json()
                item = next(item for item in observed['items'] if item['id'] == missing_id)
                assert not item['is_read']
                alerts = [item for item in observed['notifications'] if item['id'] == missing_id]
                assert len(alerts) == 1 and alerts[0]['kind'] == 'escalation'
                assert observed['counts']['all'] == 1 and observed['counts']['escalated'] == 1
            assert client.get(f'/api/hod-inbox/complaints/{missing_id}').status_code == 200
            assert client.post('/api/auth/login', json={'email':'hod@example.com','password':password}).status_code == 200
            assert client.get(f'/api/hod-inbox/complaints/{missing_id}').status_code == 404
            with client.websocket_connect('/api/hod-inbox/live', headers=origin) as ws:
                unrelated = ws.receive_json()
                assert missing_id not in {item['id'] for item in unrelated['notifications']}
                assert all(item['kind'] != 'routing' for item in unrelated['notifications'])
            assert client.post('/api/auth/login', json={'email':'admin@example.com','password':password}).status_code == 200
            assert client.get('/api/admin-inbox/complaints').status_code == 200
        with auth.SessionLocal() as db:
            assert db.get(EscalationRoutingIssue, missing_id) is None
            assert db.query(models.StaffAlert).filter_by(complaint_id=missing_id, kind='escalation').count() == 1
            assert db.query(models.StaffEvent).filter_by(complaint_id=missing_id, kind='escalation').count() == 1
            assert db.query(models.EscalationEmail).filter_by(complaint_id=missing_id).count() == 1
        # Category and assignment metadata no longer select a new recipient.
        cross_ids = []
        with auth.SessionLocal.begin() as db:
            selected = db.scalar(select(auth.User).where(auth.User.email == 'recovery-hod@example.com'))
            selected_id = selected.id
            for index, unit in enumerate(('Academic Affairs', 'Campus Administration', 'Student Support')):
                row = guided.Complaint(user_id=student_id, complaint_code=f'DESIGNATED-{index}', title='Cross-category synthetic fixture',
                    description='No private data', department=unit, assigned_to='Computer Engineering', status='submitted', student_reviewed='no')
                db.add(row); db.flush(); cross_ids.append(row.id)
                db.add(models.StaffCase(complaint_id=row.id, screening='eligible', accepted_at=missing_stamp-timedelta(hours=4), escalation_due_at=missing_stamp))
        with ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(lambda _: flag_overdue(), range(2)))
        with TestClient(main.app, headers=origin, base_url='https://testserver') as client:
            client.post('/api/auth/login', json={'email':'recovery-hod@example.com','password':password})
            with client.websocket_connect('/api/hod-inbox/live', headers=origin) as ws:
                delivered = ws.receive_json()
                assert set(cross_ids).issubset({item['id'] for item in delivered['notifications']})
            client.post('/api/auth/login', json={'email':'hod@example.com','password':password})
            for identity in cross_ids:
                assert client.get(f'/api/hod-inbox/complaints/{identity}').status_code == 404
        with auth.SessionLocal() as db:
            for identity in cross_ids:
                assert db.get(models.EscalationRecipient, identity).recipient_id == selected_id
                assert db.query(models.StaffAlert).filter_by(complaint_id=identity, recipient_id=selected_id).count() == 1
                assert db.query(models.EscalationEmail).filter_by(complaint_id=identity, recipient_id=selected_id).count() == 1
        print('PASS: different categories and historical assignments route to one recorded HOD; other HOD denied')
        print('PASS: missing-recipient persistence, quiet retry, recovery, live HOD delivery, exact scope and one queued email')
        print("PASS: authenticated inbox/WebSocket, /docs, acceptance timestamp, exact 4h/24h boundaries, concurrent escalation, persistent hiding")
        print("PASS: HOD read-state migration, scoped WebSocket/reconnect, persistent read state, direct concurrent resolution and terminal status")
        print("PASS: PostgreSQL assistant lookup offline, student latest, missing email milestones and cross-student/department denial")
        # New Student onboarding/recovery and atomic token consumption use only
        # synthetic users and an in-memory mock sender in this isolated DB.
        import re
        from recovery.models import StudentRecovery, AccountToken
        from recovery.service import digest
        recovery_email='2024ce99@student.uet.edu.pk'
        origin_headers={'Origin':auth.FRONTEND_ORIGIN}
        with TestClient(main.app,headers=origin_headers,base_url='https://testserver') as student_client:
            assert student_client.post('/api/auth/signup',json={'email':recovery_email,'password':password,'confirm_password':password}).status_code == 201
            assert student_client.post('/api/auth/login',json={'email':recovery_email,'password':password}).status_code == 200
            with patch('email_service.send_email') as sender:
                profile=student_client.post('/api/account/profile/setup',data={'full_name':'Synthetic Recovery Student','backup_email':'test-inbox@example.com'}).json()['profile']
            assert not profile['profile_complete'] and profile['backup_email_required']
            verify_token=re.search(r'#token=([A-Za-z0-9_-]+)',sender.call_args.args[2]).group(1)
            assert student_client.post('/api/student-recovery/verify-backup',json={'token':verify_token}).status_code == 200
            assert student_client.post('/api/student-recovery/verify-backup',json={'token':verify_token}).status_code == 400
            assert student_client.get('/api/account/profile').json()['profile']['profile_complete']
            with patch('email_service.send_email') as sender:
                known=student_client.post('/api/student-recovery/forgot-password',json={'email':recovery_email})
                unknown=student_client.post('/api/student-recovery/forgot-password',json={'email':'2024ce00@student.uet.edu.pk'})
            assert known.json() == unknown.json()
            reset_token=re.search(r'#token=([A-Za-z0-9_-]+)',sender.call_args.args[2]).group(1)
            with auth.SessionLocal() as db:
                row=db.get(AccountToken,digest(reset_token))
                assert row and row.token_hash != reset_token
                owner=db.scalar(select(auth.User).where(auth.User.email==recovery_email))
                assert db.get(StudentRecovery,owner.id).requires_backup_verification
            setup.migrate(test_engine)  # Rerun must not turn a new account into a legacy exemption.
            def consume_reset():
                with TestClient(main.app,headers=origin_headers,base_url='https://testserver') as reset_client:
                    return reset_client.post('/api/student-recovery/reset-password',json={'token':reset_token,'password':'NewMigrationPassword123!','confirm_password':'NewMigrationPassword123!'}).status_code
            with ThreadPoolExecutor(max_workers=2) as pool:
                assert sorted(pool.map(lambda _:consume_reset(),range(2))) == [200,400]
            assert student_client.get('/api/auth/me').status_code == 401
            assert student_client.post('/api/auth/login',json={'email':recovery_email,'password':'NewMigrationPassword123!'}).status_code == 200
        print('PASS: PostgreSQL recovery migration, new-profile verification, generic responses, hashed single-use tokens and concurrent reset/session revocation')
    finally:
        test_engine.dispose()
        # Only the generated database name is ever a deletion target.
        assert name.startswith("univoice_admin_schema_test_") and len(name) == 59
        with configured.connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
            connection.execute(text("SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = :name AND pid <> pg_backend_pid()"), {"name": name})
            connection.execute(text(f'DROP DATABASE "{name}"'))
        configured.dispose()
        print("Removed disposable PostgreSQL test database.")


if __name__ == "__main__":
    verify()
