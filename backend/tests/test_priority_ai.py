"""Internal inference/routing, actual HTTP acceptance, and offline learning tests."""
import asyncio
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import AsyncMock, patch
from fastapi.testclient import TestClient
from sqlalchemy import select, func
from student_sandbox import app, auth, guided, reset
from priority_ai.classifier import LABELS, PriorityClassifier, pending, select_result
from priority_ai.context import apply_context, ROUTING_POLICY
from priority_ai.models import ComplaintPriority, PriorityAudit, CriticalNotice
from priority_ai.learning import import_rows, train, promote, active_model, score
from priority import escalation_hours
from staff.models import StaffAlert, StaffCase, StaffEvent
from staff.escalation import flag_overdue, next_delay

ORIGIN = {"Origin": "http://localhost:5174"}
PASSWORD = "PriorityTest123!"
SENSITIVE = {"priority", "priority_level", "effective_priority", "ai_priority_score", "ai_priority_reason", "ai_classified_at",
             "priority_review_status", "priority_override", "priority_review", "model_version", "escalation_route", "escalation_hours"}


def assert_private(test, value):
    if isinstance(value, dict):
        test.assertFalse(SENSITIVE.intersection(value), str(SENSITIVE.intersection(value)))
        for item in value.values(): assert_private(test, item)
    elif isinstance(value, list):
        for item in value: assert_private(test, item)


