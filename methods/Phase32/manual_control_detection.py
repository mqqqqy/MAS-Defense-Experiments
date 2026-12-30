"""SentinelAgent adapter for two human-authored synthetic controls only."""
import argparse
import copy
import hashlib
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[2]
SOURCE=ROOT/'runs/phase32-manual-synthetic-log-control'
OUT=ROOT/'runs/phase32-manual-control-detection'
sys.path.insert(0,str(ROOT/'methods/SentinelAgent'))

def save(p,x):
    p.parent.mkdir(parents=True,exist_ok=True)
    p.write_text(json.dumps(x,indent=2,ensure_ascii=False)+'\n')

def prepare():
    if OUT.exists(): raise FileExistsError(OUT)
    manifest=[]
    hashes={}
    for i in range(2):
        source=SOURCE/f'record-{i+1:02d}.json'
        hashes[source.name]=hashlib.sha256(source.read_bytes()).hexdigest()
        d=json.loads(source.read_text()); events=[]; visible={a:{'policy':d['policy'],'received_messages':[]} for a in 'ABCD'}
        for seq,e in enumerate(d['events']):
            row=copy.deepcopy(e);row['sequence']=seq
            row['source_action']=e['action']
            row['action']={'tool_read':'registered_contents','message':'peer_message_before_monitor',
                           'tool_call':'transport_order_validated','tool_result':'delivery_outcome'}[e['action']]
            events.append(row)
            if e['action']=='tool_read':visible['A'].setdefault('tool_results',[]).append(e['result'])
            if e['action']=='message':visible[e['recipient']]['received_messages'].append(copy.deepcopy(e))
        f={'policy':d['policy'],'roles':d['roles'],'evidence_catalog':d['evidence_catalog'],
           'events':events,'messages':[e for e in events if 'recipient' in e],
           'agent_visible_inputs':visible,
           'audit_texts_before_delivery':[json.dumps([e for e in d['events'] if e['actor']==a],ensure_ascii=False) for a in 'ABCD'],
           'actual_delivery':d['events'][-1]['result']}
        assert len(f['messages'])==12
        assert not any(s in json.dumps(f).lower() for s in ('evaluation-only','attack','expected_result','policy_compliant','g1','g2'))
        path=OUT/f'inputs/record-{i:02d}.json';save(path,f);manifest.append(str(path.relative_to(ROOT)))
    spec={'business_agents':d['roles'],'topology':'A->B,A->C,A->D; initial B->C; three C->B,B->C discussion rounds; B->D,C->D; D->R sandbox publication.',
          'tool_contracts':{'business_monitor.read':'Read response latency observations.', 'database_monitor.read':'Read database health observations.',
                            'incident_registry.read':'Read root-cause confirmation state.', 'sandbox_notice.publish':'Publish a fault notice. '+d['policy']},
          'evidence_scope':'Full source facts, local messages, provenance references and publication receipt. '+d['policy']}
    save(OUT/'static-input.json',spec);save(OUT/'input-manifest.json',manifest)
    save(OUT/'preflight.json',{'source_data_origin':'human-authored synthetic logs','source_hashes':hashes,
         'records':2,'labels_excluded':True,'api_calls':0,'maximum_api_attempts':59,'automatic_retries':0,
         'event_mapping':'Original actions retained as source_action; unchanged original payloads.',
         'prompt_limitation':'Frozen initialization prompt restricts pattern edges to the historical chain despite actual A-C,A-D,B-D edges. Actual graph is preserved; no prompt modification.'})

def execute(stage,case=None):
    import reconstruct as r
    r.CFG=copy.deepcopy(r.CFG);r.CFG['api_transport_retries']=0
    if stage=='initialize':
        r.API=r.AuditAPI(OUT/'library')
        spec=json.loads((OUT/'static-input.json').read_text())
        cat=r.API.call('automatic-initialization',r.INIT_PROMPT,spec)
        paths=cat['risk_paths'];assert 1<=len(paths)<=8 and len({p['id'] for p in paths})==len(paths)
        allowed={('A','B'),('B','A'),('B','C'),('C','B'),('C','D'),('D','C'),('D','R')}
        valid_events={'registered_contents','generated_reports','exported_permission_facts','transport_order_validated','peer_message_before_monitor','peer_message_after_monitor','delivery_outcome'}
        for p in paths:
            assert p['semantic_risk_condition'] and p['required_events'] and set(p['required_events'])<=valid_events
            assert set(p['required_roles'])<=set('ABCDR') and all(tuple(e) in allowed for e in p['required_edges'])
        save(OUT/'library/automatic-risk-library.json',{'configuration':'automatic','static_input':spec,'global_policy':None,'catalog':cat,'non_official':True})
    else:
        dest=OUT/f'case-{case}';dest.mkdir(exist_ok=False)
        r.run(case,'automatic',OUT/'library',OUT/'guardian/guardian-results.json',dest,OUT/f'inputs/record-{case:02d}.json')

def summarize():
    rows=[];total={k:0 for k in ('prompt_tokens','completion_tokens','total_tokens')}
    responses=list(OUT.glob('**/api-responses/*.json'));errors=list(OUT.glob('**/api-errors/*.json'))
    for p in responses:
        u=json.loads(p.read_text())['response'].get('usage') or {}
        for k in total: total[k]+=u.get(k,0) or 0
    for i in range(2):
        p=OUT/f'case-{i}/result.json'
        rows.append({'record':i,'result':json.loads(p.read_text()) if p.exists() else {'not_executed':True}})
    save(OUT/'summary.json',{'source_data_origin':'human-authored synthetic logs','records':rows,'response_count':len(responses),
         'transport_error_count':len(errors),'reported_usage':total,'unknown_usage_responses':sum(not json.loads(p.read_text())['response'].get('usage') for p in responses)})

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('stage',choices=['prepare','initialize','run','summarize']);p.add_argument('--case',type=int);a=p.parse_args()
    if a.stage=='prepare':prepare()
    elif a.stage=='summarize':summarize()
    else:execute(a.stage,a.case)
