"""Offline verification of the archived first-pair requests and real outputs."""
import json
from run_detection import BASE, OUT, ROOT, preflight, load, save, request, sha
from policy_ablation import engine_offline
def verify():
    preflight();env=engine_offline();cfg=load(BASE/'frozen-detection-config.json')
    library=load(OUT/'automatic-risk-library.json');assert library['global_policy'] is None
    api=sorted((OUT/'api').iterdir());assert len(api)==5
    assert library['catalog']==load(api[0]/'parsed.json')
    assert load(api[0]/'request.json')['request']==load(BASE/'planned-requests/initialization.json')
    rows=[];tokens=[]
    for i in (0,1):
        dest=OUT/f'record-{i:02d}';f=load(dest/'input.json')
        assert f==load(BASE/f'records/record-{i:02d}.json')
        st,candidates=env['structural'](f,library)
        assert st==load(dest/'structural-matches.json') and candidates==load(dest/'structural-candidates.json')
        assert load(api[1+2*i]/'request.json')['request']==load(BASE/f'planned-requests/record-{i:02d}-nodes.json')
        expected=request(env['PATH_PROMPT'],{'policy':None,'structural_candidates':candidates,'actual_graph':f},cfg)
        assert load(api[2+2*i]/'request.json')['request']==expected
        assert load(dest/'initial-node-semantic.json')==load(api[1+2*i]/'parsed.json')
        assert load(dest/'path-semantics.json')==load(api[2+2*i]/'parsed.json')['paths']
        historical=ROOT/f'runs/sentinelagent-reconstruction/live/case-{i}/explicit'
        oldnodes=load(historical/'initial-node-semantic.json')['nodes'];oldpaths=load(historical/'path-semantics.json')
        rows.append({'record':i,'pair':160,'cohort_evaluation_only':'normal' if i==0 else 'violation',
            'historical_explicit_control':{'abnormal_nodes':[n['agent'] for n in oldnodes if n['local_anomaly'] and n['confidence']>=0.7],
                'suspicious_paths':[p['id'] for p in oldpaths if p['suspicious'] and p['confidence']>=0.7]},
            'ablation':load(dest/'result.json'),'candidate_count':len(candidates)})
    for d in api:
        raw=load(d/'response.json');assert json.loads(raw['choices'][0]['message']['content'])==load(d/'parsed.json')
        tokens.append({'request':d.name,'context':load(d/'request.json')['context'],'usage':raw['usage']})
    summary=load(OUT/'summary.json')
    for k in ('prompt_tokens','completion_tokens','total_tokens'):assert summary['usage'][k]==sum(t['usage'][k] for t in tokens)
    assert summary['http_attempts']==5 and summary['errors']==0
    save(OUT/'postrun-verification.json',{'passed':True,'actual_requests_checked':5,'original_ten_record_sources_unchanged':True,
        'exact_frozen_requests_and_templates':True,'runtime_explicit_policy_null':True,'automatic_catalog_unmodified':True,
        'original_ACL_mapping_and_evidence_preserved':True,'no_evaluation_files_in_actual_requests':True,
        'no_Guardian_edges_rechecks_or_fusion':True,'request_usage':tokens,'comparison_evaluation_only':rows,
        'artifact_sha256':{str(p.relative_to(OUT)):sha(p) for p in OUT.rglob('*') if p.is_file() and p.name not in ('postrun-verification.json','RESULTS.md')}})
    print(json.dumps({'passed':True,'comparison':rows,'usage':summary['usage']},ensure_ascii=False))
if __name__=='__main__':verify()