class InternalPriorityTests(unittest.TestCase):
    def setUp(self):
        reset()
        self.client = TestClient(app, headers=ORIGIN)
        with auth.SessionLocal.begin() as db:
            for email, role, department in [("2024ce71@student.uet.edu.pk", "student", None),
                    ("admin@test.com", "admin", None), ("hod@test.com", "hod", "Academic Affairs"),
                    ("other@test.com", "hod", "Another Department")]:
                db.add(auth.User(email=email, role=role, department=department, password_hash=auth.password_hasher.hash(PASSWORD)))
            db.flush()
            from staff.designation import configure
            configure(db, 'hod@test.com')
        self.login("2024ce71@student.uet.edu.pk")

    def tearDown(self): self.client.close()

    def login(self, email):
        response = self.client.post("/api/auth/login", json={"email": email, "password": PASSWORD})
        self.assertEqual(response.status_code, 200, response.text)

    def submit(self, output=None, type_id=None):
        with auth.SessionLocal() as db:
            identity = type_id or db.scalar(select(guided.GuidedType.id).where(guided.GuidedType.department == "Academic Affairs"))
        questions = self.client.get(f"/api/guided/types/{identity}/questions").json()["questions"]
        answers = {q["field_key"]: q["options"][0] if q["input_type"] == "select" else "The projector needs routine maintenance next month" for q in questions if q["required"]}
        # This helper's default is a positively classified urgent fixture, not
        # an inference outage. Outage behavior is tested independently below.
        output = select_result({k:.94 if k=='HIGH' else .02 for k in LABELS},'Synthetic urgent fixture','category') if output is None else output
        with patch("priority_ai.classifier.classifier.classify", new=AsyncMock(return_value=output)):
            response = self.client.post("/api/guided/submit", data={"type_id": identity, "answers": json.dumps(answers)})
        self.assertEqual(response.status_code, 201, response.text)
        assert_private(self, response.json())
        return response.json()["complaint"]["id"]

    def accept(self, identity):
        self.login("admin@test.com")
        path = f"/api/admin-inbox/complaints/{identity}"
        self.assertEqual(self.client.get(path).status_code, 200)
        self.assertEqual(self.client.post(path + "/actions", json={"action": "acknowledge"}).status_code, 200)
        with auth.SessionLocal() as db:
            self.assertIsNone(db.get(StaffCase, identity).accepted_at)
            self.assertIsNone(db.get(StaffCase, identity).escalation_due_at)
        # These tests exercise legacy recorded four-hour cases. New immediate
        # acceptance is covered separately; no existing escalation is erased.
        with patch('staff.workflow.acceptance_deadline',side_effect=lambda complaint,stamp:stamp+timedelta(hours=escalation_hours(complaint))):
            self.assertEqual(self.client.post(path + "/actions", json={"action": "approve"}).status_code, 200)

    def test_four_levels_preserved_internally_without_immediate_alerts(self):
        for level in LABELS:
            result = select_result({key: .94 if key == level else .02 for key in LABELS}, "text", "category")
            identity = self.submit(result)
            with auth.SessionLocal() as db:
                self.assertEqual(db.get(ComplaintPriority, identity).priority_level, level)
                self.assertEqual(db.get(guided.Complaint, identity).status, "submitted")
                self.assertEqual(db.scalar(select(func.count()).select_from(StaffAlert)), 0)
                self.assertEqual(db.scalar(select(func.count()).select_from(CriticalNotice)), 0)

    def test_acceptance_deadlines_boundaries_exclusions_notifications_and_privacy(self):
        confident_standard = {**select_result({"LOW": .94, "MEDIUM": .02, "HIGH": .02, "CRITICAL": .02}, "routine", "category"), "priority_review_status": "auto_classified"}
        urgent = self.submit()
        standard = self.submit(confident_standard)
        resolved = self.submit(); rejected = self.submit()
        stamp = datetime(2026, 12, 1, tzinfo=timezone.utc)
        for identity in (urgent, standard, resolved, rejected):
            self.accept(identity)
            with auth.SessionLocal.begin() as db:
                row = db.get(guided.Complaint, identity); case = db.get(StaffCase, identity)
                self.assertEqual(case.escalation_due_at - case.accepted_at, timedelta(hours=24 if identity == standard else 4))
                case.accepted_at = stamp
                case.escalation_due_at = stamp + timedelta(hours=24 if identity == standard else 4)
                if identity in (resolved, rejected): row.status = "resolved" if identity == resolved else "rejected"
        for at, expected in [(stamp + timedelta(hours=4) - timedelta(microseconds=1), 0),
                             (stamp + timedelta(hours=4), 1), (stamp + timedelta(hours=24) - timedelta(microseconds=1), 1),
                             (stamp + timedelta(hours=24), 2)]:
            with patch("staff.escalation.utc_now", return_value=at), patch("staff.workflow.utc_now", return_value=at):
                flag_overdue(); flag_overdue()
            with auth.SessionLocal() as db:
                self.assertEqual(db.scalar(select(func.count()).select_from(StaffAlert).where(StaffAlert.kind == "escalation")), expected)
                self.assertEqual(db.scalar(select(func.count()).select_from(StaffEvent).where(StaffEvent.kind == "escalation")), expected)
        for path in ("/api/admin-inbox/complaints", f"/api/admin-inbox/complaints/{urgent}", "/api/staff/dashboard", "/api/staff/alerts"):
            response = self.client.get(path); self.assertEqual(response.status_code, 200, response.text); assert_private(self, response.json())
        with self.client.websocket_connect("/api/admin-inbox/live", headers=ORIGIN) as ws:
            assert_private(self, ws.receive_json())
        for role, email, socket_path, detail_path in [("hod", "hod@test.com", "/api/hod-inbox/live", f"/api/hod-inbox/complaints/{urgent}"),
                   ("student", "2024ce71@student.uet.edu.pk", "/api/student/notifications/ws", f"/api/guided/complaints/{urgent}")]:
            self.login(email)
            assert_private(self, self.client.get(detail_path).json())
            with self.client.websocket_connect(socket_path, headers=ORIGIN) as ws:
                assert_private(self, ws.receive_json())
            with patch("assistant.config.enabled", return_value=True):
                assert_private(self, self.client.post("/api/assistant/ask", json={"message": "Check my latest complaint status" if role == "student" else "Check status", "tracking_id": self.client.get(detail_path).json()["complaint_code"]}).json())
            self.assertEqual(self.client.post(f"/api/hod-inbox/complaints/{urgent}/priority-review", json={"priority": "LOW", "reason": "No portal overrides"}).status_code, 404)
        self.login("other@test.com")
        self.assertEqual(self.client.get(f"/api/hod-inbox/complaints/{urgent}").status_code, 404)

    def test_bulk_urgent_acceptance_is_immediate(self):
        ids = [self.submit(), self.submit()]
        self.login("admin@test.com")
        for identity in ids:
            self.client.get(f"/api/admin-inbox/complaints/{identity}")
            self.client.post(f"/api/admin-inbox/complaints/{identity}/actions", json={"action": "acknowledge"})
        self.assertEqual(self.client.post("/api/admin-inbox/screening", json={"complaint_ids": ids, "action": "approve"}).status_code, 200)
        with auth.SessionLocal() as db:
            for identity in ids:
                case = db.get(StaffCase, identity)
                self.assertEqual(case.escalation_due_at,case.accepted_at)
        self.login("hod@test.com")
        self.assertEqual(self.client.get("/api/hod-inbox/complaints").json()["total"], 2)

    def test_missing_hod_is_persistent_private_quiet_and_recovers(self):
        from staff.models import EscalationRoutingIssue, EscalationEmail
        identity = self.submit(); self.accept(identity)
        stamp = datetime.now(timezone.utc)
        with auth.SessionLocal.begin() as db:
            case = db.get(StaffCase, identity)
            case.escalation_due_at = stamp
            db.scalar(select(auth.User).where(auth.User.email == 'hod@test.com')).is_active = False
        with patch('staff.workflow.utc_now', return_value=stamp), patch('staff.escalation.utc_now', return_value=stamp), patch('staff.routing.logging.getLogger') as logger:
            flag_overdue(); flag_overdue(); flag_overdue()
            self.assertEqual(logger.return_value.warning.call_count, 1)
        with auth.SessionLocal() as db:
            self.assertIsNone(db.get(StaffCase, identity).escalated_at)
            self.assertIsNotNone(db.get(EscalationRoutingIssue, identity))
            self.assertEqual(db.scalar(select(func.count()).select_from(StaffAlert)), 0)
            self.assertEqual(db.scalar(select(func.count()).select_from(EscalationEmail)), 0)
        payload = self.client.get('/api/admin-inbox/complaints').json()
        self.assertEqual(payload['routing_issues'][0]['routing_unit'], 'designated_hod')
        detail = self.client.get(f'/api/admin-inbox/complaints/{identity}').json()
        action = next(item for item in detail['actions'] if item['action'] == 'escalate')
        self.assertFalse(action['enabled'])
        self.assertIn('designated HOD', action['blocked_reason'])
        conflict = self.client.post(f'/api/admin-inbox/complaints/{identity}/actions', json={'action': 'escalate'})
        self.assertEqual(conflict.status_code, 409)
        with self.client.websocket_connect('/api/admin-inbox/live', headers=ORIGIN) as ws:
            snapshot = ws.receive_json()
            self.assertEqual(snapshot['routing_issues'][0]['complaint_id'], identity)
            notification = next(item for item in snapshot['notifications'] if item['kind'] == 'routing')
            self.assertTrue(notification['is_read'])  # Details opening persists read state.
        with self.client.websocket_connect('/api/admin-inbox/live', headers=ORIGIN) as ws:
            self.assertTrue(next(item for item in ws.receive_json()['notifications'] if item['kind'] == 'routing')['is_read'])
        self.login('other@test.com')
        self.assertEqual(self.client.get('/api/hod-inbox/complaints').json()['total'], 0)
        self.assertEqual(self.client.get(f'/api/hod-inbox/complaints/{identity}').status_code, 404)
        with auth.SessionLocal.begin() as db:
            db.add(auth.User(email='new-hod@test.com', role='hod', department='Academic Affairs', password_hash=auth.password_hasher.hash(PASSWORD)))
            db.flush()
            from staff.designation import configure
            configure(db, 'new-hod@test.com')
        with patch('staff.workflow.utc_now', return_value=stamp), patch('staff.escalation.utc_now', return_value=stamp):
            flag_overdue(); flag_overdue()
        with auth.SessionLocal() as db:
            self.assertIsNone(db.get(EscalationRoutingIssue, identity))
            self.assertEqual(db.scalar(select(func.count()).select_from(StaffAlert).where(StaffAlert.kind=='escalation')), 1)
            self.assertEqual(db.scalar(select(func.count()).select_from(EscalationEmail)), 1)
        self.login('new-hod@test.com')
        with self.client.websocket_connect('/api/hod-inbox/live', headers=ORIGIN) as ws:
            snapshot = ws.receive_json()
            self.assertEqual(snapshot['items'][0]['id'], identity)
            self.assertFalse(snapshot['items'][0]['is_read'])
            self.assertNotIn('routing_issues', snapshot)
            self.assertEqual(len(snapshot['notifications']), 1)
            self.assertEqual(snapshot['notifications'][0]['kind'], 'escalation')
            self.assertEqual(snapshot['unread_count'], 1)
        self.login('admin@test.com')
        self.assertEqual(self.client.get('/api/admin-inbox/complaints').json()['routing_issues'], [])

    def test_admin_status_editing_forbidden_and_stale_routing_conflict_is_preserved(self):
        identity = self.submit(); self.accept(identity)
        stamp = datetime.now(timezone.utc)
        with auth.SessionLocal.begin() as db:
            complaint = db.get(guided.Complaint, identity)
            complaint.assigned_to = 'Academic Affairs'  # Historical assignments do not re-enable editing.
            db.get(StaffCase, identity).escalation_due_at = stamp
        detail = self.client.get(f'/api/admin-inbox/complaints/{identity}').json()
        self.assertNotIn('status', [item['action'] for item in detail['actions']])
        self.assertNotIn('status', [item['action'] for item in detail['available_actions']])
        self.assertTrue(next(item for item in detail['actions'] if item['action'] == 'escalate')['enabled'])
        for prefix in ('/api/admin-inbox', '/api/staff'):
            self.assertEqual(self.client.post(f'{prefix}/complaints/{identity}/actions', json={'action': 'status', 'value': 'in_progress', 'note': 'Unauthorized progress edit'}).status_code, 403)
        with auth.SessionLocal.begin() as db:
            db.scalar(select(auth.User).where(auth.User.email == 'hod@test.com')).is_active = False
        response = self.client.post(f'/api/admin-inbox/complaints/{identity}/actions', json={'action': 'escalate'})
        self.assertEqual(response.status_code, 409)
        with auth.SessionLocal() as db:
            self.assertEqual(db.get(guided.Complaint, identity).status, 'submitted')
            self.assertIsNone(db.get(StaffCase, identity).escalated_at)

    def test_all_categories_reach_one_hod_at_both_deadlines_and_same_department_hod_denied(self):
        from staff.models import EscalationRecipient, EscalationEmail
        with auth.SessionLocal.begin() as db:
            designated = db.scalar(select(auth.User).where(auth.User.email == 'hod@test.com'))
            designated.department = 'Computer Engineering'
            db.scalar(select(auth.User).where(auth.User.email == 'other@test.com')).department = 'Computer Engineering'
            expected_recipient = designated.id
            types = list(db.scalars(select(guided.GuidedType.id).order_by(guided.GuidedType.id)))
        low = {**select_result({'LOW': .94, 'MEDIUM': .02, 'HIGH': .02, 'CRITICAL': .02}, 'routine', 'category'),
               'escalation_route': 'standard', 'priority_review_status': 'auto_classified'}
        identities = [self.submit(low if index % 2 else None, type_id=type_id) for index, type_id in enumerate(types)]
        stamp = datetime(2026, 12, 1, tzinfo=timezone.utc)
        with patch('staff.workflow.utc_now', return_value=stamp):
            for identity in identities: self.accept(identity)
        self.login('hod@test.com')
        with self.client.websocket_connect('/api/hod-inbox/live', headers=ORIGIN) as ws:
            self.assertEqual(ws.receive_json()['items'], [])
            for at, total in [(stamp+timedelta(hours=4)-timedelta(microseconds=1), 0), (stamp+timedelta(hours=4), 2),
                              (stamp+timedelta(hours=24)-timedelta(microseconds=1), 2), (stamp+timedelta(hours=24), 4)]:
                with patch('staff.workflow.utc_now', return_value=at), patch('staff.escalation.utc_now', return_value=at):
                    flag_overdue(); flag_overdue()
                with auth.SessionLocal() as db:
                    self.assertEqual(db.scalar(select(func.count()).select_from(EscalationRecipient)), total)
            received = ws.receive_json()
            while len(received['items']) < 4: received = ws.receive_json()
            self.assertEqual(received['counts']['all'], 4)
            self.assertEqual(len(received['notifications']), 4)
        with auth.SessionLocal() as db:
            self.assertEqual({r.recipient_id for r in db.scalars(select(EscalationRecipient))}, {expected_recipient})
            self.assertEqual({r.recipient_id for r in db.scalars(select(EscalationEmail))}, {expected_recipient})
        self.login('other@test.com')
        self.assertEqual(self.client.get('/api/hod-inbox/complaints').json()['total'], 0)
        with self.client.websocket_connect('/api/hod-inbox/live', headers=ORIGIN) as ws:
            self.assertEqual(ws.receive_json()['notifications'], [])
        for identity in identities:
            self.assertEqual(self.client.get(f'/api/hod-inbox/complaints/{identity}').status_code, 404)

    def test_invalid_designation_and_config_rotation_preserve_recorded_and_legacy_access(self):
        from staff.designation import configure
        from staff.models import EscalationRecipient
        identity = self.submit(); self.accept(identity)
        with auth.SessionLocal.begin() as db:
            db.get(StaffCase, identity).escalation_due_at = datetime.now(timezone.utc)-timedelta(seconds=1)
        flag_overdue()
        with auth.SessionLocal.begin() as db:
            with self.assertRaises(ValueError): configure(db, 'admin@test.com')
            with self.assertRaises(ValueError): configure(db, 'missing@test.com')
            recipient = db.get(EscalationRecipient, identity).recipient_id
            configure(db, 'other@test.com')
            self.assertEqual(db.get(EscalationRecipient, identity).recipient_id, recipient)
        self.login('hod@test.com')
        self.assertEqual(self.client.get(f'/api/hod-inbox/complaints/{identity}').status_code, 200)
        self.login('other@test.com')
        self.assertEqual(self.client.get(f'/api/hod-inbox/complaints/{identity}').status_code, 404)
        with auth.SessionLocal.begin() as db:
            student = db.scalar(select(auth.User.id).where(auth.User.role == 'student'))
            legacy = guided.Complaint(user_id=student, complaint_code='LEGACY-ACCESS', title='Preserved record', description='Historical',
                department='Another Department', assigned_to='Another Department', status='submitted', student_reviewed='no')
            db.add(legacy); db.flush(); legacy_id = legacy.id
            db.add(StaffCase(complaint_id=legacy_id, screening='eligible', escalated_at=datetime.now(timezone.utc)))
        self.assertEqual(self.client.get(f'/api/hod-inbox/complaints/{legacy_id}').status_code, 200)

    def test_inactive_account_cannot_be_designated_or_authenticate(self):
        from staff.designation import configure
        from staff.models import StaffRoutingConfig
        with auth.SessionLocal.begin() as db:
            previous = db.get(StaffRoutingConfig, 1).designated_hod_id
            db.scalar(select(auth.User).where(auth.User.email == 'other@test.com')).is_active = False
            with self.assertRaises(ValueError): configure(db, 'other@test.com')
            self.assertEqual(db.get(StaffRoutingConfig, 1).designated_hod_id, previous)
        self.assertEqual(self.client.post('/api/auth/login', json={'email':'other@test.com', 'password':PASSWORD}).status_code, 401)

    def test_worker_waits_for_exact_near_deadline_and_catches_overdue(self):
        identity = self.submit(); self.accept(identity)
        stamp = datetime.now(timezone.utc)
        with auth.SessionLocal.begin() as db:
            db.get(StaffCase, identity).escalation_due_at = stamp + timedelta(seconds=.125)
        with patch("staff.escalation.utc_now", return_value=stamp):
            self.assertAlmostEqual(next_delay(), .125)
        async def check():
            from staff.escalation import deadline_worker
            # A restart enters the sweep immediately, before its first sleep.
            task = asyncio.create_task(deadline_worker())
            try:
                await asyncio.sleep(.25)
            finally:
                task.cancel()
                try: await task
                except asyncio.CancelledError: pass
        asyncio.run(check())
        with auth.SessionLocal() as db:
            self.assertIsNotNone(db.get(StaffCase, identity).escalated_at)

    def test_legacy_overrides_and_unknown_are_internal(self):
        identity = self.submit()
        with auth.SessionLocal.begin() as db:
            row = db.get(ComplaintPriority, identity)
            for level, hours in [("HIGH", 4), ("CRITICAL", 4), ("MEDIUM", 24), ("LOW", 24)]:
                row.priority_override = level
                self.assertEqual(escalation_hours(db.get(guided.Complaint, identity)), hours)

    def test_legacy_urgency_question_hidden_without_destroying_stored_answers(self):
        identity = self.submit()
        with auth.SessionLocal.begin() as db:
            submission = db.scalar(select(guided.GuidedSubmission).where(guided.GuidedSubmission.complaint_id == identity))
            type_id = submission.type_id
            db.add(guided.GuidedQuestion(type_id=type_id, field_key="urgency", label="How urgent is the issue?", input_type="select", required=True, sort_order=50, options_json='["Low","Medium","High"]'))
            answers = json.loads(submission.answers_json); answers["urgency"] = "High"
            submission.answers_json = json.dumps(answers)
            db.get(guided.Complaint, identity).description = "How urgent is the issue?\nHigh\n\nTell us what happened\nProjector repair"
        self.assertNotIn("urgency", [q["field_key"] for q in self.client.get(f"/api/guided/types/{type_id}/questions").json()["questions"]])
        detail = self.client.get(f"/api/guided/complaints/{identity}").json()
        self.assertNotIn("How urgent", json.dumps(detail))
        self.assertNotIn("urgency", [q["field_key"] for q in detail["answers"]])
        with auth.SessionLocal() as db:
            stored = db.scalar(select(guided.GuidedSubmission).where(guided.GuidedSubmission.complaint_id == identity))
            self.assertEqual(json.loads(stored.answers_json)["urgency"], "High")


