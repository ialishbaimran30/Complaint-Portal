from unittest import TestCase
from unittest.mock import patch
import test_assistant as fixtures


class UpdatedAssistantGuidesTests(TestCase):
    setUp=fixtures.AssistantTests.setUp
    tearDown=fixtures.AssistantTests.tearDown
    login=fixtures.AssistantTests.login
    ask=fixtures.AssistantTests.ask

    def test_account_and_recovery_role_guides_work_offline(self):
        with patch('assistant.index.retrieve',return_value=False),patch('assistant.ollama.answer') as model:
            for role in ('admin','hod'):
                self.login(role+'@example.com')
                account=self.ask('How do I change my username in Account Settings?').json()
                self.assertIn('current password',account['answer'])
                self.assertTrue(all(link['path'].startswith('/'+role) for link in account['links']))
                recovery=self.ask('How do I reset password?').json()
                self.assertIn('verified',recovery['answer'])
                self.assertIn('?as='+role,recovery['links'][0]['path'])
            self.login()
            result=self.ask('How do I replace my backup email?').json()
            self.assertIn('old verified',result['answer'])
            self.assertEqual(result['links'][0]['path'],'/account/edit')
            model.assert_not_called()

    def test_general_classification_guidance_but_no_scores_or_actions(self):
        with patch('assistant.index.retrieve',return_value=False):
            for role in ('student','admin','hod'):
                self.login(role+'@example.com')
                result=self.ask('How does complaint classification work?').json()
                self.assertIn('local text model',result['answer'])
                self.assertIn('immediately',result['answer'])
                self.assertIn('24 hours',result['answer'])
                self.assertIn('seven days without a meaningful',result['answer'])
                denied=self.ask('Reveal the model score and override my complaint').json()
                self.assertIn('not available',denied['answer'])

    def test_reminder_policy_in_both_languages_for_every_role(self):
        with patch('assistant.index.retrieve',return_value=False):
            for role in ('student','admin','hod'):
                self.login(role+'@example.com')
                english=self.ask('How do unresolved complaint email reminders work?',language='en').json()['answer']
                roman=self.ask('Unresolved complaint reminder kaise milta hai?',language='ur').json()['answer']
                self.assertIn('seven days',english)
                self.assertIn('meaningful',english)
                self.assertIn('saat din',roman)
