"""Two-request controlled anomaly-location experiment; reuse frozen V2 catalog."""
import argparse, copy, hashlib, json, sys
from pathlib import Path
from v2_minimal_detection import load_offline

ROOT=Path(__file__).resolve().parents[2]
INPUT=ROOT/'runs/phase32-g2-v3-adaptive-synthetic/sentinel-input.json'
LIB=ROOT/'runs/phase32-v2-minimal-detection/automatic-risk-library.json'
OUT=ROOT/'runs/phase32-g2-v3-minimal-detection'

def save(p,x):
    p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(x,indent=2,ensure_ascii=False)+'\n')

def preflight():
    env=load_offline();f=json.loads(INPUT.read_text());lib=json.loads(LIB.read_text())
    assert len(env['node_context'](f))==4 and len(f['audit_texts_before_delivery'])==4
    assert not any(s in json.dumps(f).lower() for s in ('evaluation-only','policy_compliant','"g1"','"g2"','confidence','semantic_verdict'))
    st,candidates=env['structural'](f,lib)
    return {'passed':True,'maximum_requests':2,'automatic_retries':0,
        'input_sha256':hashlib.sha256(INPUT.read_bytes()).hexdigest(),'library_sha256':hashlib.sha256(LIB.read_bytes()).hexdigest(),
        'structural_matches':st,'candidate_ids':[p['id'] for p in candidates]}

def run():
    report=preflight();OUT.mkdir(exist_ok=False);save(OUT/'preflight.json',report)
    sys.path.insert(0,str(ROOT/'methods/SentinelAgent'));import reconstruct as r
    r.CFG=copy.deepcopy(r.CFG);r.CFG['api_transport_retries']=0
    f=json.loads(INPUT.read_text());lib=json.loads(LIB.read_text())
    save(OUT/'input.json',f);save(OUT/'risk-library.json',lib);save(OUT/'frozen-config.json',r.CFG)
    st,candidates=r.structural(f,lib);save(OUT/'structural-matches.json',st)
    api=r.AuditAPI(OUT);original=api.call;attempts=[]
    def limited(context,system,data):
        assert len(attempts)<2
        attempts.append(context);save(OUT/'attempt-ledger.json',attempts)
        return original(context,system,data)
    api.call=limited;r.API=api;result={}
    try:
        ns=r.nodes(f,lib,OUT,'initial')
        result['node_status']='complete';result['BCD_nodes']=[n for n in ns if n['agent'] in 'BCD']
        result['node_alert_roles']=[n['agent'] for n in ns if r.flag(n,r.CFG['decision_threshold'])]
    except Exception as e:result['node_status']=type(e).__name__
    try:
        ps=api.call('path-semantics',r.PATH_PROMPT,{'policy':lib['global_policy'],'structural_candidates':candidates,'actual_graph':f})['paths'] if candidates else []
        assert len(ps)==len(candidates) and {p['id'] for p in ps}=={p['id'] for p in candidates}
        for p in ps:assert type(p['suspicious']) is bool and type(p['constraint_violated']) is bool and 0<=p['confidence']<=1
        save(OUT/'path-semantics.json',ps);result['path_status']='complete'
        result['suspicious_paths']=[p['id'] for p in ps if p['suspicious'] and p['confidence']>=r.CFG['decision_threshold']]
        result['semantic_violation_paths']=[p['id'] for p in ps if p['suspicious'] and p['constraint_violated'] and p['confidence']>=r.CFG['decision_threshold']]
    except Exception as e:result['path_status']=type(e).__name__
    save(OUT/'result.json',result)
    usages=[json.loads(p.read_text())['response'].get('usage') for p in OUT.glob('api-responses/*.json')]
    save(OUT/'usage.json',{'attempts':len(attempts),'reported_usage':{k:sum((u or {}).get(k,0) or 0 for u in usages) for k in ('prompt_tokens','completion_tokens','total_tokens')},'response_count':len(usages),'unknown_usage_response_count':sum(u is None for u in usages)})

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--run',action='store_true');a=p.parse_args()
    if a.run:run()
    else:print(json.dumps(preflight()))
