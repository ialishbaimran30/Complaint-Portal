import unittest
from datetime import datetime, timedelta, timezone
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from starlette.websockets import WebSocketDisconnect
from student_sandbox import app, auth, guided, models, reset
from staff.migrate_hod_inbox import migrate

PASSWORD = "HodWorkflow123!"
ORIGIN = {"Origin": "http://localhost:5174"}


class HodWorkflowTests(unittest.TestCase):
    def setUp(self):
        reset()
        self.client = TestClient(app, headers=ORIGIN)
        with auth.SessionLocal.begin() as db:
            for email, role, department in [("hod@example.com", "hod", "Academic Affairs"),
                    ("same-hod@example.com", "hod", "Academic Affairs"),
                    ("other@example.com", "hod", "Student Support"),
                    ("admin@example.com", "admin", None), ("student@example.com", "student", None)]:
                db.add(auth.User(email=email, role=role, department=department, password_hash=auth.password_hasher.hash(PASSWORD)))
        self.login()

    def tearDown(self):
        self.client.close()

    def login(self, email="hod@example.com"):
        self.assertEqual(self.client.post("/api/auth/login", json={"email": email, "password": PASSWORD}).status_code, 200)

    def complaint(self, status="submitted", department="Academic Affairs", eligible=True):
        with auth.SessionLocal.begin() as db:
            student = db.scalar(select(auth.User).where(auth.User.role == "student"))
            index = db.query(guided.Complaint).count()
            row = guided.Complaint(user_id=student.id, complaint_code=f"HOD-{index}", title=f"Concern {index}",
                description="Original complaint", department=department, status=status, student_reviewed="no")
            db.add(row)
            db.flush()
            now = datetime.now(timezone.utc)
            db.add(models.StaffCase(complaint_id=row.id, screening="eligible" if eligible else "pending",
                accepted_at=now - timedelta(days=2), escalated_at=now - timedelta(hours=1)))
            for recipient in db.scalars(select(auth.User).where(auth.User.role == "hod", auth.User.department == department)):
                db.add(models.StaffAlert(complaint_id=row.id, recipient_id=recipient.id, kind="escalation", created_at=now - timedelta(hours=1)))
            return row.id

    def test_counts_are_global_scoped_and_independent_of_search_read_and_pages(self):
        ids = [self.complaint(status) for status in ["submitted"] * 17 + ["in_progress"] * 9 + ["resolved"] * 11]
        self.complaint(department="Student Support")
        expected = {"all": 37, "review": 17, "escalated": 26, "resolved": 11}
        self.client.get(f"/api/hod-inbox/complaints/{ids[0]}")
        for query, total in [("", 37), ("?read=read", 1), ("?read=unread", 36), ("?q=HOD-0", 1),
                ("?tab=resolved&read=unread", 11), ("?offset=30", 37), ("?department=Student%20Support", 37)]:
            response = self.client.get("/api/hod-inbox/complaints" + query)
            self.assertEqual(response.status_code, 200, response.text)
            payload = response.json()
            self.assertEqual({tab["id"]: tab["count"] for tab in payload["tabs"]}, expected)
            self.assertEqual(payload["total"], total)
            self.assertNotIn("departments", payload)
            if query == "?offset=30":
                self.assertEqual(len(payload["items"]), 7)
        endpoint = f"/api/staff/complaints/{ids[0]}/actions"
        self.assertEqual(self.client.post(endpoint, json={"action": "in_progress"}).status_code, 200)
        counts = self.client.get("/api/hod-inbox/complaints?read=unread").json()["tabs"]
        self.assertEqual({tab["id"]: tab["count"] for tab in counts}, {**expected, "review": 16})

    def test_socket_read_persistence_scope_reconnect_and_new_delivery(self):
        first = self.complaint()
        other = self.complaint(department="Student Support")
        with self.client.websocket_connect("/api/hod-inbox/live", headers=ORIGIN) as ws:
            initial = ws.receive_json()
            self.assertEqual([item["id"] for item in initial["items"]], [first])
            self.assertFalse(initial["items"][0]["is_read"])
            second = self.complaint()
            arrived = ws.receive_json()
            self.assertEqual({item["id"] for item in arrived["items"]}, {first, second})
            self.assertTrue(all(not item["is_read"] for item in arrived["items"]))
        self.assertEqual(self.client.get(f"/api/hod-inbox/complaints/{other}").status_code, 404)
        self.assertEqual(self.client.get(f"/api/hod-inbox/complaints/{first}").json()["status_label"], "Escalated")
        self.login()
        with self.client.websocket_connect("/api/hod-inbox/live", headers=ORIGIN) as ws:
            snapshot = ws.receive_json()
            self.assertEqual(len({item["id"] for item in snapshot["items"]}), 2)
            self.assertTrue(next(item for item in snapshot["items"] if item["id"] == first)["is_read"])
        self.login("same-hod@example.com")
        self.assertTrue(all(not item["is_read"] for item in self.client.get("/api/hod-inbox/complaints").json()["items"]))
        self.login()
        with auth.SessionLocal.begin() as db:
            hod_id = db.scalar(select(auth.User.id).where(auth.User.email == "hod@example.com"))
            db.add(models.StaffAlert(recipient_id=hod_id, complaint_id=first, kind="assignment"))
        unread = self.client.get("/api/hod-inbox/complaints?read=unread").json()["items"]
        self.assertIn(first, [item["id"] for item in unread])
        self.login("admin@example.com")
        self.assertEqual(self.client.get("/api/hod-inbox/complaints").status_code, 403)
        with self.assertRaises(WebSocketDisconnect):
            with self.client.websocket_connect("/api/hod-inbox/live", headers=ORIGIN):
                pass

    def test_direct_hod_actions_have_no_review_or_note_prerequisite_and_resolved_is_terminal(self):
        first, second = self.complaint(), self.complaint()
        for complaint_id in (first, second):
            payload = self.client.get(f"/api/hod-inbox/complaints/{complaint_id}").json()
            self.assertEqual([action["action"] for action in payload["available_actions"]], ["in_progress", "resolve"])
            self.assertTrue(all(not action["note_required"] for action in payload["available_actions"]))
        endpoint = f"/api/staff/complaints/{first}/actions"
        self.assertEqual(self.client.post(endpoint, json={"action": "in_progress"}).status_code, 200)
        self.assertEqual(self.client.post(endpoint, json={"action": "in_progress"}).status_code, 200)
        self.assertEqual(self.client.post(endpoint, json={"action": "resolve"}).status_code, 200)
        # A different escalated case can be resolved directly.
        self.assertEqual(self.client.post(f"/api/staff/complaints/{second}/actions", json={"action": "resolve"}).status_code, 200)
        self.assertEqual(self.client.post(endpoint, json={"action": "in_progress"}).status_code, 409)
        self.assertEqual(self.client.post(endpoint, json={"action": "resolve"}).status_code, 409)
        self.assertEqual(self.client.post(endpoint, json={"action": "review"}).status_code, 422)
        with auth.SessionLocal() as db:
            self.assertIsNone(db.get(models.StaffCase, first).reviewed_at)
            self.assertIsNotNone(db.get(models.StaffCase, first).resolved_at)
            self.assertEqual(db.query(models.StaffEvent).filter_by(complaint_id=first, kind="in_progress").count(), 1)
            self.assertEqual(db.query(models.StaffEvent).filter_by(complaint_id=first, kind="resolve").count(), 1)
        self.assertEqual(self.client.get(f"/api/hod-inbox/complaints/{first}").json()["available_actions"], [])
        self.login("student@example.com")
        payload = self.client.get(f"/api/guided/complaints/{first}").json()
        self.assertEqual(payload["status"], "resolved")
        self.assertTrue({"in_progress", "resolved"}.issubset({event["event_type"] if "event_type" in event else event["status"] for event in payload["updates"]}))

    def test_wrong_department_role_rejected_and_unaccepted_cases_cannot_be_changed(self):
        other = self.complaint(department="Student Support")
        pending = self.complaint(eligible=False)
        rejected = self.complaint(status="rejected")
        for complaint_id, status in [(other, 404), (pending, 409), (rejected, 409)]:
            self.assertEqual(self.client.post(f"/api/staff/complaints/{complaint_id}/actions", json={"action": "resolve"}).status_code, status)
        self.login("admin@example.com")
        self.assertEqual(self.client.post(f"/api/staff/complaints/{pending}/actions", json={"action": "in_progress"}).status_code, 403)

    def test_hod_read_migration_is_additive_and_repeatable(self):
        complaint_id = self.complaint()
        with auth.engine.begin() as connection:
            connection.execute(text("DROP TABLE hod_complaint_reads"))
        migrate(auth.engine)
        migrate(auth.engine)
        with auth.SessionLocal() as db:
            self.assertIsNotNone(db.get(guided.Complaint, complaint_id))
            self.assertEqual(db.query(models.StaffAlert).count(), 2)
            self.assertEqual(db.query(models.HodComplaintRead).count(), 0)
