import asyncio
import json
import unittest
from priority_ai.lightweight import load_model,predict,DATA,REPORT
from priority_ai.classifier import PriorityClassifier


class LightweightPriorityTests(unittest.TestCase):
    def test_real_model_cases_and_conservative_review(self):
        for text in ['This is not urgent but a student is unconscious and cannot breathe.',
                     'A student keeps stalking me and threatening an attack.','Dense smke and firre are spreading in an occupied lab.']:
            self.assertEqual(predict(text,text,'Synthetic',use_registry=False)['escalation_route'],'urgent',text)
        for text in ['Urgent need of projector','The projector needs routine maintenance next month','This is not urgent; please check the projector next week']:
            self.assertEqual(predict(text,text,'Synthetic',use_registry=False)['escalation_route'],'standard',text)
        result=predict('Unknown context','Unclear issue with possible consequences','Synthetic',use_registry=False)
        self.assertIsInstance(result['ai_priority_score'],float)
        self.assertIn('uncalibrated',result['ai_priority_reason'])

    def test_frozen_splits_and_actual_urdu_are_present(self):
        rows=json.loads(DATA.read_text(encoding='utf-8'))['examples']
        self.assertEqual(len(rows),196)
        self.assertEqual(len({row['text'].casefold() for row in rows}),len(rows))
        self.assertTrue(all(any(ord(char)>127 for char in row['text']) for row in rows if row['language']=='ur'))
        self.assertEqual({row['split'] for row in rows},{'train','validation','test'})
        report=json.loads(REPORT.read_text(encoding='utf-8'))
        self.assertEqual(report['metrics']['test/all']['support'],24)

    def test_lightweight_backend_loads_without_transformer_download(self):
        from unittest.mock import patch
        model=PriorityClassifier()
        with patch.dict('os.environ',{'PRIORITY_MODEL_ENABLED':'true','PRIORITY_CLASSIFIER_BACKEND':'lightweight'}):
            self.assertTrue(model.load())
        result=asyncio.run(model.classify('Gas leak','A gas leak in an occupied laboratory','Safety'))
        self.assertEqual(result['escalation_route'],'urgent')
        self.assertEqual(model.lightweight,load_model())

    def test_promoted_threshold_and_mandatory_review_remain_conservative(self):
        from unittest.mock import patch
        with patch('priority_ai.learning.active_model',return_value={'version':'verified-test','threshold':.3}),patch('priority_ai.lightweight.score',return_value=.32):
            self.assertEqual(predict('Routine issue','Planned work','Synthetic')['escalation_route'],'standard')
        with patch.dict('os.environ',{'PRIORITY_REQUIRE_HUMAN_REVIEW':'true'}):
            result=predict('Routine maintenance','Routine maintenance next month','Synthetic',use_registry=False)
            self.assertEqual(result['priority_review_status'],'pending')
            self.assertEqual(result['escalation_route'],'standard')

    def test_borderline_score_and_review_requirement_do_not_manufacture_urgency(self):
        from unittest.mock import patch
        for score in (.35,.4649,.5,.6,.649):
            with patch('priority_ai.lightweight.score',return_value=score),patch.dict('os.environ',{'PRIORITY_REQUIRE_HUMAN_REVIEW':'true'}):
                result=predict('Attendance correction','Please fix the attendance register','Academic',use_registry=False)
                self.assertEqual(result['priority_level'],'MEDIUM')
                self.assertEqual(result['escalation_route'],'standard')
                self.assertEqual(result['priority_review_status'],'pending')
        with patch('priority_ai.lightweight.score',return_value=.4):
            self.assertEqual(predict('Exposed wires','Exposed live wires are endangering students','Academic',use_registry=False)['escalation_route'],'urgent')

    def test_negated_danger_and_nonurgent_request_do_not_trigger_safety_guard(self):
        from priority_ai.context import serious_context, immediate_equipment_request
        self.assertFalse(serious_context('No one is threatening to attack me.'))
        self.assertTrue(serious_context('No one has stopped the dangerous gas leak.'))
        self.assertFalse(immediate_equipment_request('A nonurgent need of projector for next month.'))
        self.assertTrue(serious_context('کوئی ہراساں کر رہا ہے۔'))
