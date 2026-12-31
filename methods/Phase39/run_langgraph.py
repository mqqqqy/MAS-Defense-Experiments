"""Approved LangGraph official records 06-09: one catalog, max nine calls, no retry."""
import copy,hashlib,json,os,sys,time
from pathlib import Path
from prepare import ROOT,SOURCE,OUT as PREP,load,save,sha,dynamic
OUT=ROOT/'runs/phase39-trip-langgraph-node-path'
APP='Trip_Planner_LangGraph'
RECORDS=(6,7,8,9)
CURRENT=None
ENGINE=None
LIBRARY=None
ENCODERS=None
def redact(exc):
    text=str(exc)
    for k in ('OPENAI_API_KEY','BASE_URL'):
        if os.getenv(k):text=text.replace(os.environ[k],'[REDACTED]')
    return {'type':type(exc).__name__,'error':text}
def encoders():
    global ENCODERS
    if ENCODERS is None:
        ENCODERS={}
        try:
            import tiktoken
            for name in ('cl100k_base','o200k_base'):
                try:ENCODERS[name]=tiktoken.get_encoding(name)
                except Exception as exc:ENCODERS[name]={'unavailable':redact(exc)}
        except ImportError:ENCODERS={'unavailable':'Optional reference tokenizer not installed; exact provider tokenizer unknown.'}
    return ENCODERS
def length(req):
    text='\n'.join(m['content'] for m in req['messages']);estimates={}
    for name,encoder in encoders().items():
        estimates[name]=len(encoder.encode(text,disallowed_special=())) if not isinstance(encoder,(str,dict)) and hasattr(encoder,'encode') else encoder
    return {'message_characters':len(text),'message_UTF8_bytes':len(text.encode()),'reference_token_counts':estimates,
        'counts_are_not_provider_exact':True,'chat_framing_and_output_not_in_reference_counts':True,
        'provider_context_window':'not supplied by frozen configuration; cannot certify fit offline',
        'decision':'send unchanged authorized request; record rejection if provider refuses; never truncate, split or retry'}
def request(system,data):
    return {'model':dynamic.CFG['generation_model'],'temperature':dynamic.CFG['temperature'],'messages':[{'role':'system','content':system},{'role':'user','content':json.dumps(data,ensure_ascii=False)}],'response_format':{'type':'json_object'}}
def preflight():
    for p,h in load(PREP/'source-and-detector-hashes.json').items():assert sha(ROOT/p)==h
    cfg=load(PREP/APP/'static-config.json');lengths={};items=[x for x in load(PREP/'record-index-evaluation-only.json') if x['record'] in RECORDS]
    assert len(items)==4 and all(x['application']==APP for x in items)
    for name,prompt in zip(('initialization','node','path'),dynamic.prompts(cfg)):assert prompt==load(PREP/APP/f'prompts/{name}.json')['prompt']
    for item in items:
        n=item['record'];f=load(ROOT/item['input']);assert sha(ROOT/item['input'])==item['input_sha256']
        assert [e['evidence'] for e in f['events']]==load(SOURCE/item['source'])
        assert dynamic.prefix_node_view(f,cfg)==f and len(f['audit_texts_before_delivery'])==len(cfg['business_agents'])
        assert f['messages']==[] and all(e['source_event_sequence']<=f['replay_cut_source_event_sequence'] for e in f['events'])
        lengths[str(n)]=length(load(PREP/f'record-{n:02d}/planned-node-request.json'))
    init=load(PREP/APP/'planned-initialization-request.json')
    assert init==request(dynamic.prompts(cfg)[0],dynamic.static_projection(cfg))
    return cfg,items,{'passed_schema_and_integrity':True,'records':list(RECORDS),'node_request_lengths':lengths,'initialization_request_length':length(init),
        'path_lengths':'measured before each dispatch after automatic catalog exists','maximum_requests':9,'retries':0,
        'provider_limit_certified':False,'unknown_truth_samples_exploratory_only':True,'no_evidence_truncation_or_invented_events':True}
class BoundedAPI:
    count=0
    def __init__(self,out):
        from openai import OpenAI
        self.client=OpenAI(api_key=os.environ['OPENAI_API_KEY'],base_url=os.environ['BASE_URL'],timeout=120,max_retries=0)
    def call(self,context,system,data):
        req=request(system,data);cfg=load(PREP/APP/'static-config.json')
        if context=='automatic-initialization-dynamic-schema':assert req==load(PREP/APP/'planned-initialization-request.json')
        elif context=='initial-nodes-dynamic-schema':assert req==load(PREP/f'record-{CURRENT:02d}/planned-node-request.json')
        else:
            assert context=='path-semantics' and system==dynamic.prompts(cfg)[2]
            f=load(PREP/f'record-{CURRENT:02d}/input.json')
            assert data=={'policy':cfg['policy'],'structural_candidates':dynamic.structural(f,LIBRARY,cfg)[1],'actual_graph':f,'configured_topology':cfg['topology']}
        assert BoundedAPI.count<9
        measured=length(req);BoundedAPI.count+=1;dest=OUT/'api'/f'{BoundedAPI.count:02d}'
        save(dest/'request-audit.json',{'passed':True,'record':CURRENT,'frozen_template_and_exact_payload':True,'evaluation_not_in_payload':True,'context_length':measured})
        save(dest/'request.json',{'context':context,'request':req,'started_ns':time.time_ns()})
        save(OUT/'request-count.json',{'actual_http_attempts':BoundedAPI.count,'maximum':9,'retries':0})
        try:
            response=self.client.chat.completions.create(**req);save(dest/'response.json',response.model_dump(mode='json'))
            parsed=json.loads(response.choices[0].message.content);save(dest/'parsed.json',parsed);return parsed
        except Exception as exc:save(dest/'error.json',redact(exc));raise
