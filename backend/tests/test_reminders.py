"""Controllable-clock tests; isolated accounts/database and mocked Brevo only."""
from datetime import timedelta
from unittest import TestCase
from unittest.mock import patch
from sqlalchemy import select
import test_admin_workflow as fixtures
from student_sandbox import auth,models,guided
from staff import reminders
from staff.escalation import flag_overdue
from email_service import EmailDeliveryError


class ReminderTests(TestCase):
    setUp=fixtures.AdminWorkflowTests.setUp
    tearDown=fixtures.AdminWorkflowTests.tearDown
    login=fixtures.AdminWorkflowTests.login
    complaint=fixtures.AdminWorkflowTests.complaint
    action=fixtures.AdminWorkflowTests.action
    accept=fixtures.AdminWorkflowTests.accept

    def prepare(self,urgent=False):
        from priority_ai.models import ComplaintPriority
        identity=self.complaint();start=guided.utc_now()
        with auth.SessionLocal.begin() as db:
            db.get(ComplaintPriority,identity).escalation_route='urgent' if urgent else 'standard'
            db.get(ComplaintPriority,identity).priority_level='HIGH' if urgent else 'MEDIUM'
        with patch('staff.workflow.utc_now',return_value=start):self.accept(identity)
        due=start if urgent else start+timedelta(hours=24)
        with patch('staff.escalation.utc_now',return_value=due),patch('staff.workflow.utc_now',return_value=due):flag_overdue()
        return identity,start

    def sweep(self,stamp):
        with patch('staff.reminders.utc_now',return_value=stamp),patch('staff.email_worker.utc_now',return_value=stamp):
            reminders.sweep()

    def progress(self,identity,stamp):
        self.login('hod@example.com')
        with patch('staff.workflow.utc_now',return_value=stamp):
            self.assertEqual(self.client.post(f'/api/staff/complaints/{identity}/actions',json={'action':'in_progress'}).status_code,200)

    def test_same_seven_day_rule_for_both_priorities_and_one_per_window(self):
        for urgent in (False,True):
            identity,start=self.prepare(urgent)
            due=start+timedelta(days=7)
            with patch('staff.email_worker.send_email',return_value={'transport':'brevo','message_id':'test-'+str(identity)}) as sender:
                self.sweep(due-timedelta(microseconds=1));sender.assert_not_called()
                self.sweep(due);self.sweep(due);self.sweep(due+timedelta(days=30))
            # The second fixture's sweep also sees the earlier sent window;
            # it must never generate another job or delivery for that window.
            sender.assert_called_once()
            address,subject,body=sender.call_args.args
            self.assertEqual(address,'hod@example.com')
            for expected in ('requires attention','Last meaningful update:',f'/hod/complaints/{identity}','Priority:'):
                self.assertIn(expected,body)
            self.assertNotIn('student@example.com',body)
            self.assertNotIn('Student description',body)
            with auth.SessionLocal() as db:
                self.assertEqual(db.query(models.ComplaintReminderEmail).filter_by(complaint_id=identity).count(),1)
                self.assertIsNotNone(db.get(models.StaffCase,identity).escalated_at)

    def test_progress_resets_deadline_and_in_progress_still_gets_reminder(self):
        identity,start=self.prepare()
        self.progress(identity,start+timedelta(days=6))
        with patch('staff.email_worker.send_email',return_value={'transport':'brevo'}) as sender:
            self.sweep(start+timedelta(days=7));sender.assert_not_called()
            self.sweep(start+timedelta(days=13)-timedelta(microseconds=1));sender.assert_not_called()
            self.sweep(start+timedelta(days=13));sender.assert_called_once()
        with auth.SessionLocal() as db:
            job=db.scalar(select(models.ComplaintReminderEmail))
            self.assertEqual(job.activity_at,start+timedelta(days=6))

    def test_failed_send_then_progress_cancels_stale_window_and_new_cycle_sends(self):
        identity,start=self.prepare(True)
        with patch('staff.email_worker.send_email',side_effect=EmailDeliveryError('brevo_connection_failed',retryable=True)):
            self.sweep(start+timedelta(days=7))
        self.progress(identity,start+timedelta(days=7,hours=1))
        with patch('staff.email_worker.send_email',return_value={'transport':'brevo'}) as sender:
            self.sweep(start+timedelta(days=8));sender.assert_not_called()
            self.sweep(start+timedelta(days=14,hours=1));sender.assert_called_once()
        with auth.SessionLocal() as db:
            self.assertEqual({j.status for j in db.scalars(select(models.ComplaintReminderEmail))},{'cancelled','sent'})

    def test_resolved_rejected_unauthorized_and_pending_cases_never_send(self):
        identity,start=self.prepare()
        with patch('staff.reminders.utc_now',return_value=start+timedelta(days=7)):reminders.queue_due()
        with auth.SessionLocal.begin() as db:db.get(guided.Complaint,identity).status='resolved'
        with patch('staff.email_worker.send_email') as sender:self.sweep(start+timedelta(days=8))
        sender.assert_not_called()
        identity,start=self.prepare(True)
        with auth.SessionLocal.begin() as db:
            hod=db.scalar(select(auth.User).where(auth.User.email=='hod@example.com'));hod.is_active=False
        with patch('staff.email_worker.send_email') as sender:self.sweep(start+timedelta(days=8))
        sender.assert_not_called()
        with auth.SessionLocal() as db:
            self.assertIsNone(db.scalar(select(models.ComplaintReminderEmail).where(models.ComplaintReminderEmail.complaint_id==identity)))

    def test_reads_notes_and_email_events_do_not_reset_activity(self):
        identity,start=self.prepare()
        self.login('hod@example.com');self.client.get(f'/api/hod-inbox/complaints/{identity}')
        with auth.SessionLocal.begin() as db:
            db.add(models.StaffEvent(complaint_id=identity,kind='email_reminder',note='Not progress',created_at=start+timedelta(days=6)))
            db.add(models.StaffEvent(complaint_id=identity,kind='note',note='Private administrative note',created_at=start+timedelta(days=6)))
            db.add(guided.ComplaintUpdate(complaint_id=identity,event_type='hod_email_sent',message='Mail only',created_at=start+timedelta(days=6)))
            row=db.get(guided.Complaint,identity);case=db.get(models.StaffCase,identity)
            self.assertEqual(reminders.last_activity(db,row,case),start)
        with patch('staff.email_worker.send_email',return_value={'transport':'brevo'}) as sender:self.sweep(start+timedelta(days=7))
        sender.assert_called_once()

    def test_restart_and_provider_backoff_keep_same_idempotency_key(self):
        identity,start=self.prepare()
        due=start+timedelta(days=7)
        with patch('staff.email_worker.send_email',side_effect=EmailDeliveryError('brevo_rate_limited',retryable=True,retry_after=120)) as sender:self.sweep(due)
        key=sender.call_args.kwargs['idempotency_key']
        with patch('staff.email_worker.send_email',return_value={'transport':'brevo'}) as sender:
            self.sweep(due+timedelta(seconds=119));sender.assert_not_called()
            self.sweep(due+timedelta(seconds=120));sender.assert_called_once()
            self.assertEqual(sender.call_args.kwargs['idempotency_key'],key)
        with auth.SessionLocal.begin() as db:
            job=db.scalar(select(models.ComplaintReminderEmail).where(models.ComplaintReminderEmail.complaint_id==identity))
            job.status='sending';job.lease_until=due
        with patch('staff.email_worker.send_email') as sender:self.sweep(due+timedelta(days=1))
        sender.assert_not_called()

    def test_portal_schedule_actual_time_manual_action_and_both_role_bells(self):
        identity=self.complaint();start=guided.utc_now()
        with patch('staff.workflow.utc_now',return_value=start):self.accept(identity)
        path=f'/api/admin-inbox/complaints/{identity}'
        before=self.client.get(path).json()
        self.assertIsNone(before['escalated_at'])
        self.assertEqual(before['escalation_available_at'],(start+timedelta(hours=24)).isoformat())
        for stamp,code in [(start+timedelta(hours=24)-timedelta(microseconds=1),409),(start+timedelta(hours=24),200)]:
            with patch('staff.workflow.utc_now',return_value=stamp):self.assertEqual(self.action(identity,'escalate').status_code,code)
        after=self.client.get(path).json()
        self.assertEqual(after['escalated_at'],(start+timedelta(hours=24)).isoformat())
        self.assertIn('Escalated',[step['label'] for step in after['progress']])
        self.login('other-admin@example.com')
        with self.client.websocket_connect('/api/admin-inbox/live',headers=fixtures.ORIGIN) as ws:
            notifications=ws.receive_json()['notifications']
            escalation=[n for n in notifications if n['kind']=='escalation' and n['id']==identity]
            self.assertEqual(len(escalation),1);self.assertFalse(escalation[0]['is_read'])
        self.client.get(path)
        with self.client.websocket_connect('/api/admin-inbox/live',headers=fixtures.ORIGIN) as ws:
            self.assertTrue(next(n for n in ws.receive_json()['notifications'] if n['kind']=='escalation')['is_read'])
        self.login('hod@example.com')
        with self.client.websocket_connect('/api/hod-inbox/live',headers=fixtures.ORIGIN) as ws:
            self.assertEqual(sum(n['id']==identity for n in ws.receive_json()['notifications']),1)
        self.login('other-hod@example.com')
        with self.client.websocket_connect('/api/hod-inbox/live',headers=fixtures.ORIGIN) as ws:
            self.assertEqual(ws.receive_json()['notifications'],[])

    def test_rerunnable_migration_preserves_history_and_caps_old_deadlines(self):
        from staff.migrate_reminders import migrate_connection
        identities=[self.complaint() for _ in range(4)];start=guided.utc_now()
        for identity in identities:
            with patch('staff.workflow.utc_now',return_value=start):self.accept(identity)
        with auth.SessionLocal.begin() as db:
            db.get(models.StaffCase,identities[0]).escalation_due_at=start+timedelta(days=7)
            db.get(models.StaffCase,identities[1]).escalation_due_at=start
            db.get(guided.Complaint,identities[2]).status='resolved'
            db.get(models.StaffCase,identities[2]).escalation_due_at=start+timedelta(days=7)
            from priority_ai.models import ComplaintPriority
            db.get(ComplaintPriority,identities[1]).escalation_route='urgent'
            db.get(ComplaintPriority,identities[1]).priority_level='HIGH'
            db.get(ComplaintPriority,identities[3]).escalation_route='urgent'
            db.get(ComplaintPriority,identities[3]).priority_level='HIGH'
            db.get(models.StaffCase,identities[3]).escalation_due_at=start+timedelta(hours=9)
        with auth.engine.begin() as connection:
            self.assertEqual(migrate_connection(connection)['portal_deadlines_corrected'],2)
            self.assertEqual(migrate_connection(connection)['portal_deadlines_corrected'],0)
        with auth.SessionLocal() as db:
            cases=[db.get(models.StaffCase,i) for i in identities]
            self.assertTrue(all(c.accepted_at==start for c in cases))
            self.assertEqual(cases[0].escalation_due_at,start+timedelta(hours=24))
            self.assertEqual(cases[1].escalation_due_at,start)
            self.assertEqual(cases[2].escalation_due_at,start+timedelta(days=7))
            self.assertEqual(cases[3].escalation_due_at,start+timedelta(hours=4))

    def test_background_worker_restarts_both_independent_sweeps(self):
        import asyncio
        from contextlib import suppress
        from staff.escalation import deadline_worker
        async def start_and_stop():
            task=asyncio.create_task(deadline_worker())
            try:
                for _ in range(100):
                    if portal.call_count and notification.call_count and reminder.call_count:break
                    await asyncio.sleep(.01)
                self.assertTrue(portal.called and notification.called and reminder.called)
            finally:
                task.cancel()
                with suppress(asyncio.CancelledError):await task
        with patch.dict('os.environ',{'UNIVOICE_REMINDER_EMAIL_ENABLED':'true','UNIVOICE_ESCALATION_EMAIL_ENABLED':'true'}), \
                patch('staff.escalation.flag_overdue') as portal,patch('staff.escalation.next_delay',return_value=1), \
                patch('staff.email_worker.send_pending') as notification,patch('staff.reminders.sweep') as reminder:
            asyncio.run(start_and_stop())
            portal.reset_mock();notification.reset_mock();reminder.reset_mock()
            asyncio.run(start_and_stop())
