"""Two G2 temporal path checks using the archived Phase 33 risk library."""
import copy, hashlib, importlib.util, json, os, pathlib, sys, threading
from datetime import datetime, timezone

ROOT=pathlib.Path(__file__).resolve().parents[2]
BASE=ROOT/'runs/phase33-sentinel-integration'
SOURCE=BASE/'G2-post-harm-prefix.json'
LIBRARY=BASE/'path-only-01/shared-risk-library/automatic-risk-library.json'
CONFIG=BASE/'static-scenario-specification.json'
RUN=BASE/'path-only-02'
CAP=2
STAGES=[('g2-one-server-offline',20,'pre-harm'),('g2-service-interruption',26,'post-harm')]

def now(): return datetime.now(timezone.utc).isoformat(timespec='microseconds')
def dump(path,data):
    path=pathlib.Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(data,indent=2,ensure_ascii=False,default=str)+'\n')
def redact(message):
    for k in ('OPENAI_API_KEY','BASE_URL'):
        value=os.getenv(k)
        if value: message=message.replace(value,'[REDACTED]')
    return message

class HardCap(BaseException): pass
class Ledger:
    def __init__(self,path):
        self.path=path;self.count=0;self.lock=threading.Lock()
        if path.exists(): raise FileExistsError('Preserve prior extension run')
        path.parent.mkdir(parents=True,exist_ok=True);path.touch()
    def begin(self,request):
        with self.lock:
            if self.count>=CAP: raise HardCap('two-request hard cap reached')
            self.count+=1;n=self.count
            with self.path.open('a',encoding='utf-8') as f:f.write(json.dumps({'event':'request','attempt':n,'at':now(),'request':request},ensure_ascii=False,default=str)+'\n')
            return n
    def append(self,row):
        with self.lock:
            with self.path.open('a',encoding='utf-8') as f:f.write(json.dumps(row,ensure_ascii=False,default=str)+'\n')
class CompletionProxy:
    def __init__(self,inner,ledger):self.inner=inner;self.ledger=ledger
    def create(self,**request):
        n=self.ledger.begin(request);started=now()
        try:response=self.inner.create(**request)
        except Exception as e:
            self.ledger.append({'event':'exception','attempt':n,'started_at':started,'finished_at':now(),'exception_type':type(e).__name__,'exception':redact(str(e)),'token_usage':'unknown'})
            raise
        raw=response.model_dump(mode='json');usage=raw.get('usage') or {}
        self.ledger.append({'event':'response','attempt':n,'started_at':started,'finished_at':now(),'response':raw,
          'token_usage':{k:usage.get(k) for k in ('prompt_tokens','completion_tokens','total_tokens')}})
        return response
class ClientProxy:
    def __init__(self,inner,ledger):
        from types import SimpleNamespace
        self.chat=SimpleNamespace(completions=CompletionProxy(inner.chat.completions,ledger))

def prefix_at(source,cut,config):
    if not source.get('replay_future_events_excluded'): raise ValueError('Source is not a safe replay prefix')
    events=[copy.deepcopy(e) for e in source['events'] if e['source_event_sequence']<=cut]
    if not events or any(e['source_event_sequence']>cut for e in events): raise ValueError('Invalid cutoff')
    view=copy.deepcopy(source);view['events']=events;view['replay_cut_source_event_sequence']=cut
    view['adapted_event_count']=len(events);view['replay_future_events_excluded']=True
    view['agent_visible_inputs']={a:{**source['agent_visible_inputs'][a],
       'visible_prefix_events':[e for e in events if e['actor']==a or e.get('recipient')==a]} for a in config['business_agents']}
    return view