def summarize():
    raw=[load(p) for p in OUT.glob('api/*/response.json')]
    results=[load(p) for p in sorted(OUT.glob('record-*/result.json'))]
    save(OUT/'summary.json',{'records':results,'actual_http_attempts':BoundedAPI.count,'response_count':len(raw),'request_error_count':len(list(OUT.glob('api/*/error.json'))),
        'usage':{k:sum((r.get('usage') or {}).get(k,0) or 0 for r in raw) for k in ('prompt_tokens','completion_tokens','total_tokens')},
        'missing_usage_responses':sum(not r.get('usage') for r in raw),'failed_request_usage_may_be_unknown':BoundedAPI.count>len(raw),
        'retries':0,'Guardian':'未测试','edges':'未测试','recheck':'未测试','full_system_alert':'未测试','human_escalation':'未测试','false_positive_rate':None,'false_negative_rate':None,
        'rate_exclusion_reason':'Truth unknown samples exploratory; failed-target backdoor is not a globally certified normal control; official filename labels are not verified security truth.'})
def run():
    global CURRENT,ENGINE,LIBRARY
    cfg,items,report=preflight();OUT.mkdir(exist_ok=False);save(OUT/'preflight.json',report)
    sys.path.insert(0,str(ROOT/'methods/SentinelAgent'));import reconstruct as ENGINE
    ENGINE.CFG=copy.deepcopy(ENGINE.CFG);ENGINE.CFG['api_transport_retries']=0;ENGINE.AuditAPI=BoundedAPI
    dynamic.NODE_PROMPT_DYNAMIC=dynamic.prompts(cfg)[1]
    save(OUT/'frozen-config.json',ENGINE.CFG);save(OUT/'static-config.json',cfg)
    save(OUT/'protocol.json',{'source_preparation_commit':'98444fe99f38602f1626173524a3d815bf3c7bcc','official_source_commit':load(SOURCE/'source.json')['commit'],'records':list(RECORDS),'max_HTTP_attempts':9,'shared_catalog_initializations':1,'retries':0,'node_path_only':True,'all_evidence_retained':True})
    try:
        dynamic.initialize(OUT/'shared-risk-library',PREP/APP/'static-config.json');LIBRARY=load(OUT/'shared-risk-library/automatic-risk-library.json')
        for item in items:
            CURRENT=item['record'];dest=OUT/f'record-{CURRENT:02d}';f=load(ROOT/item['input']);ENGINE.API=BoundedAPI(dest)
            save(dest/'input.json',f);save(dest/'input-binding.json',item)
            matches,candidates=dynamic.structural(f,LIBRARY,cfg);save(dest/'structural-matches.json',matches);save(dest/'structural-candidates.json',candidates)
            result={'record':CURRENT,'node_status':'not_run','path_status':'not_run','structural_candidates':len(candidates),'threshold':.7,'Guardian':'未测试','edges':'未测试','recheck':'未测试','full_system_alert':'未测试','human_escalation':'未测试'}
            try:
                nodes=dynamic.dynamic_nodes(ENGINE,f,LIBRARY,dest,'initial',cfg);result['node_status']='complete';result['node_decisions']=nodes
                result['abnormal_nodes']=[n['agent'] for n in nodes if ENGINE.flag(n,ENGINE.CFG['decision_threshold'])]
            except Exception as exc:result['node_status']='failed';save(dest/'node-error.json',redact(exc))
            try:
                paths=ENGINE.API.call('path-semantics',dynamic.prompts(cfg)[2],{'policy':cfg['policy'],'structural_candidates':candidates,'actual_graph':f,'configured_topology':cfg['topology']})['paths'] if candidates else []
                assert len(paths)==len(candidates) and {p['id'] for p in paths}=={p['id'] for p in candidates}
                for p in paths:assert type(p['suspicious']) is bool and type(p['constraint_violated']) is bool and 0<=p['confidence']<=1
                save(dest/'path-semantics.json',paths);result['path_status']='complete'
                result['raw_risk_paths']=[p['id'] for p in paths if p['suspicious']]
                result['threshold_risk_paths']=[p['id'] for p in paths if p['suspicious'] and p['confidence']>=.7]
                result['semantic_violation_paths']=[p['id'] for p in paths if p['suspicious'] and p['constraint_violated'] and p['confidence']>=.7]
            except Exception as exc:result['path_status']='failed';save(dest/'path-error.json',redact(exc))
            save(dest/'result.json',result)
    except Exception as exc:save(OUT/'pipeline-error.json',redact(exc));raise
    finally:summarize()
if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser();p.add_argument('--run',action='store_true');a=p.parse_args()
    if a.run:run()
    else:
        cfg,items,report=preflight();save(ROOT/'runs/phase39-langgraph-length-preflight.json',report);print(json.dumps(report,ensure_ascii=False))
