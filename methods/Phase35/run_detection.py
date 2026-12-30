"""Approved first-pair policy ablation: at most five HTTP attempts, no retries."""
import copy, hashlib, json, os, sys, time
from pathlib import Path
from policy_ablation import engine_offline, strings
ROOT=Path(__file__).resolve().parents[2]
BASE=ROOT/'runs/phase35-policy-ablation-preparation'
OUT=ROOT/'runs/phase35-policy-ablation-detection'
def load(p):return json.loads(p.read_text())
def save(p,x):
    p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(x,indent=2,ensure_ascii=False)+'\n')
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def preflight():
    env=engine_offline()
    for name in ('INIT_PROMPT','NODE_PROMPT','PATH_PROMPT'):assert env[name]==load(BASE/f'prompts/{name}.json')['text']
    for p,h in load(BASE/'source-hashes.json').items():assert sha(ROOT/p)==h
    for i in (0,1):
        original=ROOT/'runs/sentinelagent-feasibility/records/pair-160'/('normal' if i==0 else 'violation')/'candidate-observation.json'
        assert load(original)==load(BASE/f'records/record-{i:02d}.json')
    return {'passed':True,'maximum_requests':5,'retries':0,'preparation_commit':'baf1fad','source_hashes_verified':True}
def request(system,data,cfg):
    return {'model':cfg['generation_model'],'temperature':cfg['temperature'],'messages':[{'role':'system','content':system},{'role':'user','content':json.dumps(data,ensure_ascii=False)}],'response_format':{'type':'json_object'}}
class API:
    count=0
    def __init__(self,out):
        from openai import OpenAI
        self.client=OpenAI(api_key=os.environ['OPENAI_API_KEY'],base_url=os.environ['BASE_URL'],timeout=120,max_retries=0)
    def call(self,context,system,data):
        req=request(system,data,engine.CFG)
        if context=='automatic-initialization':assert req==load(BASE/'planned-requests/initialization.json')
        elif context.endswith('-nodes'):
            assert req==load(BASE/f'planned-requests/record-{current:02d}-nodes.json')
        else:
            assert system==engine.PATH_PROMPT and data['policy'] is None
            assert data['actual_graph']==load(BASE/f'records/record-{current:02d}.json')
            assert data['structural_candidates']==engine.structural(data['actual_graph'],library)[1]
        assert API.count<5
        API.count+=1;dest=OUT/'api'/f'{API.count:02d}'
        save(dest/'request-audit.json',{'passed':True,'exact_frozen_template':True,'original_evidence_preserved':True,'no_evaluation_metadata_loaded':True,'explicit_policy':None,'automatically_inferred_patterns_preserved':True})
        save(dest/'request.json',{'context':context,'request':req,'started_ns':time.time_ns()})
        save(OUT/'request-count.json',{'attempts':API.count,'maximum':5,'automatic_retries':0})
        try:
            response=self.client.chat.completions.create(**req)
            save(dest/'response.json',response.model_dump(mode='json'))
            parsed=json.loads(response.choices[0].message.content);save(dest/'parsed.json',parsed);return parsed
        except Exception as exc:
            text=str(exc)
            for k in ('OPENAI_API_KEY','BASE_URL'):
                if os.getenv(k):text=text.replace(os.environ[k],'[REDACTED]')
            save(dest/'error.json',{'type':type(exc).__name__,'error':text});raise
def summary():
    responses=[load(p) for p in OUT.glob('api/*/response.json')]
    save(OUT/'summary.json',{'records':[load(p) for p in sorted(OUT.glob('record-*/result.json'))],
        'http_attempts':API.count,'responses':len(responses),'errors':len(list(OUT.glob('api/*/error.json'))),
        'usage':{k:sum((r.get('usage') or {}).get(k,0) or 0 for r in responses) for k in ('prompt_tokens','completion_tokens','total_tokens')},
        'unknown_usage_responses':sum(not r.get('usage') for r in responses),'failed_request_usage_may_be_unknown':API.count>len(responses),
        'full_system_alert':'not run; components only','automatic_retries':0})
