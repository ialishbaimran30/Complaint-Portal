from datetime import timedelta
from unittest import TestCase
from unittest.mock import patch
import test_admin_workflow as fixtures
from student_sandbox import auth,models,guided
from priority_ai.models import ComplaintPriority,PriorityAudit
from priority_ai.review import review
from staff.escalation import flag_overdue
from staff.email_worker import send_pending
from sqlalchemy import select
from fastapi import HTTPException
import json


class ImmediateUrgentTests(TestCase):
    setUp=fixtures.AdminWorkflowTests.setUp
    tearDown=fixtures.AdminWorkflowTests.tearDown
    login=fixtures.AdminWorkflowTests.login
    complaint=fixtures.AdminWorkflowTests.complaint
    action=fixtures.AdminWorkflowTests.action
    accept=fixtures.AdminWorkflowTests.accept

    def urgent(self):
        identity=self.complaint()
        with auth.SessionLocal.begin() as db:
            row=db.get(ComplaintPriority,identity);row.escalation_route='urgent';row.priority_level='HIGH'
        return identity

    def test_immediate_acceptance_and_email_use_same_deadline_once(self):
        identity=self.urgent()
        with patch('staff.email_worker.send_email',return_value={'transport':'brevo'}) as sender:
            self.accept(identity);send_pending();flag_overdue();send_pending()
        sender.assert_called_once()
        with auth.SessionLocal() as db:
            case=db.get(models.StaffCase,identity)
            self.assertEqual(case.accepted_at,case.escalation_due_at)
            self.assertIsNotNone(case.escalated_at)
            self.assertEqual(db.query(models.StaffAlert).filter_by(complaint_id=identity,kind='escalation').count(),1)

    def test_legacy_four_hour_and_standard_twenty_four_hour_boundaries(self):
        from priority import escalation_hours
        for urgent,hours in [(True,4),(False,24)]:
            identity=self.urgent() if urgent else self.complaint()
            start=guided.utc_now()
            with patch('staff.workflow.acceptance_deadline',side_effect=lambda c,t:t+timedelta(hours=escalation_hours(c))),patch('staff.workflow.utc_now',return_value=start):self.accept(identity)
            due=start+timedelta(hours=hours)
            with patch('staff.escalation.utc_now',return_value=due-timedelta(microseconds=1)),patch('staff.workflow.utc_now',return_value=due-timedelta(microseconds=1)):flag_overdue()
            with auth.SessionLocal() as db:self.assertIsNone(db.get(models.StaffCase,identity).escalated_at)
            with patch('staff.escalation.utc_now',return_value=due),patch('staff.workflow.utc_now',return_value=due):flag_overdue();flag_overdue()
            with auth.SessionLocal() as db:self.assertIsNotNone(db.get(models.StaffCase,identity).escalated_at)

    def test_missing_hod_does_not_undo_acceptance_and_retry_recovers(self):
        from staff.designation import configure
        with auth.SessionLocal.begin() as db:db.get(models.StaffRoutingConfig,1).designated_hod_id=None
        identity=self.urgent();self.accept(identity)
        with auth.SessionLocal.begin() as db:
            self.assertIsNotNone(db.get(models.StaffCase,identity).accepted_at)
            self.assertIsNone(db.get(models.StaffCase,identity).escalated_at)
            configure(db,'hod@example.com')
        flag_overdue()
        with auth.SessionLocal() as db:self.assertIsNotNone(db.get(models.StaffCase,identity).escalated_at)

    def test_correction_authorization_and_original_prediction_audit(self):
        identity=self.urgent()
        with auth.SessionLocal.begin() as db:
            admin=db.scalar(select(auth.User).where(auth.User.role=='admin'))
            original=db.get(ComplaintPriority,identity).priority_level
            review(db,admin,identity,'normal','Independently reviewed routine planned work')
            self.assertEqual(db.get(ComplaintPriority,identity).priority_level,original)
            self.assertEqual(db.query(PriorityAudit).filter_by(complaint_id=identity).count(),1)
            student=db.scalar(select(auth.User).where(auth.User.role=='student'))
            with self.assertRaises(HTTPException):review(db,student,identity,'urgent','Invalid reviewer')
            other=db.scalar(select(auth.User).where(auth.User.email=='other-hod@example.com'))
            with self.assertRaises(HTTPException):review(db,other,identity,'urgent','Out of scope')

    def test_actual_classifier_through_guided_submission(self):
        from priority_ai.classifier import PriorityClassifier
        from test_priority_ai import assert_private
        model=PriorityClassifier()
        with patch.dict('os.environ',{'PRIORITY_MODEL_ENABLED':'true','PRIORITY_CLASSIFIER_BACKEND':'lightweight'}):
            self.assertTrue(model.load())
        self.login('student@example.com')
        with auth.SessionLocal() as db:
            type_id=db.scalar(select(guided.GuidedType.id).where(guided.GuidedType.department=='Academic Affairs'))
        questions=self.client.get(f'/api/guided/types/{type_id}/questions').json()['questions']
        for text,route in [('Urgent need of projector','standard'),
                           ('The projector needs routine maintenance next month','standard'),
                           ('This is not urgent; please check the projector next week','standard')]:
            answers={q['field_key']:q['options'][0] if q['input_type']=='select' else text for q in questions if q['required']}
            with patch('priority_ai.classifier.classifier',model),patch('priority_ai.learning.active_model',return_value=None):
                response=self.client.post('/api/guided/submit',data={'type_id':type_id,'answers':json.dumps(answers)})
            self.assertEqual(response.status_code,201,response.text)
            assert_private(self,response.json())
            with auth.SessionLocal() as db:
                priority=db.get(ComplaintPriority,response.json()['complaint']['id'])
                self.assertEqual(priority.escalation_route,route,text)
                self.assertIsNotNone(priority.ai_priority_score)
