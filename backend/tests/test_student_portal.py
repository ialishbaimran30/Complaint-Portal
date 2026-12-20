"""Run with Python 3.10+; dependencies: backend/requirements.txt and httpx.

Uses an in-memory database and temporary upload folder, with .env loading disabled.
"""
import json
import unittest
import re
from unittest.mock import patch
from datetime import datetime, timezone
from io import BytesIO

from student_sandbox import auth, account, guided, seed_guided, models, reset, app
from fastapi.testclient import TestClient
from sqlalchemy import select
from PIL import Image
from student_models import StudentPhoto, StudentNotificationState
from student_migrate import migrate
from starlette.websockets import WebSocketDisconnect

ORIGIN = {"Origin": "http://localhost:5174"}
PASSWORD = "UniVoiceTest123!"
EMAIL = "2024ce71@student.uet.edu.pk"

class StudentPortalTests(unittest.TestCase):
    def setUp(self):
        reset()
        self.client = TestClient(app, headers=ORIGIN)

    def tearDown(self):
        self.client.close()

    def signup(self, email=EMAIL):
        return self.client.post("/api/auth/signup", json={
            "email": email, "password": PASSWORD, "confirm_password": PASSWORD,
        })

    def login(self, email=EMAIL, role=None):
        body = {"email": email, "password": PASSWORD}
        if role:
            body["expected_role"] = role
        return self.client.post("/api/auth/login", json=body)

    def student(self):
        self.assertEqual(self.signup().status_code, 201)
        self.assertEqual(self.login().status_code, 200)

    def verify_backup(self):
        with patch('email_service.send_email') as sender:
            result = self.client.patch('/api/account/profile', json={'backup_email':'backup@example.com'})
        self.assertEqual(result.status_code, 200, result.text)
        token = re.search(r'#token=([A-Za-z0-9_-]+)', sender.call_args.args[2]).group(1)
        self.assertEqual(self.client.post('/api/student-recovery/verify-backup', json={'token':token}).status_code, 200)

    def answers(self, type_id):
        questions = self.client.get(f"/api/guided/types/{type_id}/questions").json()["questions"]
        return {q["field_key"]: (q["options"][0] if q["input_type"] == "select" else
                                "The lab equipment stopped working.\nPlease arrange a repair.")
                for q in questions if q["required"]}

    def submit(self, type_id=1, answers=None):
        return self.client.post("/api/guided/submit", data={
            "type_id": type_id, "answers": json.dumps(answers or self.answers(type_id)),
        })

    def test_signup_login_and_email_examples(self):
        page = self.client.get("/api/auth/page/signup").json()
        self.assertEqual(page["fields"][0]["placeholder"], EMAIL)
        self.assertEqual(self.signup("someone@example.com").status_code, 422)
        self.assertEqual(self.signup().status_code, 201)
        self.assertEqual(self.signup().status_code, 409)
        bad = self.client.post("/api/auth/login", json={"email": EMAIL, "password": "wrong"})
        self.assertEqual(bad.status_code, 401)
        self.assertEqual(self.login().json()["user"]["dashboard_path"], "/dashboard")
        self.assertIn("httponly", self.login().headers["set-cookie"].lower())
        self.assertEqual(self.client.get("/api/auth/me").status_code, 200)

    def test_admin_tab_badges_use_all_rows_and_overlap_independently_of_filters(self):
        self.student()
        self.assertEqual(self.client.get("/api/admin-inbox/complaints").status_code, 403)
        with auth.SessionLocal.begin() as db:
            student = db.scalar(select(auth.User).where(auth.User.email == EMAIL))
            statuses = ["resolved"] * 10 + ["rejected"] * 7 + ["in_progress"] * 9 + ["submitted"] * 11
            ids = []
            for index, status in enumerate(statuses):
                complaint = guided.Complaint(user_id=student.id, complaint_code=f"UV-ADMIN-{index:03}",
                    title="Needle" if index == 0 else f"Complaint {index}", description="Student concern",
                    department="Academic Affairs", status=status, student_reviewed="no")
                db.add(complaint)
                db.flush()
                ids.append(complaint.id)
                db.add(models.StaffCase(complaint_id=complaint.id, screening="pending",
                    escalated_at=datetime.now(timezone.utc) if index % 3 == 0 else None))
            db.add(auth.User(email="admin-counts@example.com", role="admin", password_hash=auth.password_hasher.hash(PASSWORD)))
        self.login("admin-counts@example.com", "admin")
        expected = {"all": 37, "escalated": 13, "resolved": 10, "rejected": 7}
        for query, total in [("", 37), ("?offset=30", 37), ("?tab=resolved", 10),
                             ("?tab=rejected", 7), ("?tab=escalated", 13), ("?q=Needle", 1),
                             ("?read=read", 0), ("?tab=pending", 37), ("?tab=open", 37)]:
            response = self.client.get("/api/admin-inbox/complaints" + query)
            self.assertEqual(response.status_code, 200, response.text)
            data = response.json()
            self.assertEqual({tab["id"]: tab["count"] for tab in data["tabs"]}, expected)
            self.assertEqual(data["total"], total)
            if query == "?offset=30":
                self.assertEqual(len(data["items"]), 7)
            if query == "?q=Needle":
                self.assertEqual(data["items"][0]["id"], ids[0])
                self.assertEqual(data["items"][0]["status"], "resolved")
                self.assertTrue(data["items"][0]["escalated_at"])
        self.assertEqual(self.client.post(f"/api/admin-inbox/complaints/{ids[0]}/read").status_code, 200)
        for read, total in [("read", 1), ("unread", 36)]:
            data = self.client.get(f"/api/admin-inbox/complaints?read={read}").json()
            self.assertEqual(data["total"], total)
            self.assertEqual({tab["id"]: tab["count"] for tab in data["tabs"]}, expected)

    def test_update_pagination_ranges_and_dashboard_preview_are_owner_scoped(self):
        self.student()
        complaint_id = self.submit().json()["complaint"]["id"]
        with auth.SessionLocal.begin() as db:
            for index in range(18):
                db.add(guided.ComplaintUpdate(complaint_id=complaint_id, event_type="in_progress", message=f"Update {index}"))
        first = self.client.get("/api/guided/updates?limit=15&offset=0").json()
        second = self.client.get("/api/guided/updates?limit=15&offset=15").json()
        self.assertEqual((first["total"], len(first["updates"]), first["offset"]), (19, 15, 0))
        self.assertEqual((second["total"], len(second["updates"]), second["offset"]), (19, 4, 15))
        self.assertFalse({item["id"] for item in first["updates"]} & {item["id"] for item in second["updates"]})
        preview = self.client.get("/api/guided/dashboard").json()["latest_updates"]
        self.assertEqual([item["id"] for item in preview], [item["id"] for item in first["updates"][:4]])
        self.signup("2024ce72@student.uet.edu.pk")
        self.login("2024ce72@student.uet.edu.pk")
        self.assertEqual(self.client.get("/api/guided/updates?limit=15").json()["total"], 0)

    def test_legacy_student_and_staff_logins_are_preserved(self):
        for role in ("student", "admin", "hod"):
            email = f"legacy-{role}@example.com"
            with auth.SessionLocal.begin() as db:
                db.add(auth.User(email=email, role=role, password_hash=auth.password_hasher.hash(PASSWORD)))
            response = self.login(email, role if role != "student" else None)
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.json()["user"]["role"], role)
            if role != "student":
                page = self.client.get(f"/api/auth/page/login?as_role={role}").json()
                self.assertNotEqual(page["fields"][0]["placeholder"], EMAIL)
        self.assertEqual(self.login("legacy-admin@example.com", "hod").status_code, 403)

    def test_profile_completion_is_persistent_and_get_does_not_overwrite(self):
        self.student()
        self.assertFalse(self.client.get("/api/account/profile").json()["profile"]["profile_complete"])
        for invalid in (" ", None):
            self.assertEqual(self.client.patch("/api/account/profile", json={"full_name": invalid}).status_code, 422)
        saved = self.client.patch("/api/account/profile", json={"full_name": " Test Student ", "phone_number": None})
        self.assertEqual(saved.status_code, 200)
        self.assertFalse(saved.json()["profile"]["profile_complete"])
        self.verify_backup()
        self.client.post("/api/auth/logout")
        self.login()
        self.assertTrue(self.client.get("/api/account/profile").json()["profile"]["profile_complete"])
        with auth.SessionLocal.begin() as db:
            user = db.scalar(select(auth.User).where(auth.User.email == EMAIL))
            user.department = "Existing department"
            user.student_id = "Existing ID"
        profile = self.client.get("/api/account/profile").json()["profile"]
        self.assertEqual(profile["department"], "Existing department")
        self.assertEqual(profile["student_id"], "Existing ID")

    def test_all_four_categories_submit_without_summary(self):
        self.student()
        types = self.client.get("/api/guided/types").json()
        self.assertEqual(len(types), 4)
        for category in types:
            with self.subTest(category=category["code"]):
                questions = self.client.get(f"/api/guided/types/{category['id']}/questions").json()["questions"]
                self.assertNotIn("summary", [q["field_key"] for q in questions])
                details = next(q for q in questions if q["field_key"] == "details")
                self.assertEqual((details["label"], details["input_type"], details["required"]),
                                 ("Tell us what happened", "textarea", True))
                answers = self.answers(category["id"])
                invalid = {**answers, "details": " "}
                self.assertEqual(self.submit(category["id"], invalid).status_code, 422)
                response = self.submit(category["id"], answers)
                self.assertEqual(response.status_code, 201, response.text)
                record = response.json()["complaint"]
                self.assertTrue(record["complaint_code"].startswith("UV-"))
                payload = self.client.get(f"/api/guided/complaints/{record['id']}").json()
                self.assertEqual(payload["title"], " ".join(answers["details"].split())[:100])
                self.assertNotIn("priority", payload)
                self.assertEqual({a["field_key"]: a["answer"] for a in payload["answers"] if a["answer"]}, answers)

    def test_urgent_keyword_in_description_is_saved_even_beyond_short_subject(self):
        self.student()
        answers = self.answers(1)
        answers["details"] = "Equipment has stopped working. " * 8 + "This is URGENT."
        response = self.submit(1, answers)
        self.assertEqual(response.status_code, 201, response.text)
        complaint_id = response.json()["complaint"]["id"]
        payload = self.client.get(f"/api/guided/complaints/{complaint_id}").json()
        self.assertNotIn("URGENT", payload["title"])
        self.assertNotIn("priority", payload)
        with auth.SessionLocal() as db:
            self.assertEqual(db.get(guided.Complaint, complaint_id).priority, "urgent")

    def test_free_text_word_boundaries_and_stricter_character_limits(self):
        self.student()
        valid = self.answers(1)
        valid["details"] = "word " * 255
        response = self.submit(1, valid)
        self.assertEqual(response.status_code, 201, response.text)
        self.assertEqual(self.submit(1, {**valid, "details": "word " * 256}).status_code, 422)
        response = self.submit(1, {**valid, "details": "word " * 256})
        self.assertIn("255 words", response.json()["detail"])
        # Database-backed short answers retain their 200-character restriction.
        response = self.submit(1, {**valid, "course": "x" * 201})
        self.assertEqual(response.status_code, 422)
        with auth.SessionLocal() as db:
            self.assertEqual(db.query(guided.Complaint).count(), 1)

    def test_legacy_questions_and_answers_survive_repeat_seed(self):
        self.student()
        with auth.SessionLocal.begin() as db:
            db.add(guided.GuidedQuestion(type_id=1, field_key="summary", label="Original summary", input_type="text", required=True))
            question = db.scalar(select(guided.GuidedQuestion).where(guided.GuidedQuestion.type_id == 1, guided.GuidedQuestion.field_key == "details"))
            question.label = "Old details question"
        # Works against an old question configuration before seed/migration.
        response = self.submit()
        self.assertEqual(response.status_code, 201, response.text)
        complaint_id = response.json()["complaint"]["id"]
        legacy = {"summary": "Old subject", "details": "Old description", "retired_field": "Keep this answer"}
        with auth.SessionLocal.begin() as db:
            submission = db.scalar(select(guided.GuidedSubmission).where(guided.GuidedSubmission.complaint_id == complaint_id))
            submission.answers_json = json.dumps(legacy)
            before = db.query(guided.GuidedQuestion).count()
        seed_guided.seed()
        seed_guided.seed()
        with auth.SessionLocal() as db:
            self.assertEqual(db.query(guided.GuidedQuestion).count(), before)
        payload = self.client.get(f"/api/guided/complaints/{complaint_id}").json()
        self.assertEqual({a["field_key"]: a["answer"] for a in payload["answers"]}, legacy)
        self.assertEqual(self.submit().status_code, 201)

    def test_update_feed_includes_all_public_events_and_hides_staff_notes(self):
        self.student()
        complaint_id = self.submit().json()["complaint"]["id"]
        rejected_id = self.submit().json()["complaint"]["id"]
        with auth.SessionLocal.begin() as db:
            db.add_all([auth.User(email=f"{role}@example.com", role=role, department="Academic Affairs",
                                 password_hash=auth.password_hasher.hash(PASSWORD)) for role in ("admin", "hod")])
        self.login("admin@example.com", "admin")
        for opened_id in (complaint_id, rejected_id):
            self.client.get(f"/api/admin-inbox/complaints/{opened_id}")
        self.client.post(f"/api/admin-inbox/complaints/{rejected_id}/actions", json={"action": "acknowledge"})
        rejected = self.client.post(f"/api/admin-inbox/complaints/{rejected_id}/actions",
                                    json={"action": "reject", "note": "Outside the department's remit"})
        self.assertEqual(rejected.status_code, 200, rejected.text)
        for action in ("acknowledge", "approve"):
            response = self.client.post(f"/api/admin-inbox/complaints/{complaint_id}/actions", json={"action": action})
            self.assertEqual(response.status_code, 200, response.text)
        # Preserve visibility of historical assignment events/records, although
        # new manual assignment is no longer an available action.
        with auth.SessionLocal.begin() as db:
            db.get(guided.Complaint, complaint_id).assigned_to = "Academic Affairs"
            db.add(guided.ComplaintUpdate(complaint_id=complaint_id, event_type="assigned", message="Assigned to Academic Affairs."))
            db.add(guided.ComplaintUpdate(complaint_id=complaint_id, event_type="in_progress", message="Complaint status changed to In progress."))
            db.add(guided.ComplaintUpdate(complaint_id=complaint_id, event_type="awaiting_review", message="Historical student review requested."))
            db.add(models.StaffEvent(complaint_id=complaint_id, kind="status", note="PRIVATE HISTORICAL STATUS NOTE"))
        self.assertEqual(self.client.post(f"/api/staff/complaints/{complaint_id}/actions",
            json={"action": "status", "value": "awaiting_review", "note": "PRIVATE STATUS NOTE"}).status_code, 403)
        self.login("hod@example.com", "hod")
        for action in ("in_progress", "resolve"):
            self.assertEqual(self.client.post(f"/api/staff/complaints/{complaint_id}/actions",
                json={"action": action, "note": "PRIVATE STAFF NOTE"}).status_code, 200)
        self.assertEqual(self.login().status_code, 200)
        # More than the old 10-event cap must be returned.
        with auth.SessionLocal.begin() as db:
            for _ in range(12):
                db.add(guided.ComplaintUpdate(complaint_id=complaint_id, event_type="in_progress", message="Public status update."))
        response = self.client.get("/api/guided/dashboard")
        self.assertEqual(response.status_code, 200, response.text)
        payload = response.json()
        events = payload["latest_updates"]
        self.assertEqual(len(events), 4)
        history = self.client.get("/api/guided/updates?limit=100").json()
        self.assertGreater(history["total"], 10)
        events = history["updates"]
        self.assertEqual(payload["statistics"]["resolved"], 1)
        self.assertTrue({"submitted", "acknowledged", "accepted", "rejected", "assigned", "in_progress", "awaiting_review", "resolved"}.issubset({e["status"] for e in events}))
        self.assertNotIn("PRIVATE", json.dumps(payload))
        self.assertNotIn("PRIVATE", json.dumps(history))
        self.assertIn("Outside the department's remit", json.dumps(history))

    def test_profile_photo_is_validated_atomic_private_and_persistent(self):
        self.student()
        for filename, data, mime in [("fake.png", b"not an image", "image/png"),
                                     ("photo.svg", b"<svg></svg>", "image/svg+xml"),
                                     ("large.png", b"x" * (2 * 1024 * 1024 + 1), "image/png")]:
            response = self.client.post("/api/account/profile/setup", data={"full_name": "Student"},
                                        files={"photo": (filename, data, mime)})
            self.assertEqual(response.status_code, 422)
            self.assertFalse(self.client.get("/api/account/profile").json()["profile"]["profile_complete"])
        pixels = BytesIO()
        Image.new("RGB", (700, 600), "blue").save(pixels, "PNG")
        response = self.client.post("/api/account/profile/setup", data={"full_name": "Photo Student"},
                                    files={"photo": ("portrait.png", pixels.getvalue(), "image/png")})
        self.assertEqual(response.status_code, 200, response.text)
        profile = response.json()["profile"]
        self.assertFalse(profile["profile_complete"])
        self.verify_backup()
        self.assertTrue(self.client.get('/api/account/profile').json()['profile']['profile_complete'])
        self.assertTrue(profile["photo_url"])
        saved = self.client.get(profile["photo_url"])
        self.assertEqual(saved.status_code, 200)
        self.assertEqual(saved.headers["content-type"], "image/png")
        image = Image.open(BytesIO(saved.content))
        self.assertLessEqual(max(image.size), 512)
        self.client.post("/api/auth/logout")
        self.login()
        self.assertEqual(self.client.get("/api/account/profile").json()["profile"]["photo_url"], profile["photo_url"])
        self.signup("2024ce72@student.uet.edu.pk")
        self.login("2024ce72@student.uet.edu.pk")
        self.assertEqual(self.client.get("/api/account/profile/photo").status_code, 404)
        self.client.post("/api/auth/logout")
        self.assertEqual(self.client.get("/api/account/profile/photo").status_code, 401)

    def test_notification_states_are_owned_persistent_and_do_not_delete_history(self):
        self.student()
        self.submit()
        initial = self.client.get("/api/student/notifications").json()
        self.assertEqual(initial["unread_count"], 1)
        event_id = initial["items"][0]["id"]
        self.assertEqual(self.client.patch(f"/api/student/notifications/{event_id}", json={"action": "read"}).json()["unread_count"], 0)
        self.client.post("/api/auth/logout")
        self.login()
        self.assertTrue(self.client.get("/api/student/notifications").json()["items"][0]["is_read"])
        response = self.client.patch(f"/api/student/notifications/{event_id}", json={"action": "dismiss"})
        self.assertEqual(response.json()["items"], [])
        self.assertEqual(self.client.get("/api/guided/updates").json()["total"], 1)
        self.login()
        self.assertEqual(self.client.get("/api/student/notifications").json()["items"], [])
        self.signup("2024ce72@student.uet.edu.pk")
        self.login("2024ce72@student.uet.edu.pk")
        self.assertEqual(self.client.get("/api/student/notifications").json()["items"], [])
        self.assertEqual(self.client.patch(f"/api/student/notifications/{event_id}", json={"action": "dismiss"}).status_code, 404)

    def test_websocket_authentication_delivery_reconnect_and_session_revocation(self):
        self.student()
        self.submit()
        with self.client.websocket_connect("/api/student/notifications/ws", headers=ORIGIN) as ws:
            initial = ws.receive_json()
            self.assertEqual(initial["unread_count"], 1)
            first_id = initial["items"][0]["id"]
            self.submit()
            received = ws.receive_json()
            self.assertEqual(len(received["items"]), 2)
            self.assertEqual(len({item["id"] for item in received["items"]}), 2)
        self.client.patch(f"/api/student/notifications/{first_id}", json={"action": "dismiss"})
        self.submit()  # Missed while disconnected.
        with self.client.websocket_connect("/api/student/notifications/ws", headers=ORIGIN) as ws:
            received = ws.receive_json()
            self.assertEqual(len(received["items"]), 2)
            self.assertNotIn(first_id, {item["id"] for item in received["items"]})
            self.client.post("/api/auth/logout")
            ws.send_text("sync")
            with self.assertRaises(WebSocketDisconnect) as revoked:
                ws.receive_json()
            self.assertEqual(revoked.exception.code, 1008)
        with self.assertRaises(WebSocketDisconnect):
            with self.client.websocket_connect("/api/student/notifications/ws", headers=ORIGIN):
                pass
        self.login()
        with self.assertRaises(WebSocketDisconnect):
            with self.client.websocket_connect("/api/student/notifications/ws", headers={"Origin": "http://untrusted.example"}):
                pass

    def test_websocket_never_exposes_other_students_or_staff_notes(self):
        self.student()
        complaint_id = self.submit().json()["complaint"]["id"]
        with auth.SessionLocal.begin() as db:
            db.add(models.StaffEvent(complaint_id=complaint_id, kind="review", note="PRIVATE STAFF NOTE"))
        self.signup("2024ce72@student.uet.edu.pk")
        self.login("2024ce72@student.uet.edu.pk")
        with self.client.websocket_connect("/api/student/notifications/ws", headers=ORIGIN) as ws:
            self.assertEqual(ws.receive_json()["items"], [])
        self.login()
        with self.client.websocket_connect("/api/student/notifications/ws", headers=ORIGIN) as ws:
            self.assertNotIn("PRIVATE", json.dumps(ws.receive_json()))
        with auth.SessionLocal.begin() as db:
            db.add(auth.User(email="admin@example.com", role="admin", password_hash=auth.password_hasher.hash(PASSWORD)))
        self.login("admin@example.com", "admin")
        self.assertEqual(self.client.get("/api/student/notifications").status_code, 403)
        with self.assertRaises(WebSocketDisconnect):
            with self.client.websocket_connect("/api/student/notifications/ws", headers=ORIGIN):
                pass

    def test_student_migration_preserves_existing_data_and_is_repeatable(self):
        self.student()
        complaint = self.submit().json()["complaint"]
        StudentNotificationState.__table__.drop(auth.engine)
        StudentPhoto.__table__.drop(auth.engine)
        migrate(auth.engine)
        migrate(auth.engine)
        self.assertEqual(self.client.get(f"/api/guided/complaints/{complaint['id']}").status_code, 200)
        self.assertEqual(self.client.get("/api/guided/updates").json()["total"], 1)
        self.assertEqual(self.client.get("/api/student/notifications").json()["unread_count"], 1)

    def test_delete_checks_owner_origin_and_refreshes_counts(self):
        self.student()
        record = self.submit().json()["complaint"]
        endpoint = f"/api/guided/complaints/{record['id']}"
        self.assertTrue(self.client.get("/api/guided/complaints").json()[0]["can_delete"])
        self.assertEqual(self.client.delete(endpoint, headers={"Origin": "http://untrusted.example"}).status_code, 403)
        self.signup("2024ce72@student.uet.edu.pk")
        self.login("2024ce72@student.uet.edu.pk")
        self.assertEqual(self.client.delete(endpoint).status_code, 404)
        self.login()
        self.assertEqual(self.client.delete(endpoint).status_code, 200)
        self.assertEqual(self.client.get(endpoint).status_code, 404)
        self.assertEqual(self.client.get("/api/guided/complaints").json(), [])
        self.assertEqual(self.client.get("/api/guided/dashboard").json()["statistics"]["total"], 0)

    def test_delete_preserves_existing_all_status_policy_and_cascades_staff_rows(self):
        self.student()
        for status in ("submitted", "in_progress", "awaiting_review", "resolved", "rejected"):
            record = self.submit().json()["complaint"]
            with auth.SessionLocal.begin() as db:
                complaint = db.get(guided.Complaint, record["id"])
                complaint.status = status
                db.add(models.StaffCase(complaint_id=record["id"]))
                db.add(models.StaffEvent(complaint_id=record["id"], kind="review", note="private"))
            self.assertEqual(self.client.delete(f"/api/guided/complaints/{record['id']}").status_code, 200)
            with auth.SessionLocal() as db:
                self.assertIsNone(db.get(models.StaffCase, record["id"]))
                self.assertEqual(db.query(models.StaffEvent).count(), 0)

    def test_attachment_submission_and_delete_use_only_temporary_uploads(self):
        self.student()
        response = self.client.post("/api/guided/submit", data={
            "type_id": 1, "answers": json.dumps(self.answers(1)),
        }, files={"attachments": ("test.pdf", b"%PDF-1.4\nDisposable test evidence", "application/pdf")})
        self.assertEqual(response.status_code, 201, response.text)
        complaint_id = response.json()["complaint"]["id"]
        payload = self.client.get(f"/api/guided/complaints/{complaint_id}").json()
        self.assertEqual(len(payload["attachments"]), 1)
        preview = self.client.get(payload["attachments"][0]["preview_url"])
        self.assertEqual(preview.status_code, 200)
        self.assertTrue(preview.content.startswith(b"%PDF-"))
        self.assertEqual(self.client.delete(f"/api/guided/complaints/{complaint_id}").status_code, 200)
        self.assertEqual(list(guided.UPLOAD_DIR.iterdir()), [])

if __name__ == "__main__":
    unittest.main(verbosity=2)
