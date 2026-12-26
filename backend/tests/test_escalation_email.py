"""Mock-only tests: no SMTP connection or live database."""
from datetime import timedelta
from unittest.mock import patch
from unittest import TestCase
from sqlalchemy import select
import test_admin_workflow as fixtures
from student_sandbox import auth, models, guided
from staff.email_worker import send_pending
from email_service import EmailDeliveryError


class EscalationEmailTests(TestCase):
    # Reuse the existing authenticated workflow fixtures and assertions.
    setUp = fixtures.AdminWorkflowTests.setUp
    tearDown = fixtures.AdminWorkflowTests.tearDown
    login = fixtures.AdminWorkflowTests.login
    complaint = fixtures.AdminWorkflowTests.complaint
    action = fixtures.AdminWorkflowTests.action
    accept = fixtures.AdminWorkflowTests.accept
    def escalated(self):
        complaint_id = self.complaint()
        self.accept(complaint_id)
        with auth.SessionLocal.begin() as db:
            case = db.get(models.StaffCase, complaint_id)
            case.accepted_at = guided.utc_now() - timedelta(days=8)
            case.escalation_due_at = case.accepted_at + timedelta(days=1)
        self.assertEqual(self.action(complaint_id, 'escalate').status_code, 200)
        return complaint_id

    def test_email_sent_once_with_metadata_and_protected_link(self):
        complaint_id = self.escalated()
        with patch('staff.email_worker.send_email', return_value={'transport':'brevo'}) as sender:
            send_pending(); send_pending()
        sender.assert_called_once()
        recipient, subject, body = sender.call_args.args
        self.assertEqual(recipient, 'hod@example.com')
        self.assertIn('ADMIN-', subject)
        self.assertIn('Title: Concern', body)
        self.assertIn('Category:', body)
        self.assertIn('Escalation date:', body)
        self.assertIn(f'/hod/complaints/{complaint_id}', body)
        self.assertIn('UniVoice | UET Lahore', body)
        self.assertNotIn('student@example.com', body)
        self.assertNotIn('Student description', body)
        with auth.SessionLocal() as db:
            job=db.scalar(select(models.EscalationEmail).where(models.EscalationEmail.complaint_id==complaint_id))
            self.assertEqual(job.status,'sent')
            self.assertEqual(job.attempts,1)
            self.assertIsNotNone(db.get(models.StaffAlert,job.alert_id).email_sent_at)
            self.assertEqual(db.query(guided.ComplaintUpdate).filter_by(complaint_id=complaint_id,event_type='hod_email_sent').count(),1)

    def test_definite_failure_retries_without_reversing_escalation(self):
        complaint_id=self.escalated()
        with patch('staff.email_worker.send_email',side_effect=EmailDeliveryError('brevo_http_401')):
            send_pending()
        with auth.SessionLocal.begin() as db:
            job=db.scalar(select(models.EscalationEmail).where(models.EscalationEmail.complaint_id==complaint_id))
            self.assertEqual(job.status,'retry')
            self.assertIsNotNone(db.get(models.StaffCase,complaint_id).escalated_at)
            job.next_attempt_at=guided.utc_now()-timedelta(seconds=1)
        with patch('staff.email_worker.send_email',return_value={'transport':'brevo'}) as sender:
            send_pending(); send_pending()
        sender.assert_called_once()

    def test_ambiguous_failure_held_and_other_hod_never_receives(self):
        complaint_id=self.escalated()
        with patch('staff.email_worker.send_email',side_effect=TimeoutError('private response')) as sender:
            send_pending(); send_pending()
        sender.assert_called_once()
        with auth.SessionLocal() as db:
            job=db.scalar(select(models.EscalationEmail).where(models.EscalationEmail.complaint_id==complaint_id))
            self.assertEqual(job.status,'delivery_uncertain')
            self.assertNotIn('private',job.last_error)
        self.login('other-hod@example.com')
        self.assertEqual(self.client.get(f'/api/hod-inbox/complaints/{complaint_id}').status_code,404)

    def test_anonymous_title_private_and_historical_send_not_repeated(self):
        complaint_id=self.escalated()
        with auth.SessionLocal.begin() as db:
            db.get(guided.Complaint,complaint_id).is_anonymous=True
        with patch('staff.email_worker.send_email',return_value={'transport':'brevo'}) as sender:
            send_pending()
        self.assertNotIn('Title: Concern',sender.call_args.args[2])
        with auth.SessionLocal.begin() as db:
            job=db.scalar(select(models.EscalationEmail).where(models.EscalationEmail.complaint_id==complaint_id))
            job.status='queued'
        with patch('staff.email_worker.send_email') as sender:
            send_pending()
        sender.assert_not_called()

    def test_restart_does_not_resend_a_claim_with_unknown_outcome(self):
        complaint_id=self.escalated()
        with auth.SessionLocal.begin() as db:
            job=db.scalar(select(models.EscalationEmail).where(models.EscalationEmail.complaint_id==complaint_id))
            job.status='sending'
            job.lease_until=guided.utc_now()-timedelta(minutes=1)
        with patch('staff.email_worker.send_email') as sender:
            send_pending()
        sender.assert_not_called()

    def test_inactive_recipient_is_not_emailed(self):
        complaint_id=self.escalated()
        with auth.SessionLocal.begin() as db:
            job=db.scalar(select(models.EscalationEmail).where(models.EscalationEmail.complaint_id==complaint_id))
            db.get(auth.User,job.recipient_id).is_active=False
        with patch('staff.email_worker.send_email') as sender:
            send_pending()
        sender.assert_not_called()

    def test_connection_failure_retries_but_read_timeout_is_uncertain(self):
        complaint_id=self.escalated()
        with patch('staff.email_worker.send_email',side_effect=EmailDeliveryError('brevo_connection_failed',retryable=True)):
            send_pending()
        with auth.SessionLocal.begin() as db:
            job=db.scalar(select(models.EscalationEmail).where(models.EscalationEmail.complaint_id==complaint_id))
            self.assertEqual(job.status,'retry')
            job.next_attempt_at=guided.utc_now()-timedelta(seconds=1)
        with patch('staff.email_worker.send_email',side_effect=EmailDeliveryError('brevo_timeout_outcome_unknown',uncertain=True)) as sender:
            send_pending(); send_pending()
        sender.assert_called_once()
        with auth.SessionLocal() as db:
            job=db.scalar(select(models.EscalationEmail).where(models.EscalationEmail.complaint_id==complaint_id))
            self.assertEqual(job.status,'delivery_uncertain')

    def test_four_hour_and_twenty_four_hour_acceptance_boundaries(self):
        from staff.escalation import flag_overdue
        from priority_ai.models import ComplaintPriority
        start=guided.utc_now()
        for route,hours in [('urgent',4),('standard',24)]:
            complaint_id=self.complaint()
            with auth.SessionLocal.begin() as db:
                db.get(ComplaintPriority,complaint_id).escalation_route=route
                db.get(ComplaintPriority,complaint_id).priority_level='HIGH' if route=='urgent' else 'MEDIUM'
            # Explicitly exercise the legacy timed urgent record. New urgent
            # acceptance is tested in test_immediate_urgent.py.
            with patch('staff.workflow.utc_now',return_value=start),patch('staff.workflow.acceptance_deadline',side_effect=lambda complaint,stamp:stamp+timedelta(hours=hours)):
                self.accept(complaint_id)
            due=start+timedelta(hours=hours)
            with patch('staff.escalation.utc_now',return_value=due-timedelta(microseconds=1)),patch('staff.workflow.utc_now',return_value=due-timedelta(microseconds=1)),patch('staff.email_worker.utc_now',return_value=due-timedelta(microseconds=1)),patch('staff.email_worker.send_email') as sender:
                flag_overdue(); send_pending()
                sender.assert_not_called()
            with patch('staff.escalation.utc_now',return_value=due),patch('staff.workflow.utc_now',return_value=due),patch('staff.email_worker.utc_now',return_value=due),patch('staff.email_worker.send_email',return_value={'transport':'brevo'}) as sender:
                flag_overdue(); send_pending(); flag_overdue(); send_pending()
                sender.assert_called_once()

    def test_responded_or_closed_cases_cancel_before_delivery(self):
        for status,response in [('in_progress',None),('resolved',None),('rejected',None),('submitted','Staff response')]:
            complaint_id=self.escalated()
            with auth.SessionLocal.begin() as db:
                complaint=db.get(guided.Complaint,complaint_id)
                complaint.status,complaint.admin_response=status,response
            with patch('staff.email_worker.send_email') as sender: send_pending()
            sender.assert_not_called()
            with auth.SessionLocal() as db:
                job=db.scalar(select(models.EscalationEmail).where(models.EscalationEmail.complaint_id==complaint_id))
                self.assertEqual(job.status,'cancelled')

    def test_retry_after_is_persisted_and_payload_key_stable(self):
        complaint_id=self.escalated()
        with patch('staff.email_worker.send_email',side_effect=EmailDeliveryError('brevo_rate_limited',retryable=True,retry_after=120)) as sender:
            send_pending()
        first_key=sender.call_args.kwargs['idempotency_key']
        with auth.SessionLocal.begin() as db:
            job=db.scalar(select(models.EscalationEmail).where(models.EscalationEmail.complaint_id==complaint_id))
            self.assertEqual(job.status,'retry')
            self.assertGreater((job.next_attempt_at-guided.utc_now()).total_seconds(),115)
            job.next_attempt_at=guided.utc_now()-timedelta(seconds=1)
        with patch('staff.email_worker.send_email',return_value={'transport':'brevo'}) as sender: send_pending()
        self.assertEqual(sender.call_args.kwargs['idempotency_key'],first_key)
