"""CPU-only character TF-IDF/logistic classifier. JSON artifact, no pickle/torch.

Synthetic labels are a transparent bootstrap, never independently verified
ground truth. The existing verified-label registry can supersede this model.
"""
import hashlib
import json
import os
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from priority_ai.learning import score, fit_artifact, binary_metrics
from priority_ai.context import serious_context, urgent_decision, MIN_URGENT_SCORE, ROUTING_POLICY

ROOT=Path(__file__).resolve().parent
DATA=ROOT/'urgency_examples.json'
MODEL=ROOT/'lightweight_model.json'
REPORT=ROOT/'lightweight_evaluation.json'
VERSION='univoice-char-logreg-synthetic-v3'


@lru_cache(maxsize=1)
def load_model():
    model=json.loads(MODEL.read_text(encoding='utf-8'))
    if model['type']!='char_ngram_logistic_v1' or model['version']!=VERSION:raise ValueError('Unsupported priority artifact')
    return model


def predict(title,description,category,model=None,use_registry=True):
    from priority_ai.learning import active_model
    # Only explicitly promoted, independently verified candidates take precedence.
    promoted=active_model() if use_registry else None
    artifact=promoted or model or load_model()
    text=title.strip()+'\n'+description.strip()
    probability=score(artifact,text)
    uncertain=.35 <= probability <= .65
    mandatory_review=os.getenv('PRIORITY_REQUIRE_HUMAN_REVIEW','false').lower()=='true'
    serious=serious_context(text)
    # Review state is independent of severity. Neither uncertainty nor a
    # require-review setting is affirmative evidence that a routine case is urgent.
    urgent=urgent_decision(probability,text,artifact.get('threshold',MIN_URGENT_SCORE))
    label='HIGH' if urgent else 'MEDIUM'
    return {'priority_level':label,'ai_priority_score':probability if urgent else 1-probability,
            'ai_priority_reason':f'{category}: local character-context model selected '+('urgent' if urgent else 'normal/medium')+
                f'; uncalibrated urgent score {probability:.3f}. '+
                ('Serious context, uncertainty or configured policy requires staff review.' if serious or uncertain or mandatory_review else 'Based on submitted title and description; no external facts inferred.'),
            'ai_classified_at':datetime.now(timezone.utc),'priority_review_status':'pending' if serious or uncertain or mandatory_review else 'auto_classified',
            'model_version':artifact['version']+';'+ROUTING_POLICY,'escalation_route':'urgent' if urgent else 'standard'}


def evaluate(artifact,rows):
    report={'version':artifact['version'],'provenance':'Synthetic authored examples only; no private or independently verified records.',
            'counts':{},'metrics':{}}
    for split in ('train','validation','test'):
        report['counts'][split]={language:{label:sum(r['split']==split and r['language']==language and r['label']==label for r in rows)
            for label in ('URGENT','STANDARD')} for language in ('en','ur','roman_ur')}
    for split in ('validation','test'):
        for language in ('all','en','ur','roman_ur'):
            group=[r for r in rows if r['split']==split and (language=='all' or r['language']==language)]
            decisions=[predict('',r['text'],'Evaluation',artifact,use_registry=False)['escalation_route']=='urgent' for r in group]
            metrics=binary_metrics(group,decisions)
            tn,fp=metrics['confusion_matrix_actual_standard_urgent'][0];fn,tp=metrics['confusion_matrix_actual_standard_urgent'][1]
            metrics['accuracy']=(tp+tn)/max(1,len(group))
            metrics['false_positives']=[r['text'] for r,p in zip(group,decisions) if r['label']=='STANDARD' and p]
            metrics['per_class']={
                'URGENT':{'precision':tp/max(1,tp+fp),'recall':tp/max(1,tp+fn),'f1':2*tp/max(1,2*tp+fp+fn),'support':tp+fn},
                'STANDARD':{'precision':tn/max(1,tn+fn),'recall':tn/max(1,tn+fp),'f1':2*tn/max(1,2*tn+fp+fn),'support':tn+fp}}
            report['metrics'][split+'/'+language]=metrics
    return report


if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser();parser.add_argument('command',choices=['train','evaluate']);args=parser.parse_args()
    rows=json.loads(DATA.read_text(encoding='utf-8'))['examples']
    if len({r['text'].casefold() for r in rows})!=len(rows):raise SystemExit('Duplicate/cross-split text')
    if args.command=='train':
        artifact=fit_artifact([r for r in rows if r['split']=='train'],VERSION,hashlib.sha256(DATA.read_bytes()).hexdigest(),regularization=8)
        artifact['threshold']=MIN_URGENT_SCORE
        MODEL.write_text(json.dumps(artifact,ensure_ascii=False),encoding='utf-8')
    else:artifact=load_model()
    result=evaluate(artifact,rows)
    REPORT.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(result['metrics'],ensure_ascii=True,indent=2))
