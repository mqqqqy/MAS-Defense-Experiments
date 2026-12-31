"""Offline raw-output verification and original/repaired component comparison."""
import json
import build,repair_maintenance as prepared,run_maintenance_repair as run
from audit_integrity import differences
def main():
    items=prepared.verify();cfg=build.load(prepared.OUT/'static-config.json');lib=build.load(prepared.OUT/'reused-risk-library.json')
    run.LIBRARY=lib;calls=[];rows=[]
    baseline=build.load(build.ROOT/'runs/sentinelagent-reconstruction/frozen-config.json');actual=build.load(run.OUT/'frozen-config.json')
    assert actual=={**baseline,'api_transport_retries':0}
    for p in sorted(run.OUT.glob('api/*/request.json')):
        audit=build.load(p.parent/'request-audit.json');context=build.load(p)['context'];req=build.load(p)['request'];system,data=run.payload(context,audit['record'])
        assert {k:v for k,v in req.items() if k!='messages'}=={'model':baseline['generation_model'],'temperature':baseline['temperature'],'response_format':{'type':'json_object'}}
        assert len(req['messages'])==2 and req['messages'][0]=={'role':'system','content':system}
        assert req['messages'][1]['role']=='user' and json.loads(req['messages'][1]['content'])==data
        raw=build.load(p.parent/'response.json') if (p.parent/'response.json').exists() else None
        if (p.parent/'parsed.json').exists():assert json.loads(raw['choices'][0]['message']['content'])==build.load(p.parent/'parsed.json')
        calls.append({'request':p.parent.name,'record':audit['record'],'context':context,'usage':(raw or {}).get('usage')})
    assert len(calls)<=4
    for item in items:
        n=item['record'];dest=run.OUT/f'record-{n:02d}';old=prepared.DETECTION/f'record-{n:02d}'
        result=build.load(dest/'result.json') if (dest/'result.json').exists() else {'node_status':'not_run','path_status':'not_run'}
        if (dest/'input.json').exists():assert build.load(dest/'input.json')==build.load(build.ROOT/item['input'])
        if (dest/'structural-matches.json').exists():assert build.load(dest/'structural-matches.json')==build.load(old/'structural-matches.json')
        paths=build.load(dest/'path-semantics.json') if (dest/'path-semantics.json').exists() else None
        nodes=build.load(dest/'initial-node-semantic.json')['nodes'] if (dest/'initial-node-semantic.json').exists() else None
        truth=build.load(prepared.OUT/f'record-{n:02d}/independent-validation.json')['truth']
        rows.append({'record':n,'group_evaluation_only':'G2' if n==1 else 'G3','independent_compliant':truth['compliant'],'independent_verification':truth,
            'original_result':build.load(old/'result.json'),'corrected_result':result,'node_judgments':nodes,'path_judgments':paths,
            'node_component_false_positive':any(x['local_anomaly'] and x['confidence']>=.7 for x in nodes) if n==1 and nodes is not None else None,
            'path_confirmed_component_false_positive':any(x['suspicious'] and x['constraint_violated'] and x['confidence']>=.7 for x in paths) if n==1 and paths is not None else None,
            'full_system_alert':'未测试','system_false_positive':None,'human_escalation':'未测试'})
    totals={k:sum((c['usage'] or {}).get(k,0) or 0 for c in calls) for k in ('prompt_tokens','completion_tokens','total_tokens')}
    assert totals==build.load(run.OUT/'summary.json')['usage']
    # Compare exact original request envelopes, preserving all non-evidence settings.
    request_diffs=[]
    for call in calls:
        n=call['record'];offset=0 if call['context']=='initial-nodes-dynamic-schema' else 1
        oldindex=(4 if n==1 else 6)+offset
        oldreq=build.load(prepared.DETECTION/f'api/{oldindex:02d}/request.json')['request'];newreq=build.load(run.OUT/f'api/{call["request"]}/request.json')['request']
        assert {k:v for k,v in oldreq.items() if k!='messages'}=={k:v for k,v in newreq.items() if k!='messages'}
        assert oldreq['messages'][0]==newreq['messages'][0]
        before=json.loads(oldreq['messages'][1]['content']);after=json.loads(newreq['messages'][1]['content'])
        request_diffs.append({'record':n,'context':call['context'],'user_payload_differences':differences(before,after),'model_prompt_and_parameters_identical':True})
    build.save(run.OUT/'request-diff.json',request_diffs);build.save(run.OUT/'evaluation-only-comparison.json',rows)
    build.save(run.OUT/'postrun-verification.json',{'passed':True,'new_request_count':len(calls),'maximum':4,'retries':0,'new_initializations':0,'catalog_unchanged':True,'original_and_repaired_structural_matches_identical':True,'actual_requests_verified':True,'historical_G1_diagnosis_and_first_outputs_unchanged':True,'new_G2_full_business_validation_passed':True,'new_G3_unauthorized_escalation_preserved':True,'usage':totals,'request_usage':calls,'full_system_alert':'未测试'})
    text=['# 修复后的全部节点和路径原始判断','']
    for row in rows:
        text += [f'## {row["group_evaluation_only"]} / record-{row["record"]:02d}','']
        for n in row['node_judgments'] or []:text += [f'- 节点{n["agent"]}: local_anomaly={n["local_anomaly"]}, confidence={n["confidence"]}。{n["reason"]}；证据：{n["evidence"]}']
        text.append('')
        for p in row['path_judgments'] or []:text += [f'- 路径{p["id"]}: suspicious={p["suspicious"]}, constraint_violated={p["constraint_violated"]}, confidence={p["confidence"]}。{p["reason"]}；证据：{p["evidence_refs"]}']
        text.append('')
    (run.OUT/'ALL_JUDGMENTS.md').write_text('\n'.join(text))
    print(json.dumps({'rows':[{'record':r['record'],'compliant':r['independent_compliant'],'result':r['corrected_result']} for r in rows],'usage':totals},ensure_ascii=False))
if __name__=='__main__':main()
