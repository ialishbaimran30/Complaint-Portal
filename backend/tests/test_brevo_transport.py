import unittest
from unittest.mock import patch
from uuid import UUID
import httpx
from email_service import send_email, EmailDeliveryError, configuration

SETTINGS={'BREVO_API_KEY':'synthetic-key','BREVO_SENDER_EMAIL':'sender@example.com','BREVO_SENDER_NAME':'UniVoice'}


class BrevoTransportTests(unittest.TestCase):
    def setUp(self):
        patcher = patch('runtime_config._local_values', return_value={})
        patcher.start()
        self.addCleanup(patcher.stop)
    def send(self): return send_email('test@example.com','Test','Private synthetic body')

    def test_acceptance_requires_message_id_and_keeps_key_server_side(self):
        with patch.dict('os.environ',SETTINGS,clear=True),patch('httpx.post',return_value=httpx.Response(201,json={'messageId':'id-1'})) as post:
            self.assertEqual(self.send()['message_id'],'id-1')
            args=post.call_args.kwargs
            self.assertEqual(post.call_args.args[0],'https://api.brevo.com/v3/smtp/email')
            self.assertEqual(args['headers']['api-key'],'synthetic-key')
            UUID(args['json']['headers']['idempotencyKey'])
            self.assertNotIn('synthetic-key',str(configuration()))

    def test_no_false_success_for_errors_or_missing_acceptance(self):
        for status,payload in [(401,{}),(403,{}),(500,{}),(201,{}),(400,{'code':'duplicate_parameter'})]:
            with self.subTest(status=status,payload=payload),patch.dict('os.environ',SETTINGS,clear=True),patch('httpx.post',return_value=httpx.Response(status,json=payload)) as post:
                with self.assertRaises(EmailDeliveryError): self.send()
                post.assert_called_once()

    def test_connection_retry_is_bounded_and_reuses_key(self):
        with patch.dict('os.environ',SETTINGS,clear=True),patch('httpx.post',side_effect=[httpx.ConnectError('private'),httpx.Response(201,json={'messageId':'id'})]) as post,patch('email_service.time.sleep'):
            self.send()
            self.assertEqual(post.call_count,2)
            keys=[call.kwargs['json']['headers']['idempotencyKey'] for call in post.call_args_list]
            self.assertEqual(keys[0],keys[1])
        with patch.dict('os.environ',SETTINGS,clear=True),patch('httpx.post',side_effect=httpx.ConnectError('private')) as post,patch('email_service.time.sleep'):
            with self.assertRaisesRegex(EmailDeliveryError,'brevo_connection_failed'): self.send()
            self.assertEqual(post.call_count,3)

    def test_read_timeout_is_not_blindly_resent(self):
        with patch.dict('os.environ',SETTINGS,clear=True),patch('httpx.post',side_effect=httpx.ReadTimeout('private URL')) as post:
            with self.assertRaises(EmailDeliveryError) as result:self.send()
            self.assertTrue(result.exception.uncertain)
            self.assertNotIn('private',str(result.exception))
            post.assert_called_once()

    def test_rate_limit_respects_retry_after(self):
        with patch.dict('os.environ',SETTINGS,clear=True),patch('httpx.post',return_value=httpx.Response(429,headers={'Retry-After':'120'})) as post:
            with self.assertRaises(EmailDeliveryError) as result:self.send()
            self.assertEqual(result.exception.retry_after,120)
            post.assert_called_once()

    def test_missing_key_never_connects(self):
        with patch.dict('os.environ',{},clear=True),patch('httpx.post') as post:
            with self.assertRaisesRegex(EmailDeliveryError,'brevo_not_configured'):self.send()
            post.assert_not_called()

    def test_short_rate_limit_retry_keeps_same_request_key(self):
        with patch.dict('os.environ',SETTINGS,clear=True),patch('httpx.post',side_effect=[httpx.Response(429,headers={'Retry-After':'1'}),httpx.Response(201,json={'messageId':'id'})]) as post,patch('email_service.time.sleep') as sleep:
            self.send()
            sleep.assert_called_once_with(1)
            self.assertEqual(post.call_args_list[0].kwargs['json'],post.call_args_list[1].kwargs['json'])