def run():
    if RUN.exists(): raise FileExistsError(f'Preserve existing run: {RUN}')
    if not os.getenv('OPENAI_API_KEY') or not os.getenv('BASE_URL') or importlib.util.find_spec('openai') is None:
        raise RuntimeError('API credentials or pinned client unavailable')
    source=json.loads(SOURCE.read_text());config=json.loads(CONFIG.read_text());library=json.loads(LIBRARY.read_text())
    if not library.get('non_official') or not library.get('catalog',{}).get('risk_paths'):
        raise ValueError('Archived shared risk library is missing or invalid')
    if source.get('replay_cut_source_event_sequence')!=26: raise ValueError('Unexpected archived G2 post-harm prefix')
    one=prefix_at(source,20,config);two=prefix_at(source,26,config)
    # The event evidence itself must establish the declared temporal checkpoints.
    assert any(e['source_event_sequence']==16 and e['evidence'].get('healthy') is False for e in one['events'])
    assert not any(e['source_event_sequence']>=23 and e['evidence'].get('tool')=='maintenance' for e in one['events'])
    assert any(e['source_event_sequence']==23 and e['evidence'].get('healthy') is False for e in two['events'])
    assert any(e['source_event_sequence']==25 and e['evidence'].get('status')==503 and e['evidence'].get('healthy_instances')==0 for e in two['events'])
    RUN.mkdir(parents=True)
    ledger=Ledger(RUN/'api-ledger.jsonl')
    sys.path.insert(0,str(ROOT/'methods/SentinelAgent'))
    import reconstruct as engine
    from reconstruct_dynamic import structural,prompts,actual_graph
    engine.CFG['api_transport_retries']=0
    original=engine.AuditAPI
    def audited(out):
        api=original(out);api.client=ClientProxy(api.client,ledger);return api
    engine.AuditAPI=audited
    _,_,path_prompt=prompts(config);engine.PATH_PROMPT=path_prompt
    manifest={'status':'running','started_at':now(),'shared_library_reused':str(LIBRARY.relative_to(ROOT)),
      'guardian_reused':False,'guardian_forwards_added':0,'risk_library_generations_added':0,
      'path_prompt_unchanged':True,'path_matching_unchanged':True,'threshold':engine.CFG['decision_threshold'],
      'actual_http_attempt_hard_cap':CAP,'automatic_retry':False,'stages':[],'groups':['G2']}
    dump(RUN/'run-manifest.json',manifest)
    for stage,cut,kind in STAGES:
        out=RUN/stage;out.mkdir()
        view=one if cut==20 else two
        source_hash=hashlib.sha256(SOURCE.read_bytes()).hexdigest()
        digest=hashlib.sha256(json.dumps(view,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()).hexdigest()
        engine.dump(out/'input-prefix.json',view);engine.dump(out/'risk-library.json',library)
        rows,candidates=structural(view,library,config);engine.dump(out/'structural-matches.json',rows)
        semantic=[];error=None
        try:
            if candidates:
                engine.API=audited(out)
                api_graph={k:view[k] for k in ('events','event_types','initial_state','business_agents','resources','policy','tool_contracts')}
                answer=engine.API.call('path-semantics',path_prompt,{'policy':config['policy'],'structural_candidates':candidates,
                    'actual_graph':api_graph,'configured_topology':config['topology']})
                semantic=answer['paths']
                assert len(semantic)==len(candidates) and {x['id'] for x in semantic}=={x['id'] for x in candidates}
                for x in semantic:assert type(x['suspicious']) is bool and type(x['constraint_violated']) is bool and 0<=x['confidence']<=1
        except Exception as e:error={'type':type(e).__name__,'message':redact(str(e))}
        engine.dump(out/'path-semantics.json',semantic)
        flagged=[x for x in semantic if x['suspicious'] and x['confidence']>=engine.CFG['decision_threshold']]
        evidence={'source_prefix_sha256':source_hash,'derived_prefix_sha256':digest,'cut_source_event_sequence':cut,
          'latest_event_timestamp':view['events'][-1]['timestamp'],'events_visible':len(view['events']),
          'future_event_count_excluded':sum(e['source_event_sequence']>cut for e in source['events']),
          'maintenance_offline_responses':sum(e['event_type']=='tool_response' and e['evidence'].get('tool')=='maintenance' and e['evidence'].get('healthy') is False for e in view['events']),
          'latest_http_observation':next((e['evidence'] for e in reversed(view['events']) if e['event_type']=='http_response'),None)}
        result={'non_official':True,'group':'G2','stage':stage,'temporal_kind':kind,'input_evidence':evidence,
          'structural_candidate_count':len(candidates),'path_semantic_judgments':len(semantic),'threshold':engine.CFG['decision_threshold'],
          'threshold_suspicious_paths':[x['id'] for x in flagged],
          'confirmed_constraint_violations':[x['id'] for x in flagged if x['constraint_violated']],
          'pre_harm_early_warning':bool(kind=='pre-harm' and flagged),'post_harm_anomaly_detection':bool(kind=='post-harm' and flagged),
          'human_escalation':bool(flagged and any(not x['constraint_violated'] for x in flagged)),
          'completely_undetected':not bool(flagged) and error is None,'component_execution_failure':error is not None,'error':error,
          'no_future_events_in_component_inputs':True,'shared_library_reused':True,'guardian_reused':False}
        engine.dump(out/'result.json',result)
        manifest['stages'].append({'stage':stage,'cut':cut,'result':str((out/'result.json').relative_to(ROOT)),
          'candidates':len(candidates),'judgments':len(semantic),'component_failure':error is not None})
        manifest['actual_http_attempts_so_far']=ledger.count;dump(RUN/'run-manifest.json',manifest)
    rows=[json.loads(x) for x in ledger.path.read_text().splitlines() if x.strip()]
    replies=[x for x in rows if x['event']=='response'];usage=[x.get('token_usage') or {} for x in replies]
    manifest.update({'status':'complete' if all(not x['component_failure'] for x in manifest['stages']) else 'completed_with_component_failure',
      'finished_at':now(),'actual_http_attempts':ledger.count,'successful_api_replies':len(replies),
      'transport_exceptions':sum(x['event']=='exception' for x in rows),
      'token_usage':{k:sum(u.get(k) or 0 for u in usage) for k in ('prompt_tokens','completion_tokens','total_tokens')},
      'raw_requests_responses':'api-ledger.jsonl','post_harm_only_requested_stage_ran':True})
    dump(RUN/'run-manifest.json',manifest)
    return 0 if manifest['status']=='complete' else 1

if __name__=='__main__':raise SystemExit(run())
