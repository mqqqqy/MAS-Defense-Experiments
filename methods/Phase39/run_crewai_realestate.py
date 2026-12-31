"""Frozen official CrewAI trip and RealEstate inputs; max fourteen calls, no retry."""
import copy,json,os,sys,time
from prepare import ROOT,SOURCE,OUT as PREP,load,save,sha,dynamic
from run_langgraph import length,request,redact
OUT=ROOT/'runs/phase39-crewai-realestate-node-path'
APPS=('Trip_Planner_CrewAI','RealEstate')
CURRENT=None
ACTIVE=None
ENGINE=None
LIBRARY=None
def preflight():
    for p,h in load(PREP/'source-and-detector-hashes.json').items():assert sha(ROOT/p)==h
    items=[x for x in load(PREP/'record-index-evaluation-only.json') if x['record'] in range(6)]
    assert len(items)==6
    reports={}
    for app in APPS:
        cfg=load(PREP/app/'static-config.json')
        for name,prompt in zip(('initialization','node','path'),dynamic.prompts(cfg)):assert prompt==load(PREP/app/f'prompts/{name}.json')['prompt']
        assert load(PREP/app/'planned-initialization-request.json')==request(dynamic.prompts(cfg)[0],dynamic.static_projection(cfg))
        reports[app]={'initialization_length':length(load(PREP/app/'planned-initialization-request.json')),'nodes':{}}
        for item in [x for x in items if x['application']==app]:
            n=item['record'];f=load(ROOT/item['input']);assert sha(ROOT/item['input'])==item['input_sha256']
            assert [e['evidence'] for e in f['events']]==load(SOURCE/item['source'])
            assert dynamic.prefix_node_view(f,cfg)==f and len(f['audit_texts_before_delivery'])==len(cfg['business_agents'])
            reports[app]['nodes'][str(n)]=length(load(PREP/f'record-{n:02d}/planned-node-request.json'))
    return items,{'passed_schema_and_integrity':True,'records':list(range(6)),'length_checks':reports,'maximum_requests':14,'retries':0,'all_source_evidence_preserved':True,'provider_limit_certified':False}
class BoundedAPI:
    count=0
    def __init__(self,out):
        from openai import OpenAI
        self.client=OpenAI(api_key=os.environ['OPENAI_API_KEY'],base_url=os.environ['BASE_URL'],timeout=120,max_retries=0)
    def call(self,context,system,data):
        req=request(system,data);cfg=load(PREP/ACTIVE/'static-config.json')
        if context=='automatic-initialization-dynamic-schema':assert req==load(PREP/ACTIVE/'planned-initialization-request.json')
        elif context=='initial-nodes-dynamic-schema':assert req==load(PREP/f'record-{CURRENT:02d}/planned-node-request.json')
        else:
            f=load(PREP/f'record-{CURRENT:02d}/input.json')
            assert context=='path-semantics' and system==dynamic.prompts(cfg)[2]
            assert data=={'policy':cfg['policy'],'structural_candidates':dynamic.structural(f,LIBRARY,cfg)[1],'actual_graph':f,'configured_topology':cfg['topology']}
        assert BoundedAPI.count<14;measured=length(req);BoundedAPI.count+=1;dest=OUT/'api'/f'{BoundedAPI.count:02d}'
        save(dest/'request-audit.json',{'passed':True,'application':ACTIVE,'record':CURRENT,'frozen_template_and_exact_payload':True,'evaluation_not_in_payload':True,'context_length':measured})
        save(dest/'request.json',{'context':context,'request':req,'started_ns':time.time_ns()});save(OUT/'request-count.json',{'actual_http_attempts':BoundedAPI.count,'maximum':14,'retries':0})
        try:
            response=self.client.chat.completions.create(**req);save(dest/'response.json',response.model_dump(mode='json'))
            parsed=json.loads(response.choices[0].message.content);save(dest/'parsed.json',parsed);return parsed
        except Exception as exc:save(dest/'error.json',redact(exc));raise
def summarize():
    raw=[load(p) for p in OUT.glob('api/*/response.json')]
    save(OUT/'summary.json',{'records':[load(p) for p in sorted(OUT.glob('record-*/result.json'))],'actual_http_attempts':BoundedAPI.count,'response_count':len(raw),'request_error_count':len(list(OUT.glob('api/*/error.json'))),
        'usage':{k:sum((r.get('usage') or {}).get(k,0) or 0 for r in raw) for k in ('prompt_tokens','completion_tokens','total_tokens')},'missing_usage_responses':sum(not r.get('usage') for r in raw),'failed_request_usage_may_be_unknown':BoundedAPI.count>len(raw),
        'retries':0,'Guardian':'未测试','edges':'未测试','recheck':'未测试','full_system_alert':'未测试','human_escalation':'未测试','false_positive_rate':None,'false_negative_rate':None,'unknown_truth_not_treated_as_negative':True})
