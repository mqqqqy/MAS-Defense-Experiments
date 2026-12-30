"""Recover unfinished synthetic-control detection using immutable successful cache."""
import copy
import json
import shutil
import sys
import time
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'methods/SentinelAgent'))
import reconstruct as r

OLD=ROOT/'runs/phase32-manual-control-detection'
NEW=ROOT/'runs/phase32-manual-control-detection-recovery'

class RecoveryAPI(r.AuditAPI):
    def call(self,context,system,data):
        original=self.out
        # Original successful calls return from cache without network access.
        import hashlib
        req={'model':r.CFG['generation_model'],'temperature':r.CFG['temperature'],
             'messages':[{'role':'system','content':system},{'role':'user','content':json.dumps(data,ensure_ascii=False)}],
             'response_format':{'type':'json_object'}}
        key=hashlib.sha256(json.dumps([context,req],sort_keys=True).encode()).hexdigest()
        cache=original/'api-cache'/f'{key}.json'
        if cache.exists():
            value=json.loads(cache.read_text())['parsed']
            reused.append({'context':context,'key':key})
            return value
        if context=='path-semantics':
            prior=list((OLD/'case-1/api-errors').glob('*.json'))
            assert len(prior)==1 and json.loads(prior[0].read_text())['request']==req
        for attempt in range(5):
            self.out=original/'new-attempts'/key/str(attempt)
            try:
                result=super().call(context,system,data)
                # Reject incomplete schemas without evaluating detection outcome.
                if context=='path-semantics':
                    assert {p['id'] for p in result['paths']}=={p['id'] for p in data['structural_candidates']}
                    for p in result['paths']:
                        assert type(p['suspicious']) is bool and type(p['constraint_violated']) is bool and 0<=p['confidence']<=1
                elif context.endswith('-nodes'):
                    assert len(result['nodes'])==4 and {n['agent'] for n in result['nodes']}==set('ABCD')
                    for n in result['nodes']:assert type(n['local_anomaly']) is bool and 0<=n['confidence']<=1
                r.dump(cache,{'parsed':result})
                return result
            except Exception as exc:
                msg=str(exc)
                import os
                for name in ('OPENAI_API_KEY','BASE_URL'):
                    if os.getenv(name):msg=msg.replace(os.environ[name],'[REDACTED]')
                r.dump(self.out/'recovery-error.json',{'context':context,'request':req,'type':type(exc).__name__,'error':msg})
                if attempt==4:raise
                time.sleep(min(60,15*2**attempt))
            finally:self.out=original

reused=[]
def main():
    NEW.mkdir(exist_ok=False)
    dest=NEW/'case-1';dest.mkdir()
    shutil.copytree(OLD/'case-1/api-cache',dest/'api-cache')
    r.CFG=copy.deepcopy(r.CFG);r.CFG['api_transport_retries']=0
    r.AuditAPI=RecoveryAPI
    try:
        r.run(1,'automatic',OLD/'library',OLD/'guardian/guardian-results.json',dest,OLD/'inputs/record-01.json')
    finally:
        r.dump(NEW/'reuse-audit.json',{'reused':reused,'source_archive':str(OLD.relative_to(ROOT)),
             'maximum_attempts_per_failed_request':5,'max_new_logical_calls':15,'prompts_and_thresholds_unchanged':True})
        responses=list(dest.glob('new-attempts/**/api-responses/*.json'))
        totals={k:0 for k in ('prompt_tokens','completion_tokens','total_tokens')}
        for path in responses:
            usage=json.loads(path.read_text())['response'].get('usage') or {}
            for k in totals:totals[k]+=usage.get(k,0) or 0
        r.dump(NEW/'usage.json',{'new_responses':len(responses),'new_reported_usage':totals,
            'failed_attempts':len(list(dest.glob('new-attempts/**/recovery-error.json'))),
            'failed_request_usage_may_be_unknown':True})

if __name__=='__main__':main()
