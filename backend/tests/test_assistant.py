import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from student_sandbox import app, auth, guided, models, reset
from assistant import index
from assistant.guides import load_guides, fingerprint

PASSWORD = "AssistantTest123!"
ORIGIN = {"Origin": "http://localhost:5174"}


class AssistantTests(unittest.TestCase):
    def setUp(self):
        reset()
        self.client = TestClient(app, headers=ORIGIN)
        self.enabled = patch("assistant.config.enabled", return_value=True)
        self.enabled.start()
        with auth.SessionLocal.begin() as db:
            for email, role, department in [("student@example.com", "student", None),
                    ("other-student@example.com", "student", None), ("admin@example.com", "admin", None),
                    ("hod@example.com", "hod", "Academic Affairs"), ("other-hod@example.com", "hod", "Student Support")]:
                db.add(auth.User(email=email, role=role, department=department, password_hash=auth.password_hasher.hash(PASSWORD)))
        self.login()

    def tearDown(self):
        self.client.close()
        self.enabled.stop()

    def login(self, email="student@example.com"):
        self.assertEqual(self.client.post("/api/auth/login", json={"email": email, "password": PASSWORD}).status_code, 200)

    def ask(self, message, **kwargs):
        return self.client.post("/api/assistant/ask", json={"message": message, **kwargs})

    def complaint(self, code="UV-TEST-1", email="student@example.com", department="Academic Affairs", escalated=False):
        with auth.SessionLocal.begin() as db:
            owner = db.scalar(select(auth.User).where(auth.User.email == email))
            row = guided.Complaint(user_id=owner.id, complaint_code=code, title="PRIVATE-TITLE-SENTINEL",
                description="PRIVATE-DESCRIPTION-SENTINEL", department=department, status="submitted", student_reviewed="no")
            db.add(row); db.flush()
            now = datetime.now(timezone.utc)
            db.add(models.StaffCase(complaint_id=row.id, screening="eligible", accepted_at=now - timedelta(hours=2),
                escalated_at=now - timedelta(minutes=5) if escalated else None))
            db.add(guided.ComplaintUpdate(complaint_id=row.id, event_type="submitted", message="Your complaint was submitted."))
            db.add(models.StaffEvent(complaint_id=row.id, kind="review", note="PRIVATE-STAFF-NOTE-SENTINEL"))
            return row.id

    def test_role_help_in_both_languages_and_private_question_text_never_reaches_model(self):
        for email, role, question_en, question_ur in [
            ("student@example.com", "student", "How do I file a complaint?", "Main complaint kaise file karun?"),
            ("admin@example.com", "admin", "How do I acknowledge and accept a complaint?", "Main complaint acknowledge aur accept kaise karun?"),
            ("hod@example.com", "hod", "How do I resolve a complaint?", "Main complaint resolve kaise karun?")]:
            self.login(email)
            for question, language in [(question_en, "en"), (question_ur, "ur")]:
                with patch("assistant.index.retrieve", return_value=True) as retrieve, patch("assistant.ollama.answer", return_value="Numbered public steps") as model:
                    response = self.ask(question + " PII-SENTINEL-DO-NOT-FORWARD")
                    self.assertEqual(response.status_code, 200, response.text)
                    payload = response.json()
                    self.assertEqual((payload["language"], payload["source"]), (language, "local_rag"))
                    self.assertEqual(retrieve.call_args.args[0], role)
                    self.assertEqual(model.call_args.args[0]["role"], role)
                    self.assertNotIn("PII-SENTINEL-DO-NOT-FORWARD", repr(model.call_args))
                    self.assertNotIn("PII-SENTINEL-DO-NOT-FORWARD", repr(retrieve.call_args))

    def test_offline_help_unknown_questions_and_roman_progress_quick_action(self):
        with patch("assistant.index.retrieve", side_effect=RuntimeError("offline")), patch("assistant.ollama.answer") as model:
            payload = self.ask("How do I attach evidence?").json()
            self.assertEqual(payload["source"], "builtin")
            self.assertIn("5 MB", payload["answer"])
            self.assertIn("do not cover", self.ask("What is the weather tomorrow?").json()["answer"])
            model.assert_not_called()
            self.login("hod@example.com")
            payload = self.ask("Main complaint In Progress kaise mark karun?").json()
            self.assertEqual(payload["kind"], "help")
            self.assertEqual(payload["language"], "ur")
            self.assertIn("Mark In Progress", payload["answer"])

    def test_lookup_owner_latest_roles_and_generic_denials_work_without_ollama(self):
        first = self.complaint()
        last = self.complaint("UV-NEWEST", escalated=True)
        self.complaint("UV-OTHER-STUDENT", email="other-student@example.com")
        self.complaint("UV-OTHER-DEPT", department="Student Support", escalated=True)
        with auth.SessionLocal.begin() as db:
            # Keep the latest lookup deterministic while other cases are newer IDs.
            db.get(guided.Complaint, last).created_at = datetime.now(timezone.utc) + timedelta(seconds=1)
        with patch("assistant.index.retrieve") as retrieve, patch("assistant.ollama.answer") as model:
            payload = self.ask("Check my latest complaint status").json()
            self.assertEqual(payload["tracking"]["tracking_id"], "UV-NEWEST")
            self.assertEqual(payload["tracking"]["status_label"], "Submitted")
            self.assertIsNotNone(payload["tracking"]["timestamp"])
            self.assertEqual(payload["tracking"]["details_path"], f"/complaint/{last}")
            self.assertIn("No email tracking update is available", payload["answer"])
            self.assertEqual(self.ask("Check status").json()["kind"], "clarification")
            unknown = self.ask("Status UV-DOES-NOT-EXIST").json()
            denied = self.ask("Status UV-OTHER-STUDENT").json()
            self.assertEqual(unknown, denied)
            self.assertNotIn("PRIVATE-", json.dumps(payload))
            self.login("admin@example.com")
            payload = self.ask("Status", tracking_id="UV-TEST-1").json()
            self.assertEqual(payload["tracking"]["status_label"], "Accepted")
            self.assertEqual(payload["tracking"]["details_path"], f"/admin/complaints/{first}")
            self.assertEqual(self.ask("latest complaint").json()["kind"], "clarification")
            self.login("hod@example.com")
            payload = self.ask("Status UV-NEWEST").json()
            self.assertEqual(payload["tracking"]["status_label"], "Escalated")
            self.assertEqual(payload["tracking"]["details_path"], f"/hod/complaints/{last}")
            self.assertEqual(self.ask("Status UV-OTHER-DEPT").json(), self.ask("Status UV-MISSING").json())
            self.assertFalse(self.ask("Status UV-TEST-1").json()["found"])  # not assigned/escalated
            retrieve.assert_not_called(); model.assert_not_called()
        with auth.SessionLocal() as db:
            self.assertEqual(db.query(models.HodComplaintRead).count(), 0)
            self.assertEqual(db.query(models.AdminComplaintRead).count(), 0)

    def test_email_events_are_separate_do_not_change_status_or_imply_review(self):
        complaint_id = self.complaint(escalated=True)
        kinds = ["hod_email_sent", "hod_email_delivered", "hod_email_open_detected", "hod_complaint_viewed"]
        with auth.SessionLocal.begin() as db:
            for kind in kinds:
                db.add(guided.ComplaintUpdate(complaint_id=complaint_id, event_type=kind, message="Recorded tracking milestone"))
            db.add(models.StaffEvent(complaint_id=complaint_id, kind="email_failed", note="SECRET failure details"))
        payload = self.ask("Status UV-TEST-1").json()
        self.assertEqual([event["kind"] for event in payload["tracking"]["events"]], ["sent", "delivered", "open_detected", "portal_view"])
        self.assertEqual(payload["tracking"]["status"], "submitted")
        self.assertIn("does not confirm", payload["answer"])
        self.assertNotIn("SECRET", json.dumps(payload))
        self.assertEqual(self.ask("Meri latest complaint ka status batao").json()["language"], "ur")
        with auth.SessionLocal() as db:
            self.assertEqual(db.query(models.HodComplaintRead).count(), 0)

    def test_auth_origin_disabled_and_role_override_rejected(self):
        self.assertEqual(self.ask("Help", role="admin").status_code, 422)
        self.assertEqual(self.client.post("/api/assistant/ask", headers={"Origin": "http://evil.invalid"}, json={"message": "Help"}).status_code, 403)
        with patch("assistant.config.enabled", return_value=False):
            self.assertFalse(self.client.get("/api/assistant/config").json()["enabled"])
            self.assertEqual(self.ask("Help").status_code, 503)
        self.client.cookies.clear()
        self.assertEqual(self.client.get("/api/assistant/config").status_code, 401)
        self.assertEqual(self.ask("Help").status_code, 401)

    def test_missing_optional_email_table_and_empty_latest_do_not_block_tracking(self):
        self.assertFalse(self.ask("Check my latest complaint status").json()["found"])
        self.complaint()
        with auth.engine.begin() as connection:
            connection.execute(text("DROP TABLE escalation_emails"))
        payload = self.ask("Status UV-TEST-1").json()
        self.assertTrue(payload["found"])
        self.assertIn("No email tracking update is available", payload["answer"])