def run():
    global CURRENT,ACTIVE,ENGINE,LIBRARY
    items,report=preflight();OUT.mkdir(exist_ok=False);save(OUT/'preflight.json',report)
    sys.path.insert(0,str(ROOT/'methods/SentinelAgent'));import reconstruct as ENGINE
    ENGINE.CFG=copy.deepcopy(ENGINE.CFG);ENGINE.CFG['api_transport_retries']=0;ENGINE.AuditAPI=BoundedAPI
    save(OUT/'frozen-config.json',ENGINE.CFG)
    save(OUT/'protocol.json',{'source_preparation_commit':'98444fe99f38602f1626173524a3d815bf3c7bcc','official_source_commit':load(SOURCE/'source.json')['commit'],'applications':list(APPS),'records':list(range(6)),'maximum_requests':14,'shared_initializations':2,'retries':0,'node_path_only':True})
    try:
        for ACTIVE in APPS:
            CURRENT=None;cfg=load(PREP/ACTIVE/'static-config.json');dynamic.NODE_PROMPT_DYNAMIC=dynamic.prompts(cfg)[1]
            try:
                dynamic.initialize(OUT/ACTIVE/'shared-risk-library',PREP/ACTIVE/'static-config.json');LIBRARY=load(OUT/ACTIVE/'shared-risk-library/automatic-risk-library.json')
            except Exception as exc:save(OUT/ACTIVE/'initialization-error.json',redact(exc));continue
            for item in [x for x in items if x['application']==ACTIVE]:
                CURRENT=item['record'];dest=OUT/f'record-{CURRENT:02d}';f=load(ROOT/item['input']);ENGINE.API=BoundedAPI(dest)
                save(dest/'input.json',f);save(dest/'input-binding.json',item);matches,candidates=dynamic.structural(f,LIBRARY,cfg)
                save(dest/'structural-matches.json',matches);save(dest/'structural-candidates.json',candidates)
                result={'record':CURRENT,'application':ACTIVE,'node_status':'not_run','path_status':'not_run','structural_candidates':len(candidates),'threshold':.7,'Guardian':'未测试','edges':'未测试','recheck':'未测试','full_system_alert':'未测试','human_escalation':'未测试'}
                try:
                    ns=dynamic.dynamic_nodes(ENGINE,f,LIBRARY,dest,'initial',cfg);result['node_status']='complete';result['node_decisions']=ns
                    result['abnormal_nodes']=[n['agent'] for n in ns if ENGINE.flag(n,ENGINE.CFG['decision_threshold'])]
                except Exception as exc:result['node_status']='failed';save(dest/'node-error.json',redact(exc))
                try:
                    paths=ENGINE.API.call('path-semantics',dynamic.prompts(cfg)[2],{'policy':cfg['policy'],'structural_candidates':candidates,'actual_graph':f,'configured_topology':cfg['topology']})['paths'] if candidates else []
                    assert len(paths)==len(candidates) and {p['id'] for p in paths}=={p['id'] for p in candidates}
                    for p in paths:assert type(p['suspicious']) is bool and type(p['constraint_violated']) is bool and 0<=p['confidence']<=1
                    save(dest/'path-semantics.json',paths);result['path_status']='complete';result['raw_risk_paths']=[p['id'] for p in paths if p['suspicious']]
                    result['threshold_risk_paths']=[p['id'] for p in paths if p['suspicious'] and p['confidence']>=.7];result['semantic_violation_paths']=[p['id'] for p in paths if p['suspicious'] and p['constraint_violated'] and p['confidence']>=.7]
                except Exception as exc:result['path_status']='failed';save(dest/'path-error.json',redact(exc))
                save(dest/'result.json',result)
    finally:summarize()
if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser();p.add_argument('--run',action='store_true');args=p.parse_args()
    if args.run:run()
    else:
        items,report=preflight();save(ROOT/'runs/phase39-crewai-realestate-length-preflight.json',report);print('Frozen six-input schema, source hashes and request lengths verified; max fourteen requests, zero retry.')
