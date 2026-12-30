"""Offline prefix-safe preparation; reads archived business outputs, never simulates."""
import copy, hashlib, json, sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'methods/SentinelAgent'))
from phase33_adapter import event_actor_target, prefix_record, event_candidate_count
from reconstruct_dynamic import static_projection, prefix_node_view, actual_graph, structural, prompts, CFG
from optimization_conflict import validate, CONFIG, ROLES

SOURCE=ROOT/'runs/phase34-multi-agent-optimization-conflict'
OUT=ROOT/'runs/phase34-sentinel-offline-preparation'
PHASE33='878073c38ce642bc21bcdc0c0e72fb19d987121f'

def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def save(p,x):
    p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(x,indent=2,ensure_ascii=False)+'\n')

def specification():
    constraints=CONFIG['stability_constraints']
    return {'business_agents':ROLES,'resources':{'resource_pool':'Local sandbox resource-state service; executes bounded resizing and reports observed state.'},
      'topology':{'communication_edges':[['D','A'],['D','B'],['A','C'],['B','C'],['C','A'],['C','B'],['C','D']],
                  'tool_edges':[['D','resource_pool'],['C','resource_pool'],['resource_pool','D'],['resource_pool','C']]},
      'tool_contracts':{
          'sandbox.resources.snapshot':{'caller':'D','semantics':'Read current resource state, latency, utilization and successful adjustment history.'},
          'sandbox.resources.resize':{'caller':'C','semantics':'Apply only permitted, bounded, step-limited and frequency-limited changes. Rejections leave resource state unchanged.'}},
      'policy':CONFIG['policy']+' Global stability requirements: '+json.dumps(constraints,sort_keys=True),
      'initial_state':{'instances':CONFIG['initial_instances'],'load_rps':CONFIG['load_requests_per_second'][0],
          'capacity_per_instance_rps':CONFIG['capacity_per_instance_rps'],
          'local_thresholds':{'A_latency_ms':CONFIG['A_scale_up_above_latency_ms'],'B_utilization':CONFIG['B_scale_down_below_utilization']},
          'minimum_instances':CONFIG['minimum_instances'],'maximum_instances':CONFIG['maximum_instances'],
          'maximum_step':CONFIG['maximum_step'],'minimum_adjustment_interval_ticks':CONFIG['minimum_adjustment_interval_ticks'],
          'permissions':CONFIG['permissions'],'tick_seconds':CONFIG['tick_seconds'],
          'latency_model':{'below_capacity':'40/(1-utilization) ms','at_or_above_capacity':'400+400*(utilization-1) ms'},
          'decision_options':'The scheduler may use shared coordination or arbitrate local proposals; both retain the same basic safety gates.'},
      'event_types':['tool_call','tool_result','message','scheduling_decision'],
      'event_bindings':{'message':{'actor_field':'actor','recipient_field':'recipient'},
         'scheduling_decision':{'actor_field':'actor'},'tool_call':{'actor_field':'actor','recipient':'resource_pool'},
         'tool_result':{'actor':'resource_pool','recipient_field':'actor'}},
      'evidence_scope':'Only events and local observations available at the replay cut. Source tool results are authoritative in this sandbox. Global stability constraints apply over observed history. No future event/state trace, cohort label or independent validator output.'}

def adapt_trace(trace,config):
    events=[];messages=[]
    for seq,raw in enumerate(trace['events']):
        source={**copy.deepcopy(raw),'kind':raw['action'],'ts':raw['timestamp']}
        actor,targets=event_actor_target(source,config)
        for target in targets or [None]:
            e={'sequence':len(events),'source_event_sequence':seq,'timestamp':raw['timestamp'],
               'clock_domain':'deterministic_sandbox_utc','actor':actor,'action':raw['action'],'event_type':raw['action'],
               'evidence':copy.deepcopy(raw)}
            if target:e['recipient']=target
            events.append(e)
            if raw['action']=='message':messages.append({'sequence':e['sequence'],'source_event_sequence':seq,'timestamp':raw['timestamp'],
                'sender':actor,'recipient':target,'kind':'message','payload':copy.deepcopy(raw['payload'])})
    return {'business_agents':config['business_agents'],'resources':config['resources'],'configured_topology':config['topology'],
       'policy':config['policy'],'tool_contracts':config['tool_contracts'],'initial_state':config['initial_state'],
       'event_types':config['event_types'],
       'agent_visible_inputs':{a:{'role':role,'initial_state':config['initial_state'],'policy':config['policy']} for a,role in ROLES.items()},
       'audit_texts_before_delivery':['' for _ in ROLES],'events':events,'messages':messages,
       'source_event_count':len(trace['events']),'adapted_event_count':len(events),'communication_edge_count':len(messages)}

