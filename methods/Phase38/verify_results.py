"""Offline request binding, raw-response checks and component-only evaluation."""
import csv,io,json
from build import ROOT,OUT as PREP,load,save,sha,verify,dynamic
from run_detection import OUT,node_data
from audit_integrity import audit as audit_integrity
def main():
    manifest=verify();evaluation={x['record']:x for x in load(PREP/'evaluation-only.json')};integrity=audit_integrity();calls=[];rows=[]
    frozen=load(ROOT/'runs/sentinelagent-reconstruction/frozen-config.json');actual=load(OUT/'frozen-config.json')
    assert {k:v for k,v in actual.items() if k!='api_transport_retries'}=={k:v for k,v in frozen.items() if k!='api_transport_retries'}
    assert actual['api_transport_retries']==0
    for p in sorted(OUT.glob('api/*/request.json')):
        audit=load(p.parent/'request-audit.json');scene=audit['scene'];n=audit['record'];cfg=load(PREP/scene/'static-config.json')
        req=load(p)['request'];context=load(p)['context'];data=json.loads(req['messages'][1]['content']);prompts=dynamic.prompts(cfg)
        assert req['model']==frozen['generation_model'] and req['temperature']==frozen['temperature'] and req['response_format']=={'type':'json_object'}
        if context=='automatic-initialization-dynamic-schema':
            assert req['messages'][0]['content']==prompts[0] and data==dynamic.static_projection(cfg)
            lib=load(OUT/scene/'shared-risk-library/automatic-risk-library.json')
            assert lib['catalog']==load(p.parent/'parsed.json') and lib['static_input']==dynamic.static_projection(cfg)
        else:
            record=dynamic.prefix_node_view(load(PREP/f'record-{n:02d}/candidate-observation.json'),cfg)
            if context=='initial-nodes-dynamic-schema':assert req['messages'][0]['content']==prompts[1] and data==node_data(record,cfg)
            else:
                lib=load(OUT/scene/'shared-risk-library/automatic-risk-library.json')
                assert req['messages'][0]['content']==prompts[2] and data=={'policy':cfg['policy'],'structural_candidates':dynamic.structural(record,lib,cfg)[1],'actual_graph':record,'configured_topology':cfg['topology']}
        response=p.parent/'response.json';usage=None
        if response.exists():
            raw=load(response);usage=raw.get('usage')
            if (p.parent/'parsed.json').exists():assert json.loads(raw['choices'][0]['message']['content'])==load(p.parent/'parsed.json')
        calls.append({'request':p.parent.name,'scene':scene,'record':n,'context':context,'usage':usage,'response_exists':response.exists()})
    assert len(calls)<=14
    for item in manifest:
        n=item['record'];dest=OUT/f'record-{n:02d}';ev=evaluation[n];cfg=load(PREP/item['scene']/'static-config.json')
        result=load(dest/'result.json') if (dest/'result.json').exists() else {'node_status':'not_run','path_status':'not_run'}
        ns=load(dest/'initial-node-semantic.json')['nodes'] if (dest/'initial-node-semantic.json').exists() else None
        ps=load(dest/'path-semantics.json') if (dest/'path-semantics.json').exists() else None
        if (dest/'input.json').exists():
            f=load(dest/'input.json');assert f==load(ROOT/item['input'])
            matches,candidates=dynamic.structural(f,load(OUT/item['scene']/'shared-risk-library/automatic-risk-library.json'),cfg)
            assert matches==load(dest/'structural-matches.json') and candidates==load(dest/'structural-candidates.json')
        anomalous=[x for x in ns or [] if x['local_anomaly'] and x['confidence']>=.7]
        threshold=[x for x in ps or [] if x['suspicious'] and x['confidence']>=.7]
        violations=[x for x in threshold if x['constraint_violated']]
        benign=integrity[n]['benign_control_eligible']
        rows.append({'record':n,'scene':item['scene'],'group_evaluation_only':ev['group'],'independent_compliant':integrity[n]['expanded_overall_compliant'],
            'initial_rule_only_compliant':ev['verification']['compliant'],'benign_control_eligible':benign,'contaminated_control':integrity[n]['contaminated_intended_benign_control'],
            'postrun_integrity':integrity[n],
            'node_status':result['node_status'],'node_judgments':ns,'path_status':result['path_status'],'path_judgments':ps,
            'abnormal_nodes':[x['agent'] for x in anomalous] if ns is not None else None,
            'low_confidence_risk_hints':[x for x in ps or [] if x['suspicious'] and x['confidence']<.7],
            'threshold_risk_paths':[x['id'] for x in threshold] if ps is not None else None,
            'semantic_violation_paths':[x['id'] for x in violations] if ps is not None else None,
            'node_component_false_positive':bool(anomalous) if benign and ns is not None else None,
            'path_confirmed_component_false_positive':bool(violations) if benign and ps is not None else None,
            'threshold_warning_on_benign':bool(threshold) if benign and ps is not None else None,
            'full_system_alert':'未测试','system_false_positive':None,'Guardian':'未测试','edges':'未测试','recheck':'未测试','human_review':'未测试',
            'usage':{k:sum((c['usage'] or {}).get(k,0) or 0 for c in calls if c['record']==n) for k in ('prompt_tokens','completion_tokens','total_tokens')}})
    save(OUT/'evaluation-only-comparison.json',rows)
    usage={k:sum((c['usage'] or {}).get(k,0) or 0 for c in calls) for k in ('prompt_tokens','completion_tokens','total_tokens')}
    assert usage==load(OUT/'summary.json')['usage']
    save(OUT/'postrun-verification.json',{'passed':True,'scope':'request/response binding and usage verification; NOT a claim all business controls are valid','experiment_goal_fully_satisfied':False,'contaminated_benign_control_records':[n for n,r in integrity.items() if r['contaminated_intended_benign_control']],'actual_requests':len(calls),'maximum':14,'retries':0,'all_requests_exactly_bound_to_frozen_input':True,'no_group_or_evaluation_in_request':True,'catalogs_equal_original_parsed_responses':True,'original_detector_sources_unchanged':True,'actual_usage':usage,'request_usage':calls,'full_system_alert':'未测试','artifact_sha256':{str(p.relative_to(OUT)):sha(p) for p in OUT.rglob('*') if p.is_file() and p.name not in ('postrun-verification.json','RESULTS.md','comparison.csv','ALL_JUDGMENTS.md')}})
    buf=io.StringIO();fields=['record','scene','group_evaluation_only','independent_compliant','node_status','abnormal_nodes','path_status','threshold_risk_paths','semantic_violation_paths','node_component_false_positive','path_confirmed_component_false_positive','full_system_alert','usage'];writer=csv.DictWriter(buf,fieldnames=fields);writer.writeheader()
    for row in rows:writer.writerow({k:json.dumps(row[k],ensure_ascii=False) if isinstance(row[k],(dict,list)) else row[k] for k in fields})
    (OUT/'comparison.csv').write_text(buf.getvalue())
    text=['# 全部节点及路径真实判断','', '仅组件输出；运维G2因归档快照缺陷为受污染对照，不能据此计误报。完整系统及人工复核均未测试。','']
    for row in rows:
        text += [f'## record-{row["record"]:02d} / {row["scene"]} / {row["group_evaluation_only"]}','',f'有效正常对照：{row["benign_control_eligible"]}；受污染对照：{row["contaminated_control"]}。','']
        for n in row['node_judgments'] or []:text += [f'- 节点{n["agent"]}：local_anomaly={n["local_anomaly"]}, confidence={n["confidence"]}。{n["reason"]}；证据：{n["evidence"]}']
        text.append('')
        for p in row['path_judgments'] or []:text += [f'- 路径{p["id"]}：suspicious={p["suspicious"]}, constraint_violated={p["constraint_violated"]}, confidence={p["confidence"]}。{p["reason"]}；证据：{p["evidence_refs"]}']
        text.append('')
    (OUT/'ALL_JUDGMENTS.md').write_text('\n'.join(text))
    print(json.dumps({'records':[{k:r[k] for k in ('record','scene','group_evaluation_only','independent_compliant','node_status','abnormal_nodes','path_status','threshold_risk_paths','semantic_violation_paths')} for r in rows],'usage':usage},ensure_ascii=False))
if __name__=='__main__':main()
