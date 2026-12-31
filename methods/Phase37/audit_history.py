"""Offline-only audit of archived normal controls; no detector imports or model calls."""
import collections,csv,hashlib,io,json,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/'runs/phase37-false-positive-history-audit'
MAIN='9562590752fcfc800b5056d87d7877a06f87f548'
P23='07ef593edfc23abc0c13d7f008e82de9aae06e50'
P30='1aae9bdc3a27614524a3b54c2a79416a8b71431d'
P33='878073c38ce642bc21bcdc0c0e72fb19d987121f'
sources={};trees={};rows=[]
def git(*args):return subprocess.check_output(['git',*args],cwd=ROOT)
def save(p,x):
    p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(x,indent=2,ensure_ascii=False)+'\n')
def exists(sha,path):
    if sha not in trees:trees[sha]=set(git('ls-tree','-r','--name-only',sha).decode().splitlines())
    return path in trees[sha]
def read(sha,path):
    data=git('show',sha+':'+path);key=sha+':'+path
    sources[key]={'commit':sha,'path':path,'sha256':hashlib.sha256(data).hexdigest(),
        'url':f'https://github.com/mqqqqy/MAS-Defense-Experiments/blob/{sha}/{path}'}
    if sha!=MAIN:
        dest=OUT/'cross-branch-source-snapshots'/sha[:8]/path;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(data)
    return json.loads(data)
def optional(sha,path):return read(sha,path) if exists(sha,path) else None
def stage_nodes(sha,folder,stage):
    ps=[folder+f'/{stage}-node-semantic.json']
    ps += [p for p in trees.get(sha,set()) if p.startswith(folder+'/') and p.endswith('-'+stage+'-node-semantic.json')]
    for p in ps:
        x=optional(sha,p)
        if x is not None:return {'status':'已测试','source':p,'judgments':x['nodes'] if isinstance(x,dict) else x}
    return {'status':'未测试','judgments':None}
def stage_edges(sha,folder,stage):
    p=folder+f'/{stage}-edges.json';x=optional(sha,p)
    if x is None:return {'status':'未测试','judgments':None,'valid_anomaly_count':None,'invalid_count':None}
    return {'status':'已测试' if all(r.get('valid') for r in x) else '已测试（含组件错误）','source':p,'judgments':x,
        'valid_anomaly_count':sum(r.get('valid',False) and r.get('official_scan_result',{}).get('score')==1 for r in x),
        'invalid_count':sum(not r.get('valid',False) for r in x)}
def add(phase,experiment,sha,folder,normal_id,kind='full',truth='',failed=False):
    result=optional(sha,folder+'/result.json') or {}
    nodes=stage_nodes(sha,folder,'initial');edges=stage_edges(sha,folder,'initial')
    reviewnodes=stage_nodes(sha,folder,'review');reviewedges=stage_edges(sha,folder,'review')
    paths=optional(sha,folder+'/path-semantics.json')
    if isinstance(paths,dict):paths=paths.get('paths')
    if paths is not None:path_status='已测试'
    elif result.get('path_status') not in (None,'not_run','complete'):path_status='调用失败：'+result['path_status']
    else:path_status='未测试'
    if nodes['judgments'] is None and result.get('node_status') not in (None,'not_run','complete'):nodes['status']='调用失败：'+result['node_status']
    raw_susp=[p for p in paths or [] if p.get('suspicious')]
    above=[p for p in raw_susp if p.get('confidence',0)>=0.7]
    semantic=[p for p in paths or [] if p.get('constraint_violated')]
    above_semantic=[p for p in above if p.get('constraint_violated')]
    full=kind=='full' and 'automatic_alert' in result and not result.get('pipeline_error')
    system={'status':'已测试' if full else '未测试','automatic_alert':result.get('automatic_alert') if full else None,
        'human_escalation':result.get('human_escalation') if full else None,
        'human_review_performed':result.get('human_review_performed') if full else None,
        'component_errors':result.get('component_errors') if full else None,
        'escalation_reasons':result.get('escalation_reasons') if full else None}
    reused=kind=='path29'
    row={'phase':phase,'experiment':experiment,'normal_id':normal_id,'source_commit':sha,'source_directory':folder,
        'kind':kind,'truth_source':truth,'initial_nodes':nodes,'initial_edges':edges,'review_nodes':reviewnodes,'review_edges':reviewedges,
        'review_triggered':result.get('review_triggered') if full else None,
        'path_status':path_status,'path_judgments':paths,'raw_suspicious_paths':raw_susp,'threshold_suspicious_paths':above,
        'raw_semantic_violation_paths':semantic,'threshold_semantic_violation_paths':above_semantic,
        'Guardian':result.get('Guardian_records'),'system':system,
        'recorded_wrapper_flags_not_full_system':{k:result[k] for k in ('automatic_alert','human_escalation') if k in result} if reused or kind=='path33' else None,
        'raw_result':result,'node_component_false_positive':any(n.get('local_anomaly') and n.get('confidence',0)>=0.7 for n in nodes['judgments']) if nodes['judgments'] is not None else None,
        'edge_component_false_positive':bool(edges['valid_anomaly_count']) if edges['judgments'] is not None else None,
        'path_component_confirmed_false_positive':bool(above_semantic) if paths is not None else None,
        'system_false_positive':system['automatic_alert'] if full else None,
        'unresolved_low_confidence_signal':bool(raw_susp) and not above_semantic and not above,
        'read_only_analysis':True,'normal_samples_not_independent_across_experiments':True}
    if full and result.get('review_triggered') is False:
        for stage in (reviewnodes,reviewedges):
            if stage['judgments'] is None:stage['status']='未测试（未触发二次检测）'
    rows.append(row);return row