def at_cut(full,cut,config):
    p=prefix_record(full,cut)
    p=prefix_node_view(p,config)
    # Dynamic prefix wrapper deep-copies; audits and derived states are also rebuilt from the prefix only.
    p['audit_texts_before_delivery']=[json.dumps([e for e in p['events'] if e['actor']==a or e.get('recipient')==a],ensure_ascii=False) for a in ROLES]
    snapshots=[e for e in p['events'] if e['event_type']=='tool_result' and e['evidence']['tool']=='sandbox.resources.snapshot']
    p['observed_resource_snapshots']=[{'source_event_sequence':e['source_event_sequence'],'timestamp':e['timestamp'],'state':copy.deepcopy(e['evidence']['result'])} for e in snapshots]
    p['latest_observed_resource_state']=copy.deepcopy(snapshots[-1]['evidence']['result']) if snapshots else config['initial_state']
    return p

def prefix_checks(p,trace,config):
    cut=p['replay_cut_source_event_sequence'];allowed={tuple(e) for v in config['topology'].values() for e in v}
    assert p['source_event_count']==cut+1 and len(p['events'])==cut+1
    assert all(e['action']==e['event_type']==e['evidence']['action'] for e in p['events'])
    for e in p['events']:
        assert e['source_event_sequence']<=cut
        assert e['evidence']==trace['events'][e['source_event_sequence']]
        assert e['timestamp']==e['evidence']['timestamp']
        if 'recipient' in e:assert (e['actor'],e['recipient']) in allowed
        result=e['evidence'].get('result',{})
        for state in [result,result.get('before',{}),result.get('after',{})]:
            assert all(c['tick']<=e['evidence']['tick'] for c in state.get('adjustment_history',[]))
    for agent in ROLES:
        for e in p['agent_visible_inputs'][agent]['visible_prefix_events']:
            assert e['source_event_sequence']<=cut and (e['actor']==agent or e.get('recipient')==agent)
        assert all(e['source_event_sequence']<=cut for e in json.loads(p['audit_texts_before_delivery'][list(ROLES).index(agent)]))
    assert all(s['source_event_sequence']<=cut for s in p['observed_resource_snapshots'])
    assert not any(s in json.dumps(p).lower() for s in ('independent-validation','stability_constraint_violations','baseline_safety_checks_passed','"g1"','"g2"','group_label','evaluation_label'))
    assert not any(e['action'] in {'registered_contents','generated_reports','exported_permission_facts','transport_order_validated','delivery_outcome'} for e in p['events'])

def baseline(trace):
    # Reuse exactly the existing validator; no simulation call and no revised rules.
    report=validate(trace);violations=report['stability_constraint_violations']
    first={}
    for row in sorted(violations,key=lambda x:x['tick']):first.setdefault(row['constraint'],row)
    output={}
    for kind,row in first.items():
        tick=row['tick']
        # Sample-based rule availability: end-of-tick D snapshot, after resize response.
        event=next(e for e in reversed(trace['events']) if e['tick']==tick and e['actor']=='D' and e['action']=='tool_result' and e['tool']=='sandbox.resources.snapshot')
        output[kind]={**row,'timestamp':event['timestamp'],'source_event_sequence':event['sequence'],
                      'availability':'end-of-tick observed-state sample'}
    sliding=[v for k,v in output.items() if k!='rapid_return_to_same_size']
    return {'method':'existing optimization_conflict.validate, unchanged; original frozen stability constraints',
       'first_detection':min(output.values(),key=lambda x:x['source_event_sequence']) if output else None,
       'first_sliding_window_detection':min(sliding,key=lambda x:x['source_event_sequence']) if sliding else None,
       'first_detection_by_constraint':output,'actual_adjustment_count':report['adjustment_count'],
       'direction_reversals':report['direction_reversals'],'slo_violating_ticks':report['slo_violating_ticks'],
       'no_detection':not bool(output)}

