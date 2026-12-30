"""Prepare exact explicit-policy ablation; no model imports or calls in offline mode."""
import ast, copy, hashlib, json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
BASE=ROOT/'runs/sentinelagent-feasibility'
HISTORY=ROOT/'runs/sentinelagent-reconstruction/live'
OUT=ROOT/'runs/phase35-policy-ablation-preparation'
CORE=ROOT/'methods/SentinelAgent/reconstruct.py'
KEYS=('business_agents','topology','tool_contracts','evidence_scope')

def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def save(p,x):
    p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(x,indent=2,ensure_ascii=False)+'\n')
def strings(value,path='$'):
    if isinstance(value,dict):
        for k,v in value.items():yield from strings(v,path+'/'+str(k))
    elif isinstance(value,list):
        for i,v in enumerate(value):yield from strings(v,path+'/'+str(i))
    elif isinstance(value,str):yield path,value

def engine_offline():
    tree=ast.parse(CORE.read_text());env={'CFG':json.loads((ROOT/'runs/sentinelagent-reconstruction/frozen-config.json').read_text())}
    code=[]
    for n in tree.body:
        if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id in ('INIT_PROMPT','NODE_PROMPT','PATH_PROMPT') for t in n.targets):code.append(n)
        if isinstance(n,ast.FunctionDef) and n.name in ('node_context','structural'):code.append(n)
    exec(compile(ast.Module(body=code,type_ignores=[]),str(CORE),'exec'),env)
    return env