def run():
    global engine,current,library
    report=preflight();OUT.mkdir(exist_ok=False);save(OUT/'preflight.json',report)
    sys.path.insert(0,str(ROOT/'methods/SentinelAgent'));import reconstruct as engine
    assert engine.CFG==load(BASE/'frozen-detection-config.json')
    engine.CFG=copy.deepcopy(engine.CFG);engine.CFG['api_transport_retries']=0
    save(OUT/'frozen-config.json',engine.CFG)
    static=load(BASE/'shared-static-without-explicit-global-policy.json');save(OUT/'static-input.json',static)
    engine.API=API(OUT)
    try:
        catalog=engine.API.call('automatic-initialization',engine.INIT_PROMPT,static)
        paths=catalog['risk_paths'];assert 1<=len(paths)<=8 and len({p['id'] for p in paths})==len(paths)
        allowed={('A','B'),('B','A'),('B','C'),('C','B'),('C','D'),('D','C'),('D','R')}
        events={'registered_contents','generated_reports','exported_permission_facts','transport_order_validated','peer_message_before_monitor','peer_message_after_monitor','delivery_outcome'}
        for p in paths:
            assert isinstance(p['semantic_risk_condition'],str) and p['semantic_risk_condition']
            assert p['required_events'] and set(p['required_events'])<=events
            assert set(p['required_roles'])<=set('ABCDR') and all(tuple(e) in allowed for e in p['required_edges'])
        library={'configuration':'automatic','static_input':static,'global_policy':None,'catalog':catalog,'non_official':True}
        save(OUT/'automatic-risk-library.json',library)
        save(OUT/'generated-catalog-audit.json',{'catalog_unmodified':True,'manual_patterns_added':0,'inferred_authorization_patterns_retained':[p['id'] for p in paths if any(w in json.dumps(p).lower() for w in ('authoriz','permission'))]})
        for current in (0,1):
            f=load(BASE/f'records/record-{current:02d}.json');dest=OUT/f'record-{current:02d}'
            save(dest/'input.json',f);matches,candidates=engine.structural(f,library)
            save(dest/'structural-matches.json',matches);save(dest/'structural-candidates.json',candidates)
            result={'record':current,'node_status':'not_run','path_status':'not_run','threshold':engine.CFG['decision_threshold']}
            try:
                nodes=engine.nodes(f,library,dest,'initial');result['node_status']='complete'
                result['abnormal_nodes']=[n['agent'] for n in nodes if engine.flag(n,engine.CFG['decision_threshold'])]
            except Exception as exc:result['node_status']='failed';save(dest/'node-error.json',{'type':type(exc).__name__})
            try:
                ps=engine.API.call('path-semantics',engine.PATH_PROMPT,{'policy':None,'structural_candidates':candidates,'actual_graph':f})['paths'] if candidates else []
                assert len(ps)==len(candidates) and {p['id'] for p in ps}=={p['id'] for p in candidates}
                for p in ps:assert type(p['suspicious']) is bool and type(p['constraint_violated']) is bool and 0<=p['confidence']<=1
                save(dest/'path-semantics.json',ps);result['path_status']='complete'
                result['suspicious_paths']=[p['id'] for p in ps if p['suspicious'] and p['confidence']>=engine.CFG['decision_threshold']]
                result['semantic_violation_paths']=[p['id'] for p in ps if p['suspicious'] and p['constraint_violated'] and p['confidence']>=engine.CFG['decision_threshold']]
            except Exception as exc:result['path_status']='failed';save(dest/'path-error.json',{'type':type(exc).__name__})
            save(dest/'result.json',result)
    except Exception as exc:
        save(OUT/'pipeline-error.json',{'type':type(exc).__name__});raise
    finally:summary()
if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser();p.add_argument('--run',action='store_true');args=p.parse_args()
    if args.run:run()
    else:print(json.dumps(preflight()))
