import json
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch
from student_sandbox import auth, guided, models, reset, app
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect
from sqlalchemy import select, text
from staff.escalation import flag_overdue
from staff.migrate_admin_review import migrate
from priority_ai.models import ComplaintPriority

ORIGIN = {"Origin": "http://localhost:5174"}
PASSWORD = "AdminTest123!"


class AdminWorkflowTests(unittest.TestCase):
    def setUp(self):
        reset()
        self.client = TestClient(app, headers=ORIGIN)
        with auth.SessionLocal.begin() as db:
            for email, role, department in [("admin@example.com", "admin", None),
                    ("other-admin@example.com", "admin", None), ("student@example.com", "student", None),
                    ("hod@example.com", "hod", "Academic Affairs"), ("other-hod@example.com", "hod", "Student Support")]:
                db.add(auth.User(email=email, role=role, department=department, password_hash=auth.password_hasher.hash(PASSWORD)))
            db.flush()
            from staff.designation import configure
            configure(db, 'hod@example.com')
        self.login()

    def tearDown(self):
        self.client.close()

    def login(self, email="admin@example.com"):
        response = self.client.post("/api/auth/login", json={"email": email, "password": PASSWORD})
        self.assertEqual(response.status_code, 200)

    def complaint(self):
        with auth.SessionLocal.begin() as db:
            student = db.scalar(select(auth.User).where(auth.User.email == "student@example.com"))
            count = db.query(guided.Complaint).count()
            row = guided.Complaint(user_id=student.id, complaint_code=f"ADMIN-{count}", title=f"Concern {count}",
                description="Student description", department="Academic Affairs", status="submitted", student_reviewed="no")
            db.add(row)
            db.flush()
            db.add(ComplaintPriority(complaint_id=row.id, priority_level="LOW", ai_priority_reason="Controlled standard fixture", priority_review_status="auto_classified", escalation_route="standard"))
            db.add(guided.ComplaintUpdate(complaint_id=row.id, event_type="submitted", message="Complaint submitted."))
            return row.id

    def action(self, complaint_id, action, **values):
        return self.client.post(f"/api/admin-inbox/complaints/{complaint_id}/actions", json={"action": action, **values})

    def accept(self, complaint_id):
        self.assertEqual(self.client.get(f"/api/admin-inbox/complaints/{complaint_id}").status_code, 200)
        self.assertEqual(self.action(complaint_id, "acknowledge").status_code, 200)
        self.assertEqual(self.action(complaint_id, "approve").status_code, 200)

    def test_open_acknowledge_decide_is_enforced_in_both_action_routes(self):
        complaint_id = self.complaint()
        row = self.client.get("/api/admin-inbox/complaints").json()["items"][0]
        self.assertFalse(row["is_read"])
        self.assertEqual(row["status_label"], "Pending review")
        self.assertEqual(self.action(complaint_id, "acknowledge").status_code, 409)
        self.assertEqual(self.action(complaint_id, "approve").status_code, 409)
        detail = self.client.get(f"/api/admin-inbox/complaints/{complaint_id}").json()
        self.assertTrue(detail["is_read"])
        self.assertFalse(next(a for a in detail["actions"] if a["action"] == "approve")["enabled"])
        self.assertEqual(self.action(complaint_id, "approve").status_code, 409)
        self.assertEqual(self.client.post(f"/api/staff/complaints/{complaint_id}/actions", json={"action": "reject", "note": "Reason"}).status_code, 409)
        self.assertEqual(self.action(complaint_id, "acknowledge").status_code, 200)
        self.assertEqual(self.action(complaint_id, "acknowledge").status_code, 200)
        self.assertEqual(self.action(complaint_id, "approve").status_code, 200)
        self.login("student@example.com")
        payload = self.client.get(f"/api/guided/complaints/{complaint_id}").json()
        self.assertEqual(payload["status"], "submitted")
        self.assertIn("Accepted by Admin", [event["message"] for event in payload["updates"]])
        with auth.SessionLocal() as db:
            self.assertIsNotNone(db.get(models.StaffCase, complaint_id).accepted_at)
            self.assertEqual(db.query(models.StaffEvent).filter_by(complaint_id=complaint_id, kind="acknowledge").count(), 1)

    def test_bulk_decisions_require_every_selected_case_to_be_opened_and_acknowledged(self):
        first, second = self.complaint(), self.complaint()
        self.client.get(f"/api/admin-inbox/complaints/{first}")
        self.action(first, "acknowledge")
        response = self.client.post("/api/admin-inbox/screening", json={"complaint_ids": [first, second], "action": "approve"})
        self.assertEqual(response.status_code, 409)
        with auth.SessionLocal() as db:
            self.assertIsNone(db.get(models.StaffCase, first).accepted_at)
        self.client.get(f"/api/admin-inbox/complaints/{second}")
        self.action(second, "acknowledge")
        self.assertEqual(self.client.post("/api/admin-inbox/screening", json={"complaint_ids": [first, second], "action": "approve"}).status_code, 200)

    def test_rejection_reason_is_required_public_and_never_escalates(self):
        complaint_id = self.complaint()
        self.client.get(f"/api/admin-inbox/complaints/{complaint_id}")
        self.action(complaint_id, "acknowledge")
        self.assertEqual(self.action(complaint_id, "reject", note=" ").status_code, 422)
        self.assertEqual(self.action(complaint_id, "reject", note="Please contact the examination office.").status_code, 200)
        self.assertEqual(self.action(complaint_id, "escalate").status_code, 409)
        # Even legacy bad data with an old acceptance time must not escalate.
        with auth.SessionLocal.begin() as db:
            case = db.get(models.StaffCase, complaint_id)
            case.accepted_at = datetime.now(timezone.utc) - timedelta(days=8)
            case.escalation_due_at = None  # Fixture timeline deliberately changed.
            case.screening = "eligible"
        flag_overdue()
        with auth.SessionLocal() as db:
            self.assertIsNone(db.get(models.StaffCase, complaint_id).escalated_at)
        self.login("student@example.com")
        payload = self.client.get(f"/api/guided/complaints/{complaint_id}").json()
        self.assertEqual(payload["status"], "rejected")
        self.assertEqual(payload["rejection_reason"], "Please contact the examination office.")
        self.assertIn(payload["rejection_reason"], json.dumps(payload["updates"]))

    def test_manual_and_automatic_escalation_share_exact_threshold_and_retry_safely(self):
        now = datetime(2026, 12, 20, tzinfo=timezone.utc)
        first, second = self.complaint(), self.complaint()
        self.accept(first)
        self.accept(second)
        with auth.SessionLocal.begin() as db:
            for complaint_id in (first, second):
                db.get(models.StaffCase, complaint_id).accepted_at = now - timedelta(hours=24) + timedelta(seconds=1)
                db.get(models.StaffCase, complaint_id).escalation_due_at = None  # Fixture timeline deliberately changed.
        with patch("staff.workflow.utc_now", return_value=now), patch("staff.escalation.utc_now", return_value=now):
            self.assertEqual(self.action(first, "escalate").status_code, 409)
            flag_overdue()
            with auth.SessionLocal() as db:
                self.assertEqual(db.query(models.StaffAlert).count(), 0)
            with auth.SessionLocal.begin() as db:
                for complaint_id in (first, second):
                    db.get(models.StaffCase, complaint_id).accepted_at = now - timedelta(hours=24)
                    db.get(models.StaffCase, complaint_id).escalation_due_at = None  # Fixture timeline deliberately changed.
            self.assertEqual(self.action(first, "escalate").status_code, 200)
            flag_overdue()
            flag_overdue()
            self.assertEqual(self.action(second, "escalate").status_code, 200)
        with auth.SessionLocal() as db:
            for complaint_id in (first, second):
                self.assertEqual(db.query(models.StaffEvent).filter_by(complaint_id=complaint_id, kind="escalation").count(), 1)
                self.assertEqual(db.query(models.StaffAlert).filter_by(complaint_id=complaint_id, kind="escalation").count(), 1)
        self.login("hod@example.com")
        self.assertEqual(self.client.get("/api/hod-inbox/complaints?tab=escalated").json()["total"], 2)
        self.login("other-hod@example.com")
        self.assertEqual(self.client.get("/api/hod-inbox/complaints").json()["total"], 0)
        self.assertEqual(self.client.get(f"/api/hod-inbox/complaints/{first}").status_code, 404)

    def test_closed_unaccepted_and_already_escalated_cases_are_skipped(self):
        for status in ("resolved", "rejected", "submitted"):
            complaint_id = self.complaint()
            if status != "submitted":
                self.accept(complaint_id)
                with auth.SessionLocal.begin() as db:
                    db.get(guided.Complaint, complaint_id).status = status
                    db.get(models.StaffCase, complaint_id).accepted_at = datetime.now(timezone.utc) - timedelta(days=8)
                    db.get(models.StaffCase, complaint_id).escalation_due_at = None  # Fixture timeline deliberately changed.
        flag_overdue()
        with auth.SessionLocal() as db:
            self.assertEqual(db.query(models.StaffAlert).count(), 0)

    def test_admin_socket_is_role_scoped_does_not_mark_read_and_reconciles_reconnect(self):
        first = self.complaint()
        with self.client.websocket_connect("/api/admin-inbox/live", headers=ORIGIN) as ws:
            initial = ws.receive_json()
            self.assertFalse(initial["items"][0]["is_read"])
            self.assertEqual(initial["items"][0]["complaint_code"], "ADMIN-0")
            self.assertEqual(initial["items"][0]["title"], "Concern 0")
            self.assertIsNotNone(initial["items"][0]["created_at"])
            second = self.complaint()
            changed = ws.receive_json()
            self.assertEqual(changed["counts"]["all"], 2)
            self.assertTrue(all(not item["is_read"] for item in changed["items"]))
        self.client.get(f"/api/admin-inbox/complaints/{first}")
        with self.client.websocket_connect("/api/admin-inbox/live", headers=ORIGIN) as ws:
            snapshot = ws.receive_json()
            self.assertEqual(len({item["id"] for item in snapshot["items"]}), 2)
            self.assertTrue(next(item for item in snapshot["items"] if item["id"] == first)["is_read"])
            self.assertFalse(next(item for item in snapshot["items"] if item["id"] == second)["is_read"])
        self.login("other-admin@example.com")
        self.assertTrue(all(not item["is_read"] for item in self.client.get("/api/admin-inbox/complaints").json()["items"]))
        self.login("student@example.com")
        with self.assertRaises(WebSocketDisconnect):
            with self.client.websocket_connect("/api/admin-inbox/live", headers=ORIGIN):
                pass

    def test_migration_backfills_acceptance_from_events_without_changing_history(self):
        complaint_id = self.complaint()
        stamp = datetime.now(timezone.utc) - timedelta(days=8)
        with auth.SessionLocal.begin() as db:
            db.add(models.StaffCase(complaint_id=complaint_id, screening="eligible"))
            db.add(models.StaffEvent(complaint_id=complaint_id, kind="approve", note="Legacy acceptance", created_at=stamp))
        with auth.engine.begin() as connection:
            connection.execute(text("ALTER TABLE staff_cases DROP COLUMN accepted_at"))
        migrate(auth.engine)
        migrate(auth.engine)
        with auth.SessionLocal() as db:
            self.assertEqual(db.get(models.StaffCase, complaint_id).accepted_at, stamp)
            self.assertEqual(db.query(models.StaffEvent).count(), 1)
            self.assertEqual(db.query(guided.Complaint).count(), 1)

    def test_no_manual_assignment_and_escalation_routes_without_it(self):
        complaint_id = self.complaint()
        self.accept(complaint_id)
        payload = self.client.get(f"/api/admin-inbox/complaints/{complaint_id}").json()
        self.assertNotIn("assign", [action["action"] for action in payload["actions"]])
        for path in ("/api/admin-inbox", "/api/staff"):
            self.assertEqual(self.client.post(f"{path}/complaints/{complaint_id}/actions",
                json={"action": "assign", "value": "Academic Affairs"}).status_code, 422)
        with auth.SessionLocal.begin() as db:
            self.assertIsNone(db.get(guided.Complaint, complaint_id).assigned_to)
            db.get(models.StaffCase, complaint_id).accepted_at = datetime.now(timezone.utc) - timedelta(hours=24)
            db.get(models.StaffCase, complaint_id).escalation_due_at = None  # Fixture timeline deliberately changed.
        flag_overdue()
        self.login("hod@example.com")
        self.assertEqual(self.client.get(f"/api/hod-inbox/complaints/{complaint_id}").status_code, 200)
        self.login("other-hod@example.com")
        self.assertEqual(self.client.get(f"/api/hod-inbox/complaints/{complaint_id}").status_code, 404)

    def test_rejection_and_staff_notes_enforce_255_words_in_all_action_routes(self):
        first, second = self.complaint(), self.complaint()
        for complaint_id in (first, second):
            self.client.get(f"/api/admin-inbox/complaints/{complaint_id}")
            self.assertEqual(self.action(complaint_id, "acknowledge").status_code, 200)
        too_long, valid = "word " * 256, "word " * 255
        response = self.client.post("/api/admin-inbox/screening", json={"complaint_ids": [first, second], "action": "reject", "note": too_long})
        self.assertEqual(response.status_code, 422)
        self.assertIn("255 words", response.json()["detail"])
        for complaint_id, route in ((first, "admin-inbox"), (second, "staff")):
            path = f"/api/{route}/complaints/{complaint_id}/actions"
            self.assertEqual(self.client.post(path, json={"action": "reject", "note": too_long}).status_code, 422)
            self.assertEqual(self.client.post(path, json={"action": "reject", "note": valid}).status_code, 200)
        third = self.complaint()
        self.accept(third)
        with auth.SessionLocal.begin() as db:
            db.get(models.StaffCase, third).accepted_at = datetime.now(timezone.utc) - timedelta(days=8)
            db.get(models.StaffCase, third).escalation_due_at = None  # Fixture timeline deliberately changed.
        flag_overdue()
        self.login("hod@example.com")
        for action in ("in_progress", "resolve"):
            path = f"/api/staff/complaints/{third}/actions"
            response = self.client.post(path, json={"action": action, "note": too_long})
            self.assertEqual(response.status_code, 422, response.text)
            self.assertEqual(self.client.post(path, json={"action": action, "note": valid}).status_code, 200)

    def test_old_long_records_are_still_readable_and_not_revalidated(self):
        complaint_id = self.complaint()
        old_text = "Original text " * 300
        with auth.SessionLocal.begin() as db:
            db.get(guided.Complaint, complaint_id).description = old_text
            db.add(models.StaffEvent(complaint_id=complaint_id, kind="review", note=old_text))
        payload = self.client.get(f"/api/admin-inbox/complaints/{complaint_id}").json()
        self.assertEqual(payload["description"], old_text)
        self.assertEqual(payload["staff_history"][0]["note"], old_text)
        self.assertEqual(self.action(complaint_id, "acknowledge").status_code, 200)
        self.assertEqual(self.action(complaint_id, "approve").status_code, 200)
        self.login("student@example.com")
        self.assertEqual(self.client.get(f"/api/guided/complaints/{complaint_id}").json()["description"], old_text)

    def test_priority_classifier_remains_but_legacy_inbox_priority_filters_are_ignored(self):
        from priority import classify_priority
        for title, description in [("URGENT: leak", ""), ("Help", "Please treat this as urgent."), ("(urgent)", "")]:
            self.assertEqual(classify_priority(title, description), "urgent")
        self.assertEqual(classify_priority("Nonurgently", "Urgency alone is not the keyword."), "standard")
        self.assertEqual(classify_priority("Broken tap", "How urgent is the issue?\nLow\n\nTell us what happened\nA tap drips."), "standard")
        self.assertEqual(classify_priority("Broken tap", "How urgent is the issue?\nLow\n\nTell us what happened\nThis is urgent."), "urgent")
        urgent, standard = self.complaint(), self.complaint()
        with auth.SessionLocal.begin() as db:
            db.get(guided.Complaint, urgent).description = "This is URGENT!"
        self.client.get(f"/api/admin-inbox/complaints/{urgent}")
        for query, expected in [("priority=urgent", [standard, urgent]), ("priority=standard&read=unread", [standard]),
                ("priority=urgent&read=read&q=ADMIN-&tab=all&limit=1&offset=99", [urgent]),
                ("priority=urgent&read=unread", [standard]), ("priority=urgent&tab=resolved", [])]:
            payload = self.client.get("/api/admin-inbox/complaints?" + query).json()
            self.assertEqual([item["id"] for item in payload["items"]], expected)
            self.assertEqual(payload["total"], len(expected))
            self.assertEqual(payload["offset"], 0)
            self.assertEqual(payload["tabs"][0]["count"], 2)
        self.assertEqual(self.client.get("/api/admin-inbox/complaints?priority=bogus").status_code, 200)

    def test_dashboard_removal_is_persistent_admin_only_and_preserves_workflow(self):
        complaint_id = self.complaint()
        self.accept(complaint_id)
        path = f"/api/admin-inbox/complaints/{complaint_id}/dashboard-removal"
        self.login("student@example.com")
        self.assertEqual(self.client.post(path).status_code, 403)
        self.login("hod@example.com")
        self.assertEqual(self.client.post(path).status_code, 403)
        self.login()
        for _ in range(2):
            self.assertEqual(self.client.post(path).status_code, 200)
        payload = self.client.get("/api/admin-inbox/complaints?offset=15").json()
        self.assertEqual((payload["total"], payload["offset"]), (0, 0))
        self.assertTrue(all(tab["count"] == 0 for tab in payload["tabs"]))
        for _ in range(2):
            with self.client.websocket_connect("/api/admin-inbox/live", headers=ORIGIN) as ws:
                self.assertEqual(ws.receive_json()["items"], [])
        self.login("other-admin@example.com")
        self.assertEqual(self.client.get("/api/admin-inbox/complaints").json()["total"], 0)
        with auth.SessionLocal.begin() as db:
            self.assertEqual(db.query(models.AdminDashboardRemoval).count(), 1)
            self.assertEqual(db.query(models.StaffEvent).filter_by(kind="dashboard_remove").count(), 1)
            db.get(models.StaffCase, complaint_id).accepted_at = datetime.now(timezone.utc) - timedelta(days=8)
            db.get(models.StaffCase, complaint_id).escalation_due_at = None  # Fixture timeline deliberately changed.
        flag_overdue()
        self.login("hod@example.com")
        self.assertEqual(self.client.get(f"/api/hod-inbox/complaints/{complaint_id}").status_code, 200)
        self.login("student@example.com")
        self.assertEqual(self.client.get(f"/api/guided/complaints/{complaint_id}").status_code, 200)

    def test_legacy_urgent_four_hour_boundary_matches_manual_and_automatic_rules(self):
        from staff.workflow import escalation_available_at
        urgent, standard, unknown = self.complaint(), self.complaint(), self.complaint()
        with auth.SessionLocal.begin() as db:
            db.get(guided.Complaint, urgent).title = "Urgent: broken equipment"
            db.get(ComplaintPriority, urgent).escalation_route = "urgent"
            db.get(ComplaintPriority, urgent).priority_level = "HIGH"
        with patch('staff.workflow.acceptance_deadline', side_effect=lambda c,t:t+timedelta(hours=4)):
            self.accept(urgent)
        self.accept(standard)
        start = datetime(2026, 12, 20, tzinfo=timezone.utc)
        with auth.SessionLocal.begin() as db:
            for complaint_id in (urgent, standard):
                db.get(models.StaffCase, complaint_id).accepted_at = start
                db.get(models.StaffCase, complaint_id).escalation_due_at = None  # Fixture timeline deliberately changed.
            db.add(models.StaffCase(complaint_id=unknown, screening="eligible"))
            self.assertEqual(escalation_available_at(db.get(models.StaffCase, urgent), db.get(guided.Complaint, urgent)), start + timedelta(hours=4))
        boundary = start + timedelta(hours=4)
        for now, ready in [(boundary - timedelta(microseconds=1), False), (boundary, True)]:
            with patch("staff.workflow.utc_now", return_value=now), patch("staff.escalation.utc_now", return_value=now):
                if not ready:
                    self.assertEqual(self.action(urgent, "escalate").status_code, 409)
                flag_overdue()
                flag_overdue()
                self.assertEqual(self.action(standard, "escalate").status_code, 409)
                with auth.SessionLocal() as db:
                    self.assertEqual(db.get(models.StaffCase, urgent).escalated_at is not None, ready)
                    self.assertIsNone(db.get(models.StaffCase, standard).escalated_at)
                    self.assertIsNone(db.get(models.StaffCase, unknown).escalated_at)
        with patch("staff.workflow.utc_now", return_value=boundary):
            self.assertEqual(self.action(urgent, "escalate").status_code, 200)
        with auth.SessionLocal() as db:
            self.assertEqual(db.query(models.StaffEvent).filter_by(complaint_id=urgent, kind="escalation").count(), 1)
            self.assertEqual(db.query(models.StaffAlert).filter_by(complaint_id=urgent, kind="escalation").count(), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
