"""Mail reload and precedence tests using temporary synthetic files only."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import runtime_config as config


class RuntimeConfigTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / '.env'
        for name, value in [('ENV_FILE', self.path), ('LOCAL_FILE_ENABLED', True),
                            ('INHERITED_ENV_NAMES', frozenset()), ('_SEEDED', {}), ('_signature', None)]:
            patcher = patch.object(config, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        patcher = patch.dict(os.environ, {}, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_mail_settings_refresh_after_saved_env_edit(self):
        from email_service import configuration_errors, send_email
        import httpx
        self.path.write_text('BREVO_API_KEY=\nBREVO_SENDER_EMAIL=\n', encoding='utf-8')
        self.assertTrue(configuration_errors())
        self.path.write_text('BREVO_API_KEY=synthetic-new\nBREVO_SENDER_EMAIL=sender@example.com\n', encoding='utf-8')
        self.assertEqual(configuration_errors(), [])
        with patch('httpx.post', return_value=httpx.Response(201, json={'messageId': 'synthetic'})) as post:
            send_email('test@example.com', 'Synthetic', 'No real message')
        self.assertEqual(post.call_args.kwargs['headers']['api-key'], 'synthetic-new')
        self.assertNotIn('BREVO_API_KEY', os.environ)
        self.assertNotIn('synthetic-new', str(config.diagnostics()))

    def test_seeded_dotenv_values_do_not_mask_edited_file(self):
        self.path.write_text('BREVO_API_KEY=synthetic-fresh\n', encoding='utf-8')
        with patch.dict(os.environ, {'BREVO_API_KEY': 'synthetic-stale'}), patch.object(config, '_SEEDED', {'BREVO_API_KEY': 'synthetic-stale'}):
            self.assertEqual(config.value('BREVO_API_KEY'), 'synthetic-fresh')
            self.assertEqual(os.environ['BREVO_API_KEY'], 'synthetic-stale')

    def test_railway_environment_wins_even_if_explicitly_blank(self):
        self.path.write_text('BREVO_API_KEY=synthetic-file\n', encoding='utf-8')
        with patch.object(config, 'INHERITED_ENV_NAMES', frozenset({'BREVO_API_KEY'})), patch.dict(os.environ, {'BREVO_API_KEY': 'synthetic-platform'}):
            self.assertEqual(config.value('BREVO_API_KEY'), 'synthetic-platform')
            self.assertTrue(config.diagnostics()['process_value_differs_from_file']['BREVO_API_KEY'])
        with patch.object(config, 'INHERITED_ENV_NAMES', frozenset({'BREVO_API_KEY'})), patch.dict(os.environ, {'BREVO_API_KEY': ''}):
            self.assertEqual(config.value('BREVO_API_KEY'), '')

    def test_file_encoding_whitespace_and_disabled_local_loading(self):
        self.path.write_text('\ufeffBREVO_API_KEY=" synthetic-key "\nBREVO_SENDER_EMAIL=sender@example.com\n', encoding='utf-8')
        self.assertEqual(config.mail_values()['BREVO_API_KEY'], 'synthetic-key')
        with patch.object(config, 'LOCAL_FILE_ENABLED', False):
            self.assertFalse(config.mail_values()['BREVO_API_KEY'])