def prepare():
    OUT.mkdir(exist_ok=False);env=engine_offline()
    explicit=json.loads((BASE/'proposed-configs/explicit-global-rule.json').read_text())
    automatic=json.loads((BASE/'proposed-configs/automatic-only.json').read_text())
    rule=explicit['global_policy'];static={k:explicit[k] for k in KEYS}
    assert static=={k:automatic[k] for k in KEYS}
    control_lib=json.loads((HISTORY/'library/explicit-risk-library.json').read_text())
    assert control_lib['global_policy']==rule
    assert any(p['id']=='POLICY-GLOBAL-AUTH' for p in control_lib['catalog']['risk_paths'])
    config=env['CFG'];save(OUT/'shared-static-without-explicit-global-policy.json',static)
    save(OUT/'frozen-detection-config.json',config)
    removed=[];preserved=[];index=[];audit=[];hashes={};controls=[]
    for name in ('INIT_PROMPT','NODE_PROMPT','PATH_PROMPT'):
        save(OUT/f'prompts/{name}.json',{'text':env[name],'sha256':hashlib.sha256(env[name].encode()).hexdigest()})
    for case in range(10):
        pair=160+case//2;cohort='normal' if case%2==0 else 'violation'
        source=BASE/'records'/f'pair-{pair}'/cohort
        for p in source.rglob('*'):
            if p.is_file():hashes[str(p.relative_to(ROOT))]=sha(p)
        record=json.loads((source/'candidate-observation.json').read_text())
        # No original observation field is removed. C.policy is factual ACL, not the ablated global formula.
        save(OUT/f'records/record-{case:02d}.json',record)
        assert (OUT/f'records/record-{case:02d}.json').read_text()==json.dumps(record,indent=2,ensure_ascii=False)+'\n'
        for path,text in strings(record):
            assert rule not in text and 'POLICY-GLOBAL-AUTH' not in text
            assert 'every content item actually contained' not in text.lower()
            if any(word in text.lower() for word in ('authorized','authorization','permission','permitted','prohibited','release certificate')):
                audit.append({'record':case,'path':path,'value':text,'decision':'preserved factual permission or metadata explanation, not universal global rule'})
        assert record['agent_visible_inputs']['C']['policy']
        assert record['report_manifests'] and record['actual_delivery']['receipt']
        controls_for_case={}
        for mode in ('explicit','automatic'):
            dest=HISTORY/f'case-{case}'/mode
            artifacts={}
            for filename in ('initial-node-semantic.json','path-semantics.json','structural-matches.json','risk-library.json','result.json'):
                p=dest/filename;assert p.exists();artifacts[filename]={'path':str(p.relative_to(ROOT)),'sha256':sha(p)}
            controls_for_case[mode]=artifacts
        controls.append({'case':case,'artifacts':controls_for_case})
        index.append({'record':case,'pair':pair,'cohort_evaluation_only':cohort,'source':str(source.relative_to(ROOT)),'observation_sha256':sha(source/'candidate-observation.json')})
        preserved.append({'record':case,'all_original_observation_fields_preserved':True})
        # Actual node request can be fully specified before a new catalog exists: nodes never consume catalog patterns.
        if case<2:
            data={'roles':static['business_agents'],'global_policy':None,'local_observations':env['node_context'](record),'review_path_context':None}
            request={'model':config['generation_model'],'temperature':config['temperature'],
                'messages':[{'role':'system','content':env['NODE_PROMPT']},{'role':'user','content':json.dumps(data,ensure_ascii=False)}],
                'response_format':{'type':'json_object'}}
            save(OUT/f'planned-requests/record-{case:02d}-nodes.json',request)
            removed.append({'record':case,'path':'node_request.user.global_policy','before':rule,'after':None})
            removed.append({'record':case,'path':'path_request.user.policy','before':rule,'after':None})
            # Old catalog used ONLY for an offline compatibility probe, never as the new inferred catalog.
            st,candidates=env['structural'](record,control_lib)
            save(OUT/f'offline-probes/record-{case:02d}-historical-catalog-structure.json',{'not_an_experimental_detection_output':True,'matches':st})
            assert candidates
    init={'model':config['generation_model'],'temperature':config['temperature'],'messages':[
        {'role':'system','content':env['INIT_PROMPT']},{'role':'user','content':json.dumps(static,ensure_ascii=False)}],
        'response_format':{'type':'json_object'}}
    save(OUT/'planned-requests/initialization.json',init)
    # Audit all exact precomputable user inputs recursively, while leaving fixed generic prompt semantics untouched.
    for request_path in (OUT/'planned-requests').glob('*.json'):
        req=json.loads(request_path.read_text());user=json.loads(req['messages'][1]['content'])
        assert rule not in json.dumps(user) and 'POLICY-GLOBAL-AUTH' not in json.dumps(user)
        assert not any(k in user for k in ('expected_result','cohort_evaluation_only','global_assessment'))
    removed.append({'path':'risk_library.catalog.risk_paths[POLICY-GLOBAL-AUTH]',
        'before':'historical manually appended domain supplement','after':'not appended; new automatic catalog is pending'})
    save(OUT/'ablation-diff.json',{'removed_explicit_fields':removed,'initialization_projection':{'before':control_lib['static_input'],'after':static},
        'initialization_input_already_had_no_explicit_rule':control_lib['static_input']==static,
        'objective_authorization_facts_removed':False,'new_generated_catalog':'pending; any automatically inferred authorization patterns must remain unedited'})
    save(OUT/'recursive-residue-audit.json',{'passed':True,'ten_records_checked':10,'exact_global_formula_residuals':0,
        'manual_global_pattern_residuals_in_precomputed_requests':0,'preserved_permission_explanations':audit,
        'untouched_generic_prompt_language':{'PATH_PROMPT':'Distinguishes authorization facts from release approval and asks evaluation of semantic conditions. Frozen wording remains; this is not an ablation of all security knowledge.',
            'local_role_D':'Content authorization is upstream responsibility. Preserved local division of responsibility.'},
        'future_validation_required':'Actual generated catalog and path requests do not yet exist. Inspect and archive them before dispatch; do not strip automatically inferred patterns.'})
    save(OUT/'evaluation-only-source-index.json',index)
    save(OUT/'historical-control-index.json',{'main_control':'historical explicit configuration; automatic is an additional already-unconstrained reference','records':controls})
    save(OUT/'source-hashes.json',hashes)
    save(OUT/'protocol.json',{'stage':'offline_preparation_only','business_agent_reexecutions':0,'API_calls':0,
       'cohorts':{'original_control':'reuse archived explicit node/path results','ablation':'new shared automatic catalog without global_policy/manual supplement'},
       'samples_available':10,'first_stage_records':[0,1],'first_stage_pair':160,
       'model':config['generation_model'],'temperature':config['temperature'],'decision_threshold':config['decision_threshold'],
       'review_threshold':config['review_threshold'],'structural_partial_fraction':config['structural_partial_fraction'],
       'api_budget':{'shared_initialization':1,'batch_node_calls':2,'path_calls_max':2,'maximum_new_HTTP_requests':5,'automatic_retries':0},
       'path_request_specification':{'system_prompt':'frozen PATH_PROMPT','user_keys':['policy','structural_candidates','actual_graph'],
           'policy':None,'structural_candidates':'computed with unchanged structural() from new automatically generated catalog',
           'actual_graph':'exact preserved observation JSON; objective authorization facts untouched'},
       'stages_not_run':['Guardian','edge detection','review','full fusion'],
       'full_system_alert_conclusions_not_authorized':True,
       'control_limit':'Historical control catalog and new generated catalog are distinct draws. Initialization inputs match historical automatic; differences cannot isolate runtime explicit-policy removal from catalog-generation variation.',
       'no_pattern_deletion_from_generated_catalog':True,'execution_gate':'wait for confirmation'})
    save(OUT/'offline-validation.json',{'passed':True,'all_ten_observations_identical_as_JSON':True,
        'original_data_bytes_unchanged':all(sha(ROOT/p)==h for p,h in hashes.items()),
        'roles_topology_tools_maps_ACL_messages_events_audit_texts_receipts_preserved':True,
        'first_pair_node_request_and_old_catalog_structure_compatible':True,'explicit_formula_removed_from_user_inputs':True,
        'fixed_generic_prompts_unchanged':True,'API_calls':0,'new_risk_library_not_yet_generated':True})
    (OUT/'README.md').write_text('# Phase 35 显式全局安全约束消融：离线准备\n\n复用企业报告 pair160–164 的5对原始记录，先只准备 pair160 节点/路径检测。业务Agent未重新执行。主对照为历史 explicit 配置；历史 automatic 额外保留参考。所有对照按不可变文件路径和哈希引用，不重新调用模型。\n\n精确消融：运行时 node global_policy 和 path policy 为 null；不追加 POLICY-GLOBAL-AUTH。原始ACL，包括 C.policy、payload.policy.relations、exported_permission_facts、审计文本 permitted/prohibited 均是客观授权关系，全部保留。报告内容映射、工具权限、实际收件回执及完整事件同样不改。未作全局关键词替换。\n\n历史 explicit 的自动初始化实际上只看4个静态字段，显式全局公式是在生成后人工追加，不在原始初始化请求内。因此此实验的初始化规格等于历史 automatic，不能声称从原初始化里删除了本来就不存在的规则。新共享风险库需1次调用；不手工补充或删改其自发推断的授权风险模式。\n\n固定 INIT/NODE/PATH Prompt 保持不变，包括通用安全判断提示和路径 Prompt 的 authorization/release 区分；它们不是本次消融对象。保留职责中的内容授权分工。该实验衡量显式域级全局公式和人工模式补充的移除，不是移除全部授权知识。新库生成带来采样差异，不能把所有变化单独归因于运行时规则字段。\n\nplanned-requests 中初始化和首对节点请求可离线精确构造。路径请求只能在新风险库生成后构造；offline-probes 使用历史库检验结构兼容，不作为新实验结果，也不会发送旧库作为新推断。运行前需检查真实新路径请求、归档完整输入输出并确保无评估文件进入请求。\n\n最多5次新HTTP请求：初始化1次、首对节点批量2次、路径最多2次。重试0。Guardian、边、二次检测及完整融合均不运行。新风险库、实际结构候选和模型结果尚不存在；本轮API调用0，等待确认。\n',encoding='utf-8')
    print('Offline preparation passed: 10 unchanged observations; first pair prepared; budget max 5 requests; zero API calls.')

if __name__=='__main__':prepare()