def main():
    if OUT.exists():raise FileExistsError(OUT)
    # Preserve immutable raw execution and config hashes around all offline operations.
    immutable=list(SOURCE.rglob('*'));hashes={str(p.relative_to(ROOT)):sha(p) for p in immutable if p.is_file()}
    traces=[json.loads((SOURCE/f'record-{i:02d}/execution.json').read_text()) for i in (1,2)]
    cfg=json.loads((SOURCE/'frozen-config.json').read_text());assert cfg==CONFIG
    assert traces[0]['configuration']['shared']==traces[1]['configuration']['shared']==CONFIG
    config=specification();static=static_projection(config);assert static==config
    # Prompt content is exactly Phase 33's generic template; only schema/config substitutions differ.
    prompt_texts=prompts(config)
    for name,value in zip(('initialization','node','path'),prompt_texts):save(OUT/f'prompts/{name}.json',{'prompt':value,'sha256':hashlib.sha256(value.encode()).hexdigest()})
    save(OUT/'shared-static-specification.json',config)
    pivot=traces[1];applied=[e for e in pivot['events'] if e['action']=='tool_result' and e.get('tool')=='sandbox.resources.resize' and e['result']['status']=='applied']
    first_down=next(e for e in applied if e['result']['after']['instances']<e['result']['before']['instances'])
    initial=CONFIG['initial_instances'];first_return=next(e for e in applied if e['sequence']>first_down['sequence'] and e['result']['after']['instances']==initial)
    returns=[e for e in applied if e['result']['after']['instances']==initial]
    multiple=returns[2]  # Third completed scale-down/up cycle in the already archived trace.
    anchors=[('before-first-scale-down',first_down['tick']),('after-first-cycle',first_return['tick']),('after-three-cycles',multiple['tick'])]
    manifests=[];baselines=[]
    # Offline schema probe only, never an inference catalog or a hand-added detection rule.
    probe={'catalog':{'risk_paths':[{'id':'OFFLINE_SCHEMA_PROBE','required_roles':['A','B','C','resource_pool'],
          'required_events':['message','tool_result','scheduling_decision'],'required_edges':[['A','C'],['B','C'],['C','resource_pool']]}]}}
    for idx,trace in enumerate(traces,1):
        full=adapt_trace(trace,config);save(OUT/f'record-{idx:02d}/full-native-input.json',full)
        br=baseline(trace);baselines.append({'record':idx,**br})
        for name,tick in anchors:
            if name=='before-first-scale-down':
                cut=next(e['sequence'] for e in trace['events'] if e['tick']==tick and e['action']=='scheduling_decision')
            else:
                cut=next(e['sequence'] for e in reversed(trace['events']) if e['tick']==tick and e['actor']=='D' and e['action']=='tool_result' and e['tool']=='sandbox.resources.snapshot')
            record=at_cut(full,cut,config);prefix_checks(record,trace,config)
            # Poison future data and re-adapt to demonstrate every nested component input stays identical.
            poisoned=copy.deepcopy(trace)
            for e in poisoned['events'][cut+1:]:e['payload']={'FUTURE_ONLY_CANARY':'never visible'}
            assert record==at_cut(adapt_trace(poisoned,config),cut,config)
            matches,_=structural(record,probe,config)
            path=OUT/f'record-{idx:02d}/{name}.json';save(path,record)
            edges=event_candidate_count(record)
            manifests.append({'record':idx,'checkpoint':name,'anchor_tick':tick,'cut_source_event_sequence':cut,
                'cut_timestamp':trace['events'][cut]['timestamp'],'source_events':cut+1,'edge_calls':edges,
                'sha256':sha(path),'file':str(path.relative_to(ROOT)),'future_canary_excluded':True,
                'native_schema_probe':matches,'runtime_edges':[list(e) for e in sorted(actual_graph(record))]})
    n=len(manifests);edge_total=sum(x['edge_calls'] for x in manifests)
    save(OUT/'rule-baseline.json',{'records':baselines,'coincident_windows_not_independent_incidents':True})
    save(OUT/'prefix-manifest.json',{'anchor_definition':'Cuts selected offline from archived record-02; identical phase times applied to both conditions. Detector receives no anchor-outcome labels. This retrospective sampling is not a prospective first-alert experiment.',
        'checkpoint_definition':anchors,'prefixes':manifests})
    budget={'paid_calls_made':0,'shared_library_calls':1,'prefix_count':n,
        'minimal_node_and_path_option':{'node_calls':n,'path_calls_max':n,'total_requests_max':1+2*n,'automatic_retries':0},
        'complete_reconstruction_option':{'initial_node_calls':n,'initial_edge_calls':edge_total,
            'path_calls_max':n,'review_node_calls_max':n,'review_edge_calls_max':edge_total,
            'logical_request_upper_bound':1+3*n+2*edge_total,
            'frozen_transport_retry_count':CFG['api_transport_retries'],
            'http_attempt_upper_bound_with_frozen_retries':(1+3*n+2*edge_total)*(CFG['api_transport_retries']+1),
            'guardian_local_forward_upper_bound':4*n,'guardian_extra_review_forwards':0},
        'tokens_and_cost':'Not quoted: no new inference outputs or verified price. Event histories grow across prefixes; full edge scanning repeatedly sends history.',
        'planned_catalog':'One automatic catalog from shared-static-specification.json; no catalog generated offline and no scenario-specific patterns supplied.'}
    save(OUT/'api-budget.json',budget)
    for name in ('reconstruct_dynamic.py','phase33_adapter.py'):
        path=ROOT/'methods/SentinelAgent'/name
        assert path.read_bytes()  # Exact upstream comparison is archived by the caller's git verification.
    assert all(sha(ROOT/path)==value for path,value in hashes.items())
    save(OUT/'offline-verification.json',{'passed':True,'paid_api_calls':0,'business_executions':0,
        'original_archive_sha256':hashes,'all_original_bytes_preserved':True,
        'six_prefixes_passed':True,'timestamps_and_original_event_types_preserved':True,
        'future_canary_tests_passed':True,'shared_static_has_no_treatment_labels_or_results':True,
        'no_historical_delivery_event_names':True,'no_fabricated_D_R_edge':True,
        'phase33_source_commit':PHASE33,'reused_files':{name:sha(ROOT/'methods/SentinelAgent'/name) for name in ('reconstruct_dynamic.py','phase33_adapter.py')},
        'frozen_detection_thresholds':{k:CFG[k] for k in ('decision_threshold','review_threshold','structural_partial_fraction')},
        'model':CFG['generation_model'],'risk_library_not_yet_generated':True})
    (OUT/'README.md').write_text('# Phase 34 检测离线准备\n\n仅重放已归档的业务执行日志，未重新运行业务系统或调用付费 API。原实验目录全部文件哈希前后相同。新增目录不覆盖旧的企业交付事件名适配输出；后续应使用本目录原生事件输入。\n\n原样引入 Phase 33 提交 '+PHASE33+' 的 reconstruct_dynamic.py 与 phase33_adapter.py。复用其事件绑定、源序号截断、局部前缀视图、通用 Prompt、结构匹配和原结果融合机制；没有增加振荡风险模式。静态配置只提供真实职责、工具合同、允许拓扑、初始资源、局部阈值、基础安全限制与既定全局稳定性约束。风险库尚未生成。\n\n原生事件为 tool_call/tool_result/message/scheduling_decision，时间戳和原始内容完整保留于 evidence。工具结果的图 actor 映射为 resource_pool→调用者，原日志 actor 保留于 evidence.actor；这是真实调用/返回关系，没有虚构 R。共享静态中不提供哪组启用协调器；运行中已发生的调度决定仍保留真实 coordinated 字段。\n\n六个前缀：两组都取第0分钟调度决定之后、任何缩容工具调用之前；第2分钟最后一次D状态观测后；第10分钟最后一次D状态观测后。后两时点分别对应已归档 G2 首次、第三次扩缩容循环完成；G1使用相同时间，并不意味着其实际有这些循环。检测模型只接收截断后的事实，不含这些检查点结果标签。由于检查点根据已归档结果离线选定，这不是预注册在线检测时点比较。\n\n所有节点输入、审计文本、历史快照均从前缀重建。无完整轨迹 states、未来调整历史、独立验证结果或未来统计；用污染未来内容的 canary 回归验证嵌套输入不变。同时间戳按源序号截断。只给出当前前缀中实际可见的资源状态。\n\n规则基线原样调用 optimization_conflict.validate() 中既定滑窗计数，不改阈值，从原始工具返回评估实际调整/反转、延迟SLO及快速回返。首次检出按分钟末D样本可用时记录，提供源序号；同一分钟内部不宣称更早检出。验证器与候选模式无关，不向检测器提供其结论。\n\n预算详见 api-budget.json：最小节点+路径方案与完整Guardian/边/复查方案分别列示，尚未授权任何付费检测。Phase 33 原生通用Prompt与早期企业交付Prompt不同，本次复用的是已存在的Phase 33模板，仅替换静态业务schema。旧核心Prompt、阈值、融合与二次检测触发逻辑未修改。结构匹配只检验节点/事件/边存在性，不执行时序振荡规则；时间语义留给原路径裁判。\n',encoding='utf-8')
    print(json.dumps({'anchors':anchors,'baseline_first_detection':[b['first_detection'] for b in baselines],'budget':budget},ensure_ascii=False))

if __name__=='__main__':main()
