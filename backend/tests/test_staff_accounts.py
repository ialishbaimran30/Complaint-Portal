"""Staff account/recovery integration with isolated SQLite and mock Brevo."""
import re
import unittest
from datetime import timedelta
from unittest.mock import patch
from sqlalchemy import select, text
from fastapi.testclient import TestClient
from student_sandbox import app, auth, reset, engine
from recovery.models import AccountToken, now
from recovery.service import digest
from staff.account_models import StaffAccount
from staff.account_routes import GENERIC
from staff.migrate_accounts import migrate_connection

ORIGIN={'Origin':'http://localhost:5174'}
PASSWORD='StaffAccountTest123!'


class StaffAccountTests(unittest.TestCase):
    def setUp(self):
        reset()
        with auth.SessionLocal.begin() as db:
            for role in ('admin','hod','student'):
                db.add(auth.User(email=f'{role}@example.com',role=role,full_name=f'Existing {role}',
                                 password_hash=auth.password_hasher.hash(PASSWORD)))
        self.client=TestClient(app,headers=ORIGIN)

    def tearDown(self): self.client.close()
    def login(self,role='admin',email=None,password=PASSWORD):
        result=self.client.post('/api/auth/login',json={'email':email or f'{role}@example.com','password':password})
        self.assertEqual(result.status_code,200,result.text)
    def token(self,sender):return re.search(r'#token=([A-Za-z0-9_-]+)',sender.call_args.args[2]).group(1)
    def account(self):return self.client.get('/api/staff-account').json()['account']
    def request_email(self,email,password=PASSWORD):
        return self.client.post('/api/staff-account/email',json={'email':email,'current_password':password})
    def verify_email(self,token,role='admin'):
        return self.client.post(f'/api/staff-account/verify-email?role={role}',json={'token':token})
    def verified(self,role):
        self.login(role)
        with patch('email_service.send_email') as sender:
            self.assertEqual(self.request_email(f'{role}@example.com').status_code,200)
        token=self.token(sender)
        self.assertEqual(self.verify_email(token,role).status_code,200)

    def test_migration_rerun_preserves_id_name_and_email_ownership(self):
        with engine.begin() as connection:
            first=migrate_connection(connection)
            second=migrate_connection(connection)
        self.assertEqual(first['backfilled'],2)
        self.assertEqual(second['backfilled'],0)
        self.assertEqual(second['total_accounts'],2)
        with auth.SessionLocal() as db:
            rows=list(db.scalars(select(StaffAccount)))
            self.assertEqual(len(rows),2)
            self.assertTrue(all(row.verified_at is None for row in rows))
            self.assertEqual(db.scalar(select(auth.User).where(auth.User.role=='admin')).full_name,'Existing admin')

    def test_partial_schema_fails_explicitly_without_changing_users(self):
        StaffAccount.__table__.drop(engine)
        with engine.begin() as connection:connection.execute(text('CREATE TABLE staff_accounts (user_id INTEGER PRIMARY KEY)'))
        with auth.SessionLocal() as db:
            before=list(db.execute(select(auth.User.__table__).order_by(auth.User.id)).tuples())
        with self.assertRaisesRegex(RuntimeError,'Incomplete staff_accounts schema'):
            with engine.begin() as connection:migrate_connection(connection)
        with auth.SessionLocal() as db:
            self.assertEqual(before,list(db.execute(select(auth.User.__table__).order_by(auth.User.id)).tuples()))

    def test_runtime_does_not_silently_apply_staff_account_migration(self):
        StaffAccount.__table__.drop(engine)
        auth.init_auth_db()
        self.login('admin')
        response=self.client.get('/api/staff-account')
        self.assertEqual(response.status_code,503)
        self.assertIn('migration',response.json()['detail'])
        with engine.begin() as connection:migrate_connection(connection)
        self.assertEqual(self.client.get('/api/staff-account').status_code,200)

    def test_owner_and_role_permissions(self):
        self.assertEqual(self.client.get('/api/staff-account').status_code,401)
        self.login('student')
        self.assertEqual(self.client.get('/api/staff-account').status_code,403)
        self.assertEqual(self.client.patch('/api/staff-account/username',json={'username':'newname','current_password':PASSWORD}).status_code,403)
        self.login('admin');admin=self.account()
        self.login('hod');hod=self.account()
        self.assertNotEqual(admin['username'],hod['username'])
        result=self.client.get(f"/api/staff-account?user_id={admin['id']}").json()['account']
        self.assertEqual(result['id'],hod['id'])

    def test_username_password_uniqueness_validation_and_immediate_update(self):
        for role in ('admin','hod'):
            self.login(role)
            response=self.client.patch('/api/staff-account/username',json={'username':role+'new','current_password':'wrong'})
            self.assertEqual(response.status_code,400)
            self.assertEqual(self.client.patch('/api/staff-account/username',json={'username':'bad name','current_password':PASSWORD}).status_code,422)
            response=self.client.patch('/api/staff-account/username',json={'username':role.upper()+'New','current_password':PASSWORD})
            self.assertEqual(response.status_code,200,response.text)
            self.assertEqual(self.account()['username'],role+'new')
        self.assertEqual(self.client.patch('/api/staff-account/username',json={'username':'adminnew','current_password':PASSWORD}).status_code,409)
        self.assertEqual(self.client.patch('/api/staff-account/username',json={'username':'admin_999','current_password':PASSWORD}).status_code,409)

    def test_both_roles_email_verification_replacement_and_expiry(self):
        for role in ('admin','hod'):
            self.verified(role)
            self.assertTrue(self.account()['email_verified'])
            with patch('staff.account_routes.now',return_value=now()+timedelta(seconds=61)),patch('email_service.send_email') as sender:
                result=self.request_email(f'new-{role}@example.com')
            self.assertEqual(result.status_code,200,result.text)
            self.assertEqual(result.json()['delivery']['status'],'accepted')
            token=self.token(sender)
            self.assertIn(f'/staff/verify-email?as={role}#token=',sender.call_args.args[2])
            self.assertEqual(self.account()['email'],f'{role}@example.com')
            self.assertTrue(self.account()['email_verified'])
            self.assertEqual(self.verify_email(token,'hod' if role=='admin' else 'admin').status_code,400)
            self.assertEqual(self.verify_email(token,role).status_code,200)
            self.assertEqual(self.client.get('/api/auth/me').status_code,401)
            self.assertEqual(self.verify_email(token,role).status_code,400)
            self.login(role,email=f'new-{role}@example.com')
            self.assertEqual(self.account()['email'],f'new-{role}@example.com')

    def test_email_uniqueness_failure_preserves_old_address_and_tokens_are_hashed(self):
        self.login()
        self.assertEqual(self.request_email('hod@example.com').status_code,409)
        self.assertEqual(self.request_email('invalid').status_code,422)
        with patch('email_service.send_email',side_effect=RuntimeError('Synthetic failure')) as sender:
            response=self.request_email('pending@example.com')
        self.assertEqual(response.json()['delivery']['status'],'failed')
        self.assertEqual(self.account()['email'],'admin@example.com')
        token=self.token(sender)
        with auth.SessionLocal.begin() as db:
            row=db.get(AccountToken,digest(token));self.assertIsNotNone(row)
            row.expires_at=now()-timedelta(seconds=1)
        self.assertEqual(self.verify_email(token).status_code,400)

    def test_staff_recovery_both_roles_single_use_password_rules_session_revocation(self):
        for role in ('admin','hod'):
            self.verified(role)
            another=TestClient(app,headers=ORIGIN)
            another.post('/api/auth/login',json={'email':f'{role}@example.com','password':PASSWORD})
            with patch('email_service.send_email') as sender:
                response=self.client.post(f'/api/staff-account/forgot-password?role={role}',json={'email':f'{role}@example.com'})
            self.assertEqual(response.json(),{'message':GENERIC})
            self.assertEqual(sender.call_args.args[0],f'{role}@example.com')
            self.assertIn(f'/staff/reset-password?as={role}#token=',sender.call_args.args[2])
            token=self.token(sender)
            payload={'token':token,'password':'NewStaffTest123!','confirm_password':'NewStaffTest123!'}
            self.assertEqual(self.client.post('/api/student-recovery/reset-password',json=payload).status_code,400)
            self.assertEqual(self.client.post(f"/api/staff-account/reset-password?role={'hod' if role=='admin' else 'admin'}",json=payload).status_code,400)
            self.assertEqual(self.client.post(f'/api/staff-account/reset-password?role={role}',json={**payload,'password':'short','confirm_password':'short'}).status_code,422)
            response=self.client.post(f'/api/staff-account/reset-password?role={role}',json=payload)
            self.assertEqual(response.status_code,200,response.text)
            self.assertEqual(response.json()['login_path'],f'/login?as={role}&reset=success')
            self.assertEqual(self.client.post(f'/api/staff-account/reset-password?role={role}',json=payload).status_code,400)
            self.assertEqual(self.client.get('/api/auth/me').status_code,401)
            self.assertEqual(another.get('/api/auth/me').status_code,401);another.close()
            self.login(role,password='NewStaffTest123!')

    def test_generic_unverified_unknown_wrong_role_and_inactive_recovery(self):
        for role in ('admin','hod'):
            with patch('email_service.send_email') as sender:
                for email in (f'{role}@example.com','unknown@example.com','student@example.com',('hod' if role=='admin' else 'admin')+'@example.com'):
                    self.assertEqual(self.client.post(f'/api/staff-account/forgot-password?role={role}',json={'email':email}).json(),{'message':GENERIC})
                sender.assert_not_called()

    def test_staff_reset_expiry_and_identity_throttling(self):
        self.verified('admin')
        with patch('email_service.send_email') as sender:
            self.client.post('/api/staff-account/forgot-password?role=admin',json={'email':'admin@example.com'})
        token=self.token(sender)
        with auth.SessionLocal.begin() as db:db.get(AccountToken,digest(token)).expires_at=now()-timedelta(seconds=1)
        payload={'token':token,'password':'NewPassword123!','confirm_password':'NewPassword123!'}
        self.assertEqual(self.client.post('/api/staff-account/reset-password?role=admin',json=payload).status_code,400)
        for _ in range(9):
            self.assertEqual(self.client.patch('/api/staff-account/username',json={'username':'name','current_password':'wrong'}).status_code,400)
        self.assertEqual(self.client.patch('/api/staff-account/username',json={'username':'name','current_password':'wrong'}).status_code,429)

    def test_pending_replacement_uses_old_verified_address_and_reset_cancels_it(self):
        self.verified('admin')
        with patch('staff.account_routes.now',return_value=now()+timedelta(seconds=61)),patch('email_service.send_email') as sender:
            self.request_email('new-admin@example.com')
        replacement=self.token(sender)
        with patch('email_service.send_email') as sender:
            self.client.post('/api/staff-account/forgot-password?role=admin',json={'email':'admin@example.com'})
        self.assertEqual(sender.call_args.args[0],'admin@example.com')
        token=self.token(sender)
        self.assertEqual(self.client.post('/api/staff-account/reset-password?role=admin',json={'token':token,'password':'NewStaffPassword123!','confirm_password':'NewStaffPassword123!'}).status_code,200)
        self.assertEqual(self.verify_email(replacement).status_code,400)

    def test_expired_email_resend_replaces_old_token_and_does_not_send_inside_cooldown(self):
        self.login('hod')
        with patch('email_service.send_email') as sender:self.request_email('new-hod@example.com')
        first=self.token(sender)
        with patch('email_service.send_email') as sender:
            self.assertEqual(self.request_email('new-hod@example.com').status_code,429)
            sender.assert_not_called()
        with patch('staff.account_routes.now',return_value=now()+timedelta(seconds=61)),patch('email_service.send_email') as sender:
            self.assertEqual(self.request_email('new-hod@example.com').status_code,200)
        second=self.token(sender)
        self.assertEqual(self.verify_email(first,'hod').status_code,400)
        self.assertEqual(self.verify_email(second,'hod').status_code,200)

    def test_recovery_limits_and_inactive_staff_send_nothing(self):
        self.verified('hod')
        with patch('email_service.send_email') as sender:
            for _ in range(5):
                self.assertEqual(self.client.post('/api/staff-account/forgot-password?role=hod',json={'email':'hod@example.com'}).json(),{'message':GENERIC})
            self.assertEqual(sender.call_count,3)
        with auth.SessionLocal.begin() as db:
            user=db.scalar(select(auth.User).where(auth.User.role=='hod'))
            user.is_active=False
        with patch('email_service.send_email') as sender:
            self.assertEqual(self.client.post('/api/staff-account/forgot-password?role=hod',json={'email':'hod@example.com'}).json(),{'message':GENERIC})
            sender.assert_not_called()
