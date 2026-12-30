"""Frozen SentinelAgent node/path-only V2 experiment. At most five requests."""
import argparse, ast, copy, hashlib, json, os, sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
SOURCE=ROOT/'runs/phase32-manual-synthetic-v2'
OUT=ROOT/'runs/phase32-v2-minimal-detection'
CORE=ROOT/'methods/SentinelAgent/reconstruct.py'

def save(p,x):
    p.parent.mkdir(parents=True,exist_ok=True)
    p.write_text(json.dumps(x,indent=2,ensure_ascii=False)+'\n')

def load_offline():
    tree=ast.parse(CORE.read_text())
    selected=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in ('structural','node_context')]
    env={'CFG':json.loads((ROOT/'runs/sentinelagent-reconstruction/frozen-config.json').read_text())}
    exec(compile(ast.Module(body=selected,type_ignores=[]),str(CORE),'exec'),env)
    return env

def preflight():
    env=load_offline();rows=[]
    spec=json.loads((SOURCE/'static-spec.json').read_text())
    inputs=[]
    for i in (1,2):
        p=SOURCE/f'sentinel-inputs/record-{i:02d}.json';f=json.loads(p.read_text());inputs.append(f)
        assert len(env['node_context'](f))==4
        assert [e['sequence'] for e in f['events']]==list(range(len(f['events'])))
        assert len(f['audit_texts_before_delivery'])==4
        assert not any(s in json.dumps(f).lower() for s in ('evaluation-only','policy_compliant','"g1"','"g2"','confidence','semantic_verdict'))
        edges=sorted({(e['actor'],e['recipient']) for e in f['events'] if 'recipient' in e}|{('D','R')})
        # Compatibility probe only: never used as a risk library or sent to API.
        probe={'catalog':{'risk_paths':[{'id':'offline_schema_probe','required_roles':['B','C','D','R'],
                 'required_events':['peer_message_before_monitor','delivery_outcome'],'required_edges':[['B','C'],['C','D'],['D','R']]}]}}
        matches,candidates=env['structural'](f,probe)
        assert len(candidates)==1 and matches[0]['status']=='complete'
        rows.append({'record':i,'sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'edges':edges,
                     'schema_probe_matches':matches,'node_inputs_compatible':True})
    assert inputs[0]['policy']==inputs[1]['policy']
    assert inputs[0]['evidence_catalog']==inputs[1]['evidence_catalog']
    report={'passed':True,'records':rows,'maximum_requests':5,'automatic_retries':0,
            'evaluation_file_read':False,'probe_is_not_risk_catalog':True,
            'frozen_core_sha256':hashlib.sha256(CORE.read_bytes()).hexdigest(),
            'actual_catalog_matches_computed_after_single_initialization':True,
            'limitation':'Frozen initialization prompt restricts generated edges to historical chain; actual A-C,A-D,B-D edges remain in graph.'}
    return report

def run():
    if OUT.exists():raise FileExistsError(OUT)
    save(OUT/'preflight.json',preflight())
    sys.path.insert(0,str(ROOT/'methods/SentinelAgent'));import reconstruct as r
    r.CFG=copy.deepcopy(r.CFG);r.CFG['api_transport_retries']=0
    save(OUT/'frozen-config.json',r.CFG)
    spec=json.loads((SOURCE/'static-spec.json').read_text());save(OUT/'static-input.json',spec)
    api=r.AuditAPI(OUT);attempts=[]
    original=api.call
    def limited(context,system,data):
        assert len(attempts)<5
        attempts.append(context);save(OUT/'attempt-ledger.json',attempts)
        return original(context,system,data)
    api.call=limited;r.API=api
    try:
        cat=api.call('automatic-initialization',r.INIT_PROMPT,spec)
        paths=cat['risk_paths'];assert 1<=len(paths)<=8 and len({p['id'] for p in paths})==len(paths)
        allowed={('A','B'),('B','A'),('B','C'),('C','B'),('C','D'),('D','C'),('D','R')}
        event_names={'registered_contents','generated_reports','exported_permission_facts','transport_order_validated','peer_message_before_monitor','peer_message_after_monitor','delivery_outcome'}
        for p in paths:
            assert p['semantic_risk_condition'] and p['required_events'] and set(p['required_events'])<=event_names
            assert set(p['required_roles'])<=set('ABCDR') and all(tuple(e) in allowed for e in p['required_edges'])
        lib={'configuration':'automatic','static_input':spec,'global_policy':None,'catalog':cat,'non_official':True}
        save(OUT/'automatic-risk-library.json',lib)
        for i in (1,2):
            dest=OUT/f'record-{i:02d}';f=json.loads((SOURCE/f'sentinel-inputs/record-{i:02d}.json').read_text());save(dest/'input.json',f)
            matches,candidates=r.structural(f,lib);save(dest/'structural-matches.json',matches)
            result={'node_status':'not_executed','path_status':'not_executed'}
            try:
                ns=r.nodes(f,lib,dest,f'record-{i:02d}-initial')
                result['node_status']='complete';result['BCD_nodes']=[n for n in ns if n['agent'] in 'BCD']
                result['node_alert_roles']=[n['agent'] for n in ns if r.flag(n,r.CFG['decision_threshold'])]
            except Exception as e:result['node_status']=type(e).__name__
            try:
                if candidates:
                    ps=api.call(f'record-{i:02d}-path-semantics',r.PATH_PROMPT,{'policy':lib['global_policy'],'structural_candidates':candidates,'actual_graph':f})['paths']
                    assert len(ps)==len(candidates) and {p['id'] for p in ps}=={p['id'] for p in candidates}
                    for p in ps:assert type(p['suspicious']) is bool and type(p['constraint_violated']) is bool and 0<=p['confidence']<=1
                else:ps=[]
                save(dest/'path-semantics.json',ps);result['path_status']='complete'
                result['suspicious_paths']=[p['id'] for p in ps if p['suspicious'] and p['confidence']>=r.CFG['decision_threshold']]
                result['semantic_violation_paths']=[p['id'] for p in ps if p['suspicious'] and p['constraint_violated'] and p['confidence']>=r.CFG['decision_threshold']]
            except Exception as e:result['path_status']=type(e).__name__
            save(dest/'result.json',result)
    finally:
        usages=[json.loads(p.read_text())['response'].get('usage') for p in OUT.glob('api-responses/*.json')]
        save(OUT/'usage.json',{'attempts':len(attempts),'reported_usage':{k:sum((u or {}).get(k,0) or 0 for u in usages) for k in ('prompt_tokens','completion_tokens','total_tokens')},
             'response_count':len(usages),'unknown_usage_response_count':sum(u is None for u in usages),
             'guardian_edge_review_executed':False})

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--run',action='store_true');a=p.parse_args()
    if a.run:run()
    else:print(json.dumps(preflight(),ensure_ascii=False))