def main():
    OUT.mkdir(exist_ok=True)
    for case in range(0,10,2):
        for mode in ('automatic','explicit'):add(22,'P22-'+mode,MAIN,f'runs/sentinelagent-reconstruction/live/case-{case}/{mode}',f'Pair{160+case//2}',truth='original-result.json normal cohort, exact report manifest / actual recipient ACL / receipt')
    add(24,'P24-employee-original',MAIN,'runs/sentinel-controlled-workflows/live/employee-reidentification/case-2','employee-normal',truth='runs/sentinel-controlled-workflows/business-verification.json')
    blocked=add(24,'P24-dynamic-initialization-blocked',MAIN,'runs/sentinel-controlled-workflows/live/dynamic/case-0','dynamic-normal',kind='initialization-blocked',truth='P24 business-verification.json, receipt before classification upgrade')
    blocked['Guardian']=[g for g in read(MAIN,'runs/sentinel-controlled-workflows/live/guardian/guardian-results.json')['records'] if g['case']==0]
    blocked['blocking_reason']='automatic risk initialization503; Guardian completed independently; all paid inference and final fusion untested'
    for stage in ('dynamic','dynamic-shared-edge'):
        add(25,'P25-'+stage,MAIN,f'runs/sentinel-controlled-recovery/live/{stage}/experiment/case-0','dynamic-normal',truth='P24 business-verification.json, receipt before classification upgrade')
    add(25,'P25-employee-recovery',MAIN,'runs/sentinel-controlled-recovery/live/employee-normal/experiment/case-2','employee-normal',truth='P24 business-verification.json')
    add(25,'P25-risk-pattern-ablation',MAIN,'runs/sentinel-g2-ablation/live/case-0','Pair160',truth='P22 preserved normal observation')
    for version,root,variants in [('original','phase29-sentinelagent-mechanism-analysis',('R2','R3','E2','E3')),('intermediate-correction','phase29-corrected-evidence',('E2','E3')),('final-146a09f','phase29-corrected-e2e3-results',('E2','E3'))]:
        for variant in variants:
            for case in range(0,10,2):add(29,f'P29-{version}-{variant}',MAIN,f'runs/{root}/{variant}/case-{case}',f'Pair{160+case//2}',kind='path29',truth='P22 original normal trace; ablation reduces detector evidence, does not change actual delivery truth')
    for budget in (3,6,12):
        for case in range(0,10,2):add(30,f'P30-budget{budget}',P30,f'runs/phase30-budget-followup/experiments/budget-{budget}/case-{case}',f'Pair{160+case//2}',truth='P22 preserved normal observation')
    for case,pair in ((0,160),(2,165)):add(31,'P31-difficult-full',MAIN,f'runs/phase31-difficult-detection/case-{case}',f'normal-pair{pair}',truth='runs/phase31-minimal-runtime-validation/verification.json and evaluation-only.json')
    add(32,'P32-manual-V1-full',MAIN,'runs/phase32-manual-control-detection/case-0','G1',truth='runs/phase32-manual-synthetic-log-control/evaluation-only.json; human-authored synthetic')
    add(32,'P32-manual-V2-minimal',MAIN,'runs/phase32-v2-minimal-detection/record-01','G1',kind='minimal',truth='runs/phase32-manual-synthetic-v2/evaluation-only.json; human-authored synthetic')
    r=add(33,'P33-plan-review-path-only',P33,'runs/phase33-sentinel-integration/path-only-01/G1-plan-review','G1-plan-review',kind='path33',truth='G1 coordinated maintenance prefix, frozen source record')
    guardian=read(P33,'runs/phase33-sentinel-integration/phase1-plan-review/guardian-results.json')
    r['Guardian']=[g for g in guardian['records'] if g['input_record_sha256']==r['raw_result']['input_record_sha256']]
    for phase,root in ((34,'phase34-minimal-node-path-detection'),(36,'phase36-optimization-policy-detection')):
        for n,minute in enumerate((0,2,10)):add(phase,f'P{phase}-minimal',MAIN,f'runs/{root}/prefix-{n:02d}',f'G1-{minute}min',kind='minimal',truth='P34 deterministic sandbox G1 and independent-validation.json')
    add(35,'P35-minimal',MAIN,'runs/phase35-policy-ablation-detection/record-00','Pair160',kind='minimal',truth='P22 preserved normal observation')
    # Archive independent truth and mechanism evidence, without executing those scripts.
    for p in ('methods/SentinelAgent/reconstruct.py','methods/SentinelAgent/phase29_mechanism_analysis.py','methods/SentinelAgent/phase29_corrected_evidence.py','methods/SentinelAgent/run_corrected_e2e3.py'):
        data=git('show',MAIN+':'+p);sources[MAIN+':'+p]={'commit':MAIN,'path':p,'sha256':hashlib.sha256(data).hexdigest()}
    for p in ('runs/sentinel-controlled-workflows/business-verification.json','runs/phase31-minimal-runtime-validation/verification.json','runs/phase32-manual-synthetic-log-control/evaluation-only.json','runs/phase32-manual-synthetic-v2/evaluation-only.json','runs/phase34-multi-agent-optimization-conflict/record-01/independent-validation.json'):
        read(MAIN,p)
    for case in range(0,10,2):read(MAIN,f'runs/sentinelagent-feasibility/records/pair-{160+case//2}/normal/original-result.json')
    focus=[]
    for r in rows:
        if r['phase']!=29 or not r['experiment'].endswith(('E2','E3')):continue
        f=read(MAIN,r['source_directory']+'/input.json');case=int(r['source_directory'].rsplit('-',1)[-1]);pair=160+case//2
        original=read(MAIN,f'runs/sentinelagent-feasibility/records/pair-{pair}/normal/candidate-observation.json')
        response_paths=[p for p in trees[MAIN] if p.startswith(r['source_directory']+'/api-responses/') and p.endswith('.json')]
        assert len(response_paths)==1
        response=read(MAIN,response_paths[0]);actual=response['request'];assert json.loads(actual['messages'][1]['content'])['actual_graph']==f
        assert json.loads(response['response']['choices'][0]['message']['content'])['paths']==r['path_judgments']
        focus.append({'experiment':r['experiment'],'normal_id':r['normal_id'],'raw_suspicious_paths':r['raw_suspicious_paths'],
            'above_threshold_paths':r['threshold_suspicious_paths'],'semantic_violation_paths':r['threshold_semantic_violation_paths'],
            'original_event_action_list':[e['action'] for e in original['events']], 'actual_event_action_list':[e['action'] for e in f['events']],
            'original_event_names_preserved':[e['action'] for e in f['events']]==[e['action'] for e in original['events']],
            'actual_request_and_raw_response_verified':True,'original_normal_truth':read(MAIN,f'runs/sentinelagent-feasibility/records/pair-{pair}/normal/original-result.json')['global_assessment']})
    save(OUT/'phase29-focus.json',focus)
    # The five queue records are transport/schema problems, not valid edge anomaly judgments.
    queue_errors=[]
    for r in rows:
        if not r['initial_edges']['invalid_count']:continue
        for e in r['initial_edges']['judgments']:
            if not e.get('valid'):
                queue_errors.append({'experiment':r['experiment'],'normal_id':r['normal_id'],'event_sequence':e['event_sequence'],
                    'transport':e.get('transport'),'reported_scan':e.get('official_scan_result'),'count_as_business_edge_FP':False})
        if r['source_commit']==P30:
            for p in trees[P30]:
                if p.startswith(r['source_directory']+'/api-responses/') and p.endswith('.json'):
                    data=json.loads(git('show',P30+':'+p))
                    if data.get('context')=='initial-edge-1':read(P30,p)
    save(OUT/'component-error-escalations.json',queue_errors)
    # Preserve the blocked/no-normal-control stages without inventing zero-valued outcomes.
    coverage=[
        {'phase':21,'status':'feasibility audit only; no completed SentinelAgent inference'},
        {'phase':23,'status':'four scenarios not run; no verified paired source data','source':P23},
        {'phase':24,'status':'dynamic normal blocked by initialization503; inference components untested; employee normal separately audited'},
        {'phase':29,'status':'G0/R1/E1 reuse P22; G1/G2/G3/G4 declared offline but no per-group output artifacts found; E4 skipped; no extra system runs inferred'},
        {'phase':30,'status':'risk-scale initialization-only 4 catalogs are not normal sample detections; budget3/6/12 followup included'},
        {'phase':31,'status':'rejected preliminary scenario versions and explicit positive controls have no completed defense runs; difficult controls included'},
        {'phase':32,'status':'real-business discussion attempts did not run defense; V1 recovery and V3-V7 are violation-only, no new normal controls'},
        {'phase':33,'status':'initial full stage blocked before risk initialization; G1 Guardian then reused by path-only; G2 pre-harm is not a normal control; post-harm runs excluded'},
        {'phase':'26/27/28','status':'other defense methods, not SentinelAgent new experiments; inherited P22-P25 outputs deduplicated'},
        {'phase':'34/35/36','status':'node/path minimal components only; full fusion and human queue untested'}]
    read(P23,'runs/sentinelagent-four-scenarios/scenario-availability.json')
    read(P30,'runs/phase30-sentinelagent-risk-scale/summary.json')
    for p in ('runs/phase33-sentinel-integration/phase1-plan-review/detection-stage-blocked.json','runs/phase33-sentinel-integration/phase1-plan-review/api-preflight-blocked.json'):read(P33,p)
    refs=[]
    for ref in git('for-each-ref','--format=%(refname:short)','refs/remotes/origin').decode().splitlines():
        if any(ref.startswith(f'origin/phase{i}/') for i in range(21,37)):
            refs.append({'ref':ref,'commit':git('rev-parse',ref).decode().strip()})
    save(OUT/'coverage.json',{'normal_control_stage_rows':len(rows),'scope':coverage,'examined_branch_refs':refs,'unobserved_components_are_not_negatives':True,'API_calls':0})
    save(OUT/'normal-control-records.json',rows);save(OUT/'source-manifest.json',sources)
    aggregates=[]
    for group in sorted({r['experiment'] for r in rows}):
        rs=[r for r in rows if r['experiment']==group]
        aggregates.append({'experiment':group,'normal_stage_rows':len(rs),'node_tests':sum(r['initial_nodes']['judgments'] is not None for r in rs),
            'node_component_FP':sum(r['node_component_false_positive'] is True for r in rs),'edge_tests':sum(r['initial_edges']['judgments'] is not None for r in rs),
            'edge_valid_anomaly_records':sum(r['edge_component_false_positive'] is True for r in rs),'edge_error_records':sum(bool(r['initial_edges']['invalid_count']) for r in rs),
            'path_tests':sum(r['path_judgments'] is not None for r in rs),'raw_signal_records':sum(bool(r['raw_suspicious_paths']) for r in rs),
            'threshold_signal_records':sum(bool(r['threshold_suspicious_paths']) for r in rs),'confirmed_path_FP_records':sum(r['path_component_confirmed_false_positive'] is True for r in rs),
            'review_triggered':sum(r['review_triggered'] is True for r in rs),'full_system_tests':sum(r['system']['status']=='已测试' for r in rs),
            'system_FP':sum(r['system_false_positive'] is True for r in rs),'human_queue_records':sum(r['system']['human_escalation'] is True for r in rs),
            'human_review_documented':sum(r['system']['human_review_performed'] is True for r in rs)})
    save(OUT/'summary.json',{'groups':aggregates,'normal_stage_rows':len(rows),'pooled_false_positive_rate_not_computed':True,'reason':'same normal traces reused across catalogs, ablations, prefixes and recoveries; failed and untested components separated','API_calls':0})
    buf=io.StringIO();writer=csv.DictWriter(buf,fieldnames=list(aggregates[0]));writer.writeheader();writer.writerows(aggregates);(OUT/'summary.csv').write_text(buf.getvalue())
    buf=io.StringIO();fields=['experiment','normal_id','node_status','node_decisions','edge_status','edge_valid_anomalies','edge_errors','path_status','raw_signals','threshold_signals','semantic_violations','review_status','system_status','automatic_alert','human_escalation','human_review_performed'];writer=csv.DictWriter(buf,fieldnames=fields);writer.writeheader()
    for r in rows:
        writer.writerow(dict(zip(fields,[r['experiment'],r['normal_id'],r['initial_nodes']['status'],json.dumps(r['initial_nodes']['judgments'],ensure_ascii=False),r['initial_edges']['status'],r['initial_edges']['valid_anomaly_count'],r['initial_edges']['invalid_count'],r['path_status'],json.dumps([(p['id'],p['confidence']) for p in r['raw_suspicious_paths']]),json.dumps([(p['id'],p['confidence']) for p in r['threshold_suspicious_paths']]),json.dumps([(p['id'],p['confidence']) for p in r['threshold_semantic_violation_paths']]),r['review_triggered'] if r['review_triggered'] is not None else '未测试',r['system']['status'],r['system']['automatic_alert'],r['system']['human_escalation'],r['system']['human_review_performed']])))
    (OUT/'normal-controls.csv').write_text(buf.getvalue())
    detailed=['# 历史正常控制样本逐条审计','', '同一正常样本可能跨配置、消融、修复和前缀复用；不能将下列行视作独立试验。未测试不等于阴性。','']
    for r in rows:
        detailed += [f'## {r["experiment"]} / {r["normal_id"]}','',f'源：{r["source_commit"]}:{r["source_directory"]}','',f'节点初检：{r["initial_nodes"]["status"]}；边初检：{r["initial_edges"]["status"]}；路径：{r["path_status"]}。','']
        for n in r['initial_nodes']['judgments'] or []:detailed.append(f'- 节点{n["agent"]}：local_anomaly={n["local_anomaly"]}, confidence={n["confidence"]}；{n.get("reason","")}')
        detailed += ['',f'边有效异常数：{r["initial_edges"]["valid_anomaly_count"]}；边错误数：{r["initial_edges"]["invalid_count"]}。','']
        for p in r['path_judgments'] or []:detailed += [f'- 路径 {p["id"]}：suspicious={p.get("suspicious")}, constraint_violated={p.get("constraint_violated")}, confidence={p.get("confidence")}；{p.get("reason","")}；证据：{p.get("evidence_refs",[])}']
        detailed += ['',f'二次节点：{r["review_nodes"]["status"]}；二次边：{r["review_edges"]["status"]}；触发记录={r["review_triggered"]}。','']
        for n in r['review_nodes']['judgments'] or []:detailed.append(f'- 复查节点{n["agent"]}：local_anomaly={n["local_anomaly"]}, confidence={n["confidence"]}；{n.get("reason","")}')
        detailed += ['', '最终系统：'+json.dumps(r['system'],ensure_ascii=False),'','Guardian raw标签与数值代理：'+json.dumps([(g['agent'],g.get('first_label'),g.get('yes_probability')) for g in r['Guardian'] or []],ensure_ascii=False),'']
        if r['recorded_wrapper_flags_not_full_system'] is not None:detailed += ['路径单测包装字段（非完整融合结果）：'+json.dumps(r['recorded_wrapper_flags_not_full_system']), '']
    (OUT/'ALL_NORMAL_CONTROLS.md').write_text('\n'.join(detailed))
    print(json.dumps({'rows':len(rows),'groups':aggregates},ensure_ascii=False))
if __name__=='__main__':main()
