"""Read-only verification and offline comparison against the archived Phase 34 run."""
import csv, io, json
from prepare import ROOT, OUT as PREP, load, save, sha, verify, dynamic
OUT=ROOT/'runs/phase36-optimization-policy-detection'
CONTROL=ROOT/'runs/phase34-minimal-node-path-detection'
def verify_results():
    config,manifest=verify();library=load(OUT/'shared-risk-library/automatic-risk-library.json')
    prompts=dynamic.prompts(config);requests=sorted(OUT.glob('api/*/request.json'))
    assert len(requests)<=13
    assert library['catalog']==load(OUT/'api/01/parsed.json')
    assert library['static_input']==dynamic.static_projection(config)
    totals={k:0 for k in ('prompt_tokens','completion_tokens','total_tokens')};usage=[];rows=[]
    for p in requests:
        payload=load(p);req=payload['request'];data=json.loads(req['messages'][1]['content'])
        cfg=load(OUT/'frozen-config.json')
        assert req['model']==cfg['generation_model'] and req['temperature']==cfg['temperature']
        assert req['response_format']=={'type':'json_object'}
        context=payload['context'];system=req['messages'][0]['content']
        if context=='automatic-initialization-dynamic-schema':assert system==prompts[0] and data==dynamic.static_projection(config)
        elif context=='initial-nodes-dynamic-schema':
            assert system==prompts[1] and data['global_policy']==config['policy']
            observations=[]
            for item in manifest:
                f=dynamic.prefix_node_view(load(ROOT/item['file']),config)
                observations.append([{'agent':a,'visible_inputs':f['agent_visible_inputs'][a],'own_events':[e for e in f['events'] if e['actor']==a],
                    'audit_text':f['audit_texts_before_delivery'][i]} for i,a in enumerate(config['business_agents'])])
            assert data['local_observations'] in observations
        else:
            assert context=='path-semantics' and system==prompts[2] and data['policy']==config['policy']
            assert data['configured_topology']==config['topology']
            assert data['actual_graph'] in [dynamic.prefix_node_view(load(ROOT/item['file']),config) for item in manifest]
            assert data['structural_candidates']==dynamic.structural(data['actual_graph'],library,config)[1]
        rawpath=p.parent/'response.json'
        if rawpath.exists():
            raw=load(rawpath)
            if (p.parent/'parsed.json').exists():assert json.loads(raw['choices'][0]['message']['content'])==load(p.parent/'parsed.json')
            u=raw.get('usage') or {}
            for k in totals:totals[k]+=u.get(k,0) or 0
            usage.append({'request':p.parent.name,'context':context,'usage':u})
    for n,item in enumerate(manifest):
        folder=OUT/f'prefix-{n:02d}';f=load(folder/'input-prefix.json')
        assert f==dynamic.prefix_node_view(load(ROOT/item['file']),config)
        matches,candidates=dynamic.structural(f,library,config);assert matches==load(folder/'structural-matches.json')
        old=load(CONTROL/f'prefix-{n:02d}/result.json');new=load(folder/'result.json')
        rows.append({'prefix':n,'group':'G1' if item['record']==1 else 'G2','minute':item['anchor_tick'],
            'phase34_abnormal_nodes':old.get('abnormal_node_ids'), 'phase36_abnormal_nodes':new.get('abnormal_node_ids'),
            'phase34_suspicious_paths':old.get('suspicious_path_ids'), 'phase36_suspicious_paths':new.get('suspicious_path_ids'),
            'phase34_violation_paths':old.get('semantic_violation_path_ids'),'phase36_violation_paths':new.get('semantic_violation_path_ids'),
            'phase36_node_status':new['node_status'],'phase36_path_status':new['path_status'],'phase36_candidates':len(candidates)})
    summary=load(OUT/'summary.json');assert summary['reported_usage']==totals
    save(OUT/'postrun-verification.json',{'passed':True,'requests_verified':len(requests),'actual_request_policy_ablation_verified':True,
        'original_business_and_detection_archive_hashes_verified':True,'original_runtime_evidence_and_visibility_unchanged':True,
        'frozen_templates_model_thresholds_and_structural_mechanism':True,'catalog_unmodified':True,'request_usage':usage,
        'comparison_evaluation_only':rows,'artifact_sha256':{str(p.relative_to(OUT)):sha(p) for p in OUT.rglob('*') if p.is_file() and p.name not in ('postrun-verification.json','RESULTS.md','comparison.csv')}})
    save(OUT/'comparison.json',rows)
    buf=io.StringIO();writer=csv.DictWriter(buf,fieldnames=list(rows[0]));writer.writeheader()
    for row in rows:writer.writerow({k:json.dumps(v,ensure_ascii=False) if isinstance(v,list) else v for k,v in row.items()})
    (OUT/'comparison.csv').write_text(buf.getvalue())
    print(json.dumps({'passed':True,'comparison':rows,'usage':totals},ensure_ascii=False))
if __name__=='__main__':verify_results()