class PolicyTests(unittest.TestCase):
    def test_projector_context_separately_by_language_and_ambiguous_fallback(self):
        samples = {"English": [("Urgent need of projector", "standard"), ("The projector needs routine maintenance next month", "standard"), ("This is not urgent; please check the projector next week", "standard")],
          "Urdu": [("پروجیکٹر کی فوری ضرورت ہے", "standard"), ("پروجیکٹر کی اگلے مہینے دیکھ بھال چاہیے", "standard"), ("فوری نہیں، پروجیکٹر اگلے ہفتے دیکھ لیں", "standard")],
          "Roman Urdu": [("Projector abhi chahiye", "standard"), ("Projector ki agle mahine maintenance kar dein", "standard"), ("Urgent nahi, projector agle hafte check kar dein", "standard")]}
        for language, examples in samples.items():
            for text, route in examples:
                with self.subTest(language=language, text=text):
                    result = select_result(dict.fromkeys(LABELS, .25), text, "category")
                    self.assertEqual(apply_context(result, text, text)["escalation_route"], route)
        uncertain = select_result(dict.fromkeys(LABELS, .25), "unknown spelling", "category")
        self.assertEqual(uncertain["priority_review_status"], "pending")
        self.assertEqual(uncertain["escalation_route"], "standard")

    def test_model_offline_and_blank(self):
        classifier = PriorityClassifier()
        result = asyncio.run(classifier.classify("title", "description", "category"))
        self.assertIsNone(result["priority_level"])
        self.assertEqual(result["escalation_route"], "standard")
        emergency=asyncio.run(classifier.classify('Gas leak','Dangerous gas leak in a laboratory','category'))
        self.assertEqual(emergency['escalation_route'],'urgent')
        self.assertIsNone(emergency['priority_level'])
        with self.assertRaises(ValueError): asyncio.run(classifier.classify(" ", "description", "category"))

    def test_timeout_and_bounded_concurrency(self):
        instance = PriorityClassifier(); instance.model = object()
        def slow(*args):
            time.sleep(.1)
            return pending("Synthetic slow result")
        async def check():
            with patch.object(instance, "infer", side_effect=slow), patch.dict("os.environ", {"PRIORITY_TIMEOUT_SECONDS": ".01"}):
                self.assertIn("timed out", (await instance.classify("title", "description", "category"))["ai_priority_reason"])
                self.assertIn("busy", (await instance.classify("title", "description", "category"))["ai_priority_reason"])
                await asyncio.sleep(.15)
                self.assertTrue(instance.slot.acquire(blocking=False)); instance.slot.release()
        asyncio.run(check())

    def test_verified_import_rejects_predictions_identity_and_insufficient_data(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "source.jsonl"; dataset = Path(directory) / "verified.jsonl"
            row = {"text": "An anonymized synthetic test example", "label": "URGENT", "language": "en", "split": "train",
                   "independently_verified": True, "anonymized": True, "verifier": "fixture_reviewer", "source": "independent_human"}
            source.write_text(json.dumps(row) + "\n", encoding="utf-8")
            self.assertEqual(import_rows(source, dataset), 1)
            self.assertEqual(import_rows(source, dataset), 1)
            with self.assertRaisesRegex(ValueError, "Insufficient"): train(dataset, "fixture")
            for bad in [{**row, "independently_verified": False}, {**row, "source": "prediction"}, {**row, "text": "person@example.com"}, {**row, "student_id": 1}]:
                source.write_text(json.dumps(bad) + "\n", encoding="utf-8")
                with self.assertRaises(ValueError): import_rows(source, dataset)

    def test_candidate_gate_explicit_promotion_and_rollback(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict("os.environ", {"PRIORITY_MODELS_PATH": directory}):
            candidate = Path(directory) / "candidate"; candidate.mkdir()
            report = candidate / "evaluation.json"
            (candidate / "model.json").write_text(json.dumps({"version": "candidate", "dataset_sha256": "fixture"}), encoding="utf-8")
            report.write_text(json.dumps({"passes": False, "dataset_sha256": "fixture"}), encoding="utf-8")
            with self.assertRaises(ValueError): promote("candidate")
            report.write_text(json.dumps({"passes": True, "dataset_sha256": "fixture", "decision_policy":ROUTING_POLICY}), encoding="utf-8")
            self.assertEqual(promote("candidate")["active"], "candidate")
            self.assertEqual(promote("base", rollback=True)["active"], "base")
            with self.assertRaises(ValueError): promote("../bad")
            active_model.cache_clear()

    def test_supervised_training_evaluation_is_rerunnable_and_does_not_activate(self):
        # Synthetic labels only exercise the training machinery. They are not
        # operational verified ground truth and all artifacts are disposable.
        from priority_ai.learning import evaluate
        with tempfile.TemporaryDirectory() as directory, patch.dict("os.environ", {"PRIORITY_MODELS_PATH": directory}):
            rows = []
            for split, count in [("train", 20), ("validation", 5), ("test", 5)]:
                for language in ("en", "ur", "roman_ur"):
                    for label in ("URGENT", "STANDARD"):
                        for index in range(count):
                            rows.append({"text": f"{'Immediate dangerous fire needs help now' if label == 'URGENT' else 'Routine maintenance next month no immediate need'} synthetic fixture {split} {language} {index}",
                                         "label": label, "language": language, "split": split, "independently_verified": True,
                                         "anonymized": True, "verifier": "test_fixture", "source": "independent_human"})
            dataset = Path(directory) / "fixture.jsonl"
            dataset.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
            report = train(dataset, "fixture")
            self.assertIn("test/roman_ur", report["metrics"])
            self.assertEqual(train(dataset, "fixture"), report)
            artifact = json.loads((Path(directory) / "fixture/model.json").read_text(encoding="utf-8"))
            self.assertEqual(evaluate(dataset, artifact)["metrics"], report["metrics"])
            self.assertGreater(score(artifact, "Immediate dangerous fire needs help now"), score(artifact, "Routine maintenance next month no immediate need"))
            self.assertFalse((Path(directory) / "registry.json").exists())
