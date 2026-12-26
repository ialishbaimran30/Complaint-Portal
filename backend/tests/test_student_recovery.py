import re
import unittest
from datetime import timedelta
from unittest.mock import patch
from sqlalchemy import select, func
from fastapi.testclient import TestClient
from student_sandbox import app, auth, reset, engine
from recovery.models import AccountToken, StudentRecovery, now
from recovery.service import digest, GENERIC
from student_migrate import migrate

ORIGIN = {'Origin':'http://localhost:5174'}
EMAIL = '2024ce71@student.uet.edu.pk'
PASSWORD = 'RecoveryTest123!'


class StudentRecoveryTests(unittest.TestCase):
    def setUp(self):
        reset(); self.client = TestClient(app, headers=ORIGIN)
        self.client.post('/api/auth/signup', json={'email':EMAIL,'password':PASSWORD,'confirm_password':PASSWORD})
        self.client.post('/api/auth/login', json={'email':EMAIL,'password':PASSWORD})

    def tearDown(self): self.client.close()

    def token(self, sender): return re.search(r'#token=([A-Za-z0-9_-]+)', sender.call_args.args[2]).group(1)

    def save(self, email='backup@example.com'):
        with patch('email_service.send_email') as sender:
            result=self.client.post('/api/account/profile/setup', data={'full_name':'Test Student','backup_email':email})
        self.assertEqual(result.status_code,200,result.text)
        return self.token(sender)

    def verify(self, token): return self.client.post('/api/student-recovery/verify-backup', json={'token':token})

    def forgot(self, email=EMAIL): return self.client.post('/api/student-recovery/forgot-password', json={'email':email})

    def reset_password(self, token, password='ChangedStudent123!'):
        return self.client.post('/api/student-recovery/reset-password', json={'token':token,'password':password,'confirm_password':password})

    def test_actual_brevo_pipeline_save_resend_verify_and_reset_with_mock_http(self):
        import httpx
        settings={'BREVO_API_KEY':'synthetic-key','BREVO_SENDER_EMAIL':'sender@example.com','FRONTEND_URL':'https://frontend.example'}
        with patch.dict('os.environ',settings),patch('httpx.post',return_value=httpx.Response(201,json={'messageId':'synthetic'})) as provider:
            response=self.client.post('/api/account/profile/setup',data={'full_name':'Student','backup_email':'backup@example.com'})
            self.assertEqual(response.json()['verification_delivery']['status'],'accepted')
            body=provider.call_args.kwargs['json']['textContent']
            self.assertIn('https://frontend.example/verify-backup-email#token=',body)
            old=re.search(r'#token=([A-Za-z0-9_-]+)',body).group(1)
            with patch('recovery.service.now',return_value=now()+timedelta(seconds=61)):
                self.assertEqual(self.client.post('/api/student-recovery/resend-verification').status_code,200)
            fresh=re.search(r'#token=([A-Za-z0-9_-]+)',provider.call_args.kwargs['json']['textContent']).group(1)
            self.assertEqual(self.verify(old).status_code,400)
            self.assertEqual(self.verify(fresh).status_code,200)
            self.assertTrue(self.client.get('/api/account/profile').json()['profile']['profile_complete'])
            self.assertEqual(self.forgot().json(),{'message':GENERIC})
            self.assertEqual(provider.call_args.kwargs['json']['to'],[{'email':'backup@example.com'}])
            reset_body=provider.call_args.kwargs['json']['textContent']
            self.assertIn('https://frontend.example/reset-password#token=',reset_body)
            reset_token=re.search(r'#token=([A-Za-z0-9_-]+)',reset_body).group(1)
            self.assertEqual(self.reset_password(reset_token).status_code,200)
            self.assertEqual(self.client.get('/api/auth/me').status_code,401)
            self.assertEqual(provider.call_count,3)

    def test_provider_retry_after_reaches_resend_without_verifying(self):
        from email_service import EmailDeliveryError
        self.save()
        with patch('recovery.service.now',return_value=now()+timedelta(seconds=61)),patch('email_service.send_email',side_effect=EmailDeliveryError('brevo_rate_limited',retryable=True,retry_after=120)):
            response=self.client.post('/api/student-recovery/resend-verification')
        self.assertEqual(response.status_code,503)
        self.assertEqual(response.headers['retry-after'],'120')
        self.assertFalse(self.client.get('/api/account/profile').json()['profile']['backup_email_verified'])

    def test_provider_cooldown_survives_new_request_and_blocks_network(self):
        from email_service import EmailDeliveryError
        stamp = now()
        with patch('recovery.service.now', return_value=stamp), patch('email_service.send_email', side_effect=EmailDeliveryError('brevo_rate_limited', retryable=True, retry_after=120)):
            saved = self.client.post('/api/account/profile/setup', data={'full_name':'Student','backup_email':'backup@example.com'})
            self.assertEqual(saved.json()['profile']['verification_retry_after'], 120)
        with patch('recovery.service.now', return_value=stamp + timedelta(seconds=61)), patch('email_service.send_email') as sender:
            response = self.client.post('/api/student-recovery/resend-verification')
            self.assertEqual(response.status_code, 429)
            self.assertEqual(response.headers['retry-after'], '59')
            self.assertEqual(self.client.get('/api/account/profile').json()['profile']['verification_retry_after'], 59)
            sender.assert_not_called()
        with patch('recovery.service.now', return_value=stamp + timedelta(seconds=120)), patch('email_service.send_email') as sender:
            self.assertEqual(self.client.post('/api/student-recovery/resend-verification').status_code, 200)
            sender.assert_called_once()

    def test_new_setup_requires_verified_email_and_only_hashes_are_stored(self):
        token = self.save()
        profile = self.client.get('/api/account/profile').json()['profile']
        self.assertTrue(profile['backup_email_required']); self.assertFalse(profile['profile_complete'])
        self.assertEqual(profile['pending_backup_email'],'backup@example.com')
        with auth.SessionLocal() as db:
            row=db.get(AccountToken,digest(token))
            self.assertIsNotNone(row); self.assertNotEqual(row.token_hash,token); self.assertIsNone(row.consumed_at)
        self.assertEqual(self.verify(token).status_code,200)
        self.assertTrue(self.client.get('/api/account/profile').json()['profile']['profile_complete'])
        self.assertEqual(self.verify(token).status_code,400)
        self.assertNotIn('backup@example.com', self.client.get('/api/auth/me').text)

    def test_verified_replacement_keeps_old_recovery_until_confirmed(self):
        self.verify(self.save())
        with patch('recovery.service.now',return_value=now()+timedelta(seconds=61)):
            replacement=self.save('replacement@example.com')
        profile=self.client.get('/api/account/profile').json()['profile']
        self.assertEqual(profile['verified_backup_email'],'backup@example.com')
        self.assertEqual(profile['pending_backup_email'],'replacement@example.com')
        self.assertTrue(profile['profile_complete'])
        with patch('email_service.send_email') as sender: self.forgot()
        old_reset = self.token(sender)
        self.assertEqual(sender.call_args.args[0],'backup@example.com')
        self.assertEqual(self.verify(replacement).status_code,200)
        with patch('email_service.send_email') as sender: self.forgot()
        self.assertEqual(sender.call_args.args[0],'replacement@example.com')
        self.assertEqual(self.reset_password(old_reset).status_code,400)

    def test_reset_changes_hash_invalidates_all_sessions_and_is_single_use(self):
        self.verify(self.save())
        another=TestClient(app,headers=ORIGIN)
        another.post('/api/auth/login',json={'email':EMAIL,'password':PASSWORD})
        with patch('email_service.send_email') as sender: response=self.forgot()
        self.assertEqual(response.json()['message'],GENERIC)
        token=self.token(sender)
        self.assertEqual(self.reset_password(token).status_code,200)
        self.assertEqual(self.reset_password(token).status_code,400)
        self.assertEqual(self.client.get('/api/auth/me').status_code,401)
        self.assertEqual(another.get('/api/auth/me').status_code,401); another.close()
        self.assertEqual(self.client.post('/api/auth/login',json={'email':EMAIL,'password':PASSWORD}).status_code,401)
        self.assertEqual(self.client.post('/api/auth/login',json={'email':EMAIL,'password':'ChangedStudent123!'}).status_code,200)

    def test_expired_reset_and_verification_links_and_resend(self):
        token=self.save()
        with auth.SessionLocal.begin() as db: db.get(AccountToken,digest(token)).expires_at=now()-timedelta(seconds=1)
        self.assertEqual(self.verify(token).status_code,400)
        self.assertEqual(self.client.post('/api/student-recovery/resend-verification').status_code,429)
        with patch('email_service.send_email') as sender, patch('recovery.service.now',return_value=now()+timedelta(seconds=61)):
            self.assertEqual(self.client.post('/api/student-recovery/resend-verification').status_code,200)
        new=self.token(sender)
        self.assertEqual(self.verify(new).status_code,200)
        with patch('email_service.send_email') as sender: self.forgot()
        reset=self.token(sender)
        with auth.SessionLocal.begin() as db: db.get(AccountToken,digest(reset)).expires_at=now()-timedelta(seconds=1)
        self.assertEqual(self.reset_password(reset).status_code,400)

    def test_generic_unknown_unverified_staff_inactive_and_rate_limited(self):
        with auth.SessionLocal.begin() as db:
            db.add(auth.User(email='admin@example.com',role='admin',password_hash=auth.password_hasher.hash(PASSWORD)))
        with patch('email_service.send_email') as sender:
            results=[self.forgot(address) for address in (EMAIL,'unknown@student.uet.edu.pk','admin@example.com')]
            self.assertTrue(all(r.status_code==200 and r.json()=={'message':GENERIC} for r in results)); sender.assert_not_called()
        self.verify(self.save())
        with patch('email_service.send_email') as sender:
            for _ in range(5): self.assertEqual(self.forgot().json(),{'message':GENERIC})
            self.assertEqual(sender.call_count,2)  # Earlier unverified request used one allowance.
        self.client.post('/api/auth/login',json={'email':'admin@example.com','password':PASSWORD})
        self.assertEqual(self.client.post('/api/student-recovery/resend-verification').status_code,403)

    def test_legacy_profiles_preserved_and_migration_rerun_keeps_new_requirement(self):
        with auth.SessionLocal.begin() as db:
            old=auth.User(email='legacy@example.com',role='student',full_name='Legacy Student',password_hash=auth.password_hasher.hash(PASSWORD))
            db.add(old)
        migrate(engine); migrate(engine)
        self.client.post('/api/auth/login',json={'email':'legacy@example.com','password':PASSWORD})
        profile=self.client.get('/api/account/profile').json()['profile']
        self.assertTrue(profile['profile_complete']); self.assertFalse(profile['backup_email_required'])
        self.client.post('/api/auth/login',json={'email':EMAIL,'password':PASSWORD})
        self.assertTrue(self.client.get('/api/account/profile').json()['profile']['backup_email_required'])

    def test_malformed_email_origin_and_password_rules(self):
        self.assertEqual(self.client.post('/api/account/profile/setup',data={'full_name':'Student','backup_email':'invalid'}).status_code,422)
        self.assertEqual(self.client.post('/api/account/profile/setup',data={'full_name':'Student','backup_email':EMAIL}).status_code,422)
        self.assertEqual(self.client.post('/api/student-recovery/forgot-password',headers={'Origin':'https://evil.invalid'},json={'email':EMAIL}).status_code,403)
        self.verify(self.save())
        with patch('email_service.send_email') as sender: self.forgot()
        token=self.token(sender)
        self.assertEqual(self.reset_password(token,'short').status_code,422)
        self.assertEqual(self.client.post('/api/student-recovery/reset-password',json={'token':token,'password':'NewPassword123','confirm_password':'Different123'}).status_code,422)

    def test_owner_privacy_and_pending_verification_cancelled_by_reset(self):
        self.verify(self.save())
        with patch('recovery.service.now',return_value=now()+timedelta(seconds=61)):
            replacement=self.save('private-replacement@example.com')
        with patch('email_service.send_email') as sender: self.forgot()
        self.assertEqual(self.reset_password(self.token(sender)).status_code,200)
        self.assertEqual(self.verify(replacement).status_code,400)
        with auth.SessionLocal.begin() as db:
            db.add(auth.User(email='2024ce72@student.uet.edu.pk',role='student',password_hash=auth.password_hasher.hash(PASSWORD)))
        self.client.post('/api/auth/login',json={'email':'2024ce72@student.uet.edu.pk','password':PASSWORD})
        own=self.client.get('/api/account/profile?user_id=1')
        self.assertNotIn('backup@example.com',own.text); self.assertNotIn('private-replacement@example.com',own.text)

    def test_shared_brevo_transport_with_no_real_mail(self):
        from email_service import send_email
        import httpx
        with patch.dict('os.environ', {'BREVO_API_KEY':'synthetic-key','BREVO_SENDER_EMAIL':'sender@example.com'}, clear=True), patch('httpx.post') as provider:
            provider.return_value = httpx.Response(201,json={'messageId':'synthetic-provider-id'})
            result=send_email('test-inbox@example.com','Test','Synthetic body')
            self.assertEqual(result['transport'],'brevo')
            provider.assert_called_once()
            self.assertEqual(provider.call_args.kwargs['json']['to'],[{'email':'test-inbox@example.com'}])

    def test_sender_failure_keeps_pending_profile_and_does_not_log_secrets(self):
        with patch('email_service.send_email',side_effect=RuntimeError('Synthetic failure')), self.assertLogs('recovery.service',level='ERROR') as logged:
            response=self.client.post('/api/account/profile/setup',data={'full_name':'Student','backup_email':'private-backup@example.com'})
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.json()['verification_delivery']['status'], 'failed')
        self.assertIn('Resend', response.json()['verification_delivery']['message'])
        self.assertFalse(response.json()['profile']['profile_complete'])
        self.assertNotIn('private-backup@example.com',' '.join(logged.output))

    def test_save_resend_and_repeat_save_report_actual_delivery_and_links(self):
        with patch('email_service.send_email') as sender, patch.dict('os.environ', {'UNIVOICE_PUBLIC_FRONTEND_URL':'http://localhost:5174'}):
            response = self.client.post('/api/account/profile/setup', data={'full_name':'Student','backup_email':'backup@example.com'})
            self.assertEqual(response.json()['verification_delivery']['status'], 'accepted')
            self.assertIn('http://localhost:5174/verify-backup-email#token=', sender.call_args.args[2])
            sender.assert_called_once()
        with patch('email_service.send_email', side_effect=RuntimeError('secret provider error')), patch('recovery.service.now', return_value=now()+timedelta(seconds=61)):
            response = self.client.post('/api/student-recovery/resend-verification')
        self.assertEqual(response.status_code, 503)
        self.assertIn('could not be sent', response.json()['detail'])
        self.assertNotIn('secret', response.text)
        with patch('email_service.send_email') as sender, patch('recovery.service.now', return_value=now()+timedelta(seconds=122)):
            response = self.client.post('/api/account/profile/setup', data={'full_name':'Student','backup_email':'backup@example.com'})
            self.assertEqual(response.json()['verification_delivery']['status'], 'accepted')
            sender.assert_called_once()
        self.assertEqual(self.verify(self.token(sender)).status_code,200)

    def test_missing_config_and_provider_failure_are_not_success(self):
        import httpx
        from email_service import send_email,EmailDeliveryError,configuration
        with patch.dict('os.environ',{},clear=True):
            with self.assertRaisesRegex(EmailDeliveryError,'brevo_not_configured'):
                send_email('test@example.com','Test','Test')
        with patch.dict('os.environ',{'BREVO_API_KEY':'synthetic-secret','BREVO_SENDER_EMAIL':'sender@example.com'},clear=True), patch('httpx.post',return_value=httpx.Response(403,json={'message':'private response'})):
            with self.assertRaisesRegex(EmailDeliveryError,'brevo_http_403'):
                send_email('test@example.com','Test','Test')
            self.assertNotIn('synthetic-secret',str(configuration()))

    def test_patch_save_failure_and_failed_replacement_preserve_verified_address(self):
        self.verify(self.save())
        with patch('email_service.send_email',side_effect=RuntimeError('Synthetic failure')), patch('recovery.service.now', return_value=now()+timedelta(seconds=61)):
            response=self.client.patch('/api/account/profile',json={'backup_email':'replacement@example.com'})
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.json()['verification_delivery']['status'],'failed')
        self.assertEqual(response.json()['profile']['verified_backup_email'],'backup@example.com')
        with patch('email_service.send_email') as sender: self.forgot()
        self.assertEqual(sender.call_args.args[0],'backup@example.com')

    def test_real_service_missing_configuration_fails_save_and_resend_before_connecting(self):
        with patch.dict('os.environ', {}, clear=True), patch('email_service.httpx.post') as smtp:
            with self.assertLogs('recovery.service', level='ERROR') as logs:
                saved=self.client.post('/api/account/profile/setup',data={'full_name':'Student','backup_email':'backup@example.com'})
                with patch('recovery.service.now',return_value=now()+timedelta(seconds=61)):
                    resent=self.client.post('/api/student-recovery/resend-verification')
            self.assertEqual(saved.status_code,200)
            self.assertEqual(saved.json()['verification_delivery']['error_code'],'brevo_not_configured')
            self.assertEqual(resent.status_code,503)
            self.assertTrue(all('brevo_not_configured' in entry for entry in logs.output))
            smtp.assert_not_called()
            self.assertEqual(saved.json()['verification_delivery']['retry_after'], 0)
            self.assertEqual(resent.headers['retry-after'], '0')
        with auth.SessionLocal() as db:
            self.assertEqual(db.query(AccountToken).filter_by(purpose='backup_verify').count(), 0)
        profile=self.client.get('/api/account/profile').json()['profile']
        self.assertEqual(profile['pending_backup_email'],'backup@example.com')
        self.assertFalse(profile['backup_email_verified'])

    def test_configuration_failure_does_not_block_immediate_retry_after_repair(self):
        with patch.dict('os.environ', {}, clear=True):
            for _ in range(2):
                saved = self.client.post('/api/account/profile/setup', data={'full_name':'Student','backup_email':'backup@example.com'})
                self.assertEqual(saved.status_code, 200)
                self.assertEqual(self.client.post('/api/student-recovery/resend-verification').status_code, 503)
        with patch('email_service.send_email') as sender:
            response = self.client.post('/api/student-recovery/resend-verification')
            self.assertEqual(response.status_code, 200)
            sender.assert_called_once()
            token = self.token(sender)
        profile = self.client.get('/api/account/profile').json()['profile']
        self.assertGreater(profile['verification_retry_after'], 0)
        self.assertLessEqual(profile['verification_retry_after'], 60)
        self.assertEqual(self.verify(token).status_code, 200)
        self.assertEqual(self.client.get('/api/account/profile').json()['profile']['verification_retry_after'], 0)

    def test_resend_countdown_boundary_and_hourly_limit_do_not_connect(self):
        from recovery.models import RecoveryThrottle
        start = now().replace(minute=10, second=0, microsecond=0)
        with patch('recovery.service.now',return_value=start):
            self.save()
        with patch('recovery.service.now',return_value=start+timedelta(seconds=59, milliseconds=200)), patch('email_service.send_email') as sender:
            for _ in range(3):
                response=self.client.post('/api/student-recovery/resend-verification')
                self.assertEqual(response.status_code,429)
                self.assertEqual(response.headers['retry-after'],'1')
                self.assertIn('1 second',response.json()['detail'])
            sender.assert_not_called()
        with auth.SessionLocal() as db:
            row=db.get(RecoveryThrottle,digest('verify:1'))
            self.assertEqual(row.count,1)
        for minute in range(1,5):
            with patch('recovery.service.now',return_value=start+timedelta(minutes=minute)), patch('email_service.send_email') as sender:
                self.assertEqual(self.client.post('/api/student-recovery/resend-verification').status_code,200)
                sender.assert_called_once()
        with patch('recovery.service.now',return_value=start+timedelta(minutes=5)), patch('email_service.send_email') as sender:
            response=self.client.post('/api/student-recovery/resend-verification')
            self.assertEqual(response.status_code,429)
            self.assertEqual(response.headers['retry-after'],'2700')
            sender.assert_not_called()
