"""Real classifier -> authenticated submission -> acknowledge/accept -> scheduler.

Only time, the optional private model registry and email delivery are controlled.
No prediction or priority value is mocked in the end-to-end regression test.
"""
import json
from datetime import timedelta
from unittest import TestCase
from unittest.mock import patch
from sqlalchemy import select
import test_admin_workflow as fixtures
from student_sandbox import auth,guided,models
from priority_ai.classifier import PriorityClassifier
from priority_ai.lightweight import DATA
from priority_ai.models import ComplaintPriority
from staff.escalation import flag_overdue
from priority import escalation_hours

CASES=[
    ('No one marked my attendance today','standard'),
    ('The classroom projector is not working','standard'),
    ('My timetable has not been updated','standard'),
    ('Exposed live electrical wires are endangering students','urgent'),
    ('There is a dangerous gas leak in the laboratory','urgent'),
]


class UrgencyRegressionTests(TestCase):
    setUp=fixtures.AdminWorkflowTests.setUp
    tearDown=fixtures.AdminWorkflowTests.tearDown
    login=fixtures.AdminWorkflowTests.login

    def model(self,load=True):
        model=PriorityClassifier()
        if load:
            with patch.dict('os.environ',{'PRIORITY_MODEL_ENABLED':'true','PRIORITY_CLASSIFIER_BACKEND':'lightweight'}):
                self.assertTrue(model.load())
        return model

    def submit(self,text,type_id,model):
        self.login('student@example.com')
        questions=self.client.get(f'/api/guided/types/{type_id}/questions').json()['questions']
        answers={}
        for q in questions:
            if q['field_key']=='details':answers[q['field_key']]=text
            elif q['required']:
                answers[q['field_key']]=('Other' if 'Other' in q['options'] else q['options'][-1]) if q['input_type']=='select' else '2026-12-26' if q['input_type']=='date' else 'Lecture hall'
        with patch('priority_ai.classifier.classifier',model),patch('priority_ai.learning.active_model',return_value=None):
            response=self.client.post('/api/guided/submit',data={'type_id':type_id,'answers':json.dumps(answers)})
        self.assertEqual(response.status_code,201,response.text)
        return response.json()['complaint']['id']

    def accept(self,identity,stamp):
        self.login()
        path=f'/api/admin-inbox/complaints/{identity}'
        self.assertEqual(self.client.get(path).status_code,200)
        self.assertEqual(self.client.post(path+'/actions',json={'action':'acknowledge'}).status_code,200)
        with auth.SessionLocal() as db:self.assertIsNone(db.get(models.StaffCase,identity).accepted_at)
        with patch('staff.workflow.utc_now',return_value=stamp):
            self.assertEqual(self.client.post(path+'/actions',json={'action':'approve'}).status_code,200)

    def test_five_reported_examples_real_model_all_categories_and_full_acceptance(self):
        model=self.model()
        training=json.loads(DATA.read_text(encoding='utf-8'))['examples']
        self.assertFalse({text.casefold() for text,_ in CASES}&{r['text'].casefold() for r in training})
        with auth.SessionLocal() as db:types=list(db.scalars(select(guided.GuidedType.id)))
        results=[]
        for type_id in types:
            for text,route in CASES:
                with self.subTest(category=type_id,text=text):
                    identity=self.submit(text,type_id,model)
                    stamp=guided.utc_now()
                    with auth.SessionLocal() as db:
                        priority=db.get(ComplaintPriority,identity)
                        self.assertEqual(priority.escalation_route,route)
                        self.assertEqual(priority.priority_level,'HIGH' if route=='urgent' else 'MEDIUM')
                        self.assertIsNotNone(priority.ai_classified_at)
                        results.append({'category':type_id,'text':text,'level':priority.priority_level,'score':round(priority.ai_priority_score,4),'route':route})
                    self.accept(identity,stamp)
                    with auth.SessionLocal() as db:
                        case=db.get(models.StaffCase,identity)
                        self.assertEqual(case.accepted_at,stamp)
                        self.assertEqual(case.escalation_due_at,stamp if route=='urgent' else stamp+timedelta(hours=24))
                        self.assertEqual(case.escalated_at is not None,route=='urgent')
                    if route=='standard':
                        for elapsed in (timedelta(0),timedelta(hours=4),timedelta(hours=24)-timedelta(microseconds=1)):
                            with patch('staff.escalation.utc_now',return_value=stamp+elapsed),patch('staff.workflow.utc_now',return_value=stamp+elapsed):
                                flag_overdue()
                                self.assertEqual(self.client.post(f'/api/admin-inbox/complaints/{identity}/actions',json={'action':'escalate'}).status_code,409)
                            with auth.SessionLocal() as db:self.assertIsNone(db.get(models.StaffCase,identity).escalated_at)
                        due=stamp+timedelta(hours=24)
                        with patch('staff.escalation.utc_now',return_value=due),patch('staff.workflow.utc_now',return_value=due):
                            flag_overdue();flag_overdue()
                        with auth.SessionLocal() as db:self.assertEqual(db.get(models.StaffCase,identity).escalated_at,due)
                    else:
                        with auth.SessionLocal() as db:
                            note=db.scalar(select(models.StaffEvent.note).where(models.StaffEvent.complaint_id==identity,models.StaffEvent.kind=='escalation'))
                            self.assertIn('urgent',note)
                    with auth.SessionLocal() as db:
                        self.assertEqual(db.query(models.StaffEvent).filter_by(complaint_id=identity,kind='escalation').count(),1)
                        self.assertEqual(db.query(models.StaffAlert).filter_by(complaint_id=identity,kind='escalation').count(),1)
                    self.login('hod@example.com')
                    self.assertEqual(self.client.get(f'/api/hod-inbox/complaints/{identity}').status_code,200)
                    self.login('other-hod@example.com')
                    self.assertEqual(self.client.get(f'/api/hod-inbox/complaints/{identity}').status_code,404)
        print('REAL_SUBMISSION_ACCEPTANCE_RESULTS='+json.dumps(results))

    def test_unavailable_model_keeps_review_separate_and_still_handles_real_hazards(self):
        model=self.model(load=False)
        with auth.SessionLocal() as db:type_id=db.scalar(select(guided.GuidedType.id))
        for text,route in (CASES[0],CASES[4]):
            identity=self.submit(text,type_id,model)
            with auth.SessionLocal() as db:
                priority=db.get(ComplaintPriority,identity)
                self.assertIsNone(priority.priority_level)
                self.assertIsNone(priority.ai_priority_score)
                self.assertEqual(priority.priority_review_status,'pending')
                self.assertEqual(priority.escalation_route,route)
            stamp=guided.utc_now();self.accept(identity,stamp)
            with auth.SessionLocal() as db:self.assertEqual(db.get(models.StaffCase,identity).escalated_at is not None,route=='urgent')

    def test_generated_question_prompts_and_category_do_not_supply_emergency_evidence(self):
        model=self.model()
        with auth.SessionLocal.begin() as db:
            type_id=db.scalar(select(guided.GuidedType.id))
            db.scalar(select(guided.GuidedQuestion).where(guided.GuidedQuestion.type_id==type_id,guided.GuidedQuestion.field_key=='details')).label='Dangerous gas leak or exposed live wires?'
        identity=self.submit(CASES[0][0],type_id,model)
        with auth.SessionLocal() as db:
            self.assertIn('Dangerous gas leak',db.get(guided.Complaint,identity).description)
            self.assertEqual(db.get(ComplaintPriority,identity).escalation_route,'standard')
        self.accept(identity,guided.utc_now())
        with auth.SessionLocal() as db:self.assertIsNone(db.get(models.StaffCase,identity).escalated_at)

    def test_legacy_pending_and_unclassified_defaults_are_not_positive_urgency(self):
        from types import SimpleNamespace
        for row in (None,SimpleNamespace(priority_override=None,priority_level=None,model_version=None,priority_review_status='not_classified',escalation_route='urgent',ai_priority_score=None),
                    SimpleNamespace(priority_override=None,priority_level='HIGH',model_version='univoice-char-logreg-synthetic-v1',priority_review_status='pending',escalation_route='urgent',ai_priority_score=.4649)):
            complaint=SimpleNamespace(title=CASES[0][0],ai_priority=row)
            self.assertEqual(escalation_hours(complaint),24)

    def test_real_mixed_bulk_acceptance_does_not_escalate_normal_case(self):
        model=self.model()
        with auth.SessionLocal() as db:type_id=db.scalar(select(guided.GuidedType.id))
        normal=self.submit(CASES[0][0],type_id,model)
        urgent=self.submit(CASES[4][0],type_id,model)
        self.login()
        for identity in (normal,urgent):
            path=f'/api/admin-inbox/complaints/{identity}'
            self.client.get(path)
            self.assertEqual(self.client.post(path+'/actions',json={'action':'acknowledge'}).status_code,200)
        stamp=guided.utc_now()
        with patch('staff.workflow.utc_now',return_value=stamp):
            self.assertEqual(self.client.post('/api/admin-inbox/screening',json={'complaint_ids':[normal,urgent],'action':'approve'}).status_code,200)
        with auth.SessionLocal() as db:
            standard=db.get(models.StaffCase,normal);danger=db.get(models.StaffCase,urgent)
            self.assertIsNone(standard.escalated_at)
            self.assertEqual(standard.escalation_due_at,stamp+timedelta(hours=24))
            self.assertEqual(danger.escalated_at,stamp)

    def test_audited_correction_never_rewrites_existing_escalation_history_or_reminder_clock(self):
        from priority_ai.review import review
        from priority_ai.models import PriorityAudit
        from staff.reminders import last_activity
        model=self.model()
        with auth.SessionLocal() as db:type_id=db.scalar(select(guided.GuidedType.id))
        identity=self.submit(CASES[4][0],type_id,model)
        self.accept(identity,guided.utc_now())
        with auth.SessionLocal.begin() as db:
            complaint=db.get(guided.Complaint,identity)
            case=db.get(models.StaffCase,identity)
            priority=db.get(ComplaintPriority,identity)
            original=(priority.priority_level,priority.ai_priority_score,priority.ai_classified_at,priority.model_version)
            timestamps=(case.accepted_at,case.escalation_due_at,case.escalated_at)
            activity=last_activity(db,complaint,case)
            recipient=db.get(models.EscalationRecipient,identity).recipient_id
            admin=db.scalar(select(auth.User).where(auth.User.role=='admin'))
            review(db,admin,identity,'normal','Independent staff investigation confirmed a false alarm.')
            self.assertEqual((priority.priority_level,priority.ai_priority_score,priority.ai_classified_at,priority.model_version),original)
            self.assertEqual((case.accepted_at,case.escalation_due_at,case.escalated_at),timestamps)
            self.assertEqual(last_activity(db,complaint,case),activity)
            self.assertEqual(db.get(models.EscalationRecipient,identity).recipient_id,recipient)
        with auth.SessionLocal() as db:
            self.assertEqual(db.query(PriorityAudit).filter_by(complaint_id=identity).count(),1)
            self.assertEqual(db.query(models.StaffEvent).filter_by(complaint_id=identity,kind='escalation').count(),1)
            self.assertEqual(db.query(models.StaffAlert).filter_by(complaint_id=identity,kind='escalation').count(),1)