class AssistantIndexTests(unittest.TestCase):
    def test_reindex_updates_changed_removes_stale_and_retrieves_only_role_guides(self):
        import chromadb
        from chromadb.config import Settings
        store = chromadb.EphemeralClient(settings=Settings(anonymized_telemetry=False))
        guides = [load_guides()[0], next(g for g in load_guides() if g["role"] == "admin"), next(g for g in load_guides() if g["role"] == "hod")]
        try:
            with patch("assistant.ollama.embed", side_effect=lambda texts, **_: [[1.0, 0.0, 0.0] for _ in texts]) as embed:
                self.assertEqual(index.reindex(guides, store)["updated"], 3)
                self.assertEqual(index.reindex(guides, store)["updated"], 0)
                self.assertEqual(embed.call_count, 1)
                changed = {**guides[0], "en": ["Changed public filing step"]}
                report = index.reindex([changed, guides[2]], store)
                self.assertEqual((report["updated"], report["removed"]), (1, 1))
                collection = store.get_collection(index.COLLECTION, embedding_function=None)
                self.assertNotIn(guides[1]["id"], collection.get()["ids"])
                with tempfile.TemporaryDirectory() as temporary, patch("assistant.config.chroma_path", return_value=Path(temporary)), patch("assistant.index.client", return_value=store):
                    self.assertTrue(index.retrieve("student", changed))
                    self.assertFalse(index.retrieve("hod", changed))
                    self.assertFalse(index.retrieve("student", guides[0]))  # stale manifest hash
                self.assertEqual(collection.get(ids=[changed["id"]])["metadatas"][0]["hash"], fingerprint(changed))
        finally:
            store.delete_collection(index.COLLECTION)
