"""Run one static risk initialization and only G1/G2 plan-review path checks.

The transport proxy enforces a hard cap of three HTTP attempts. No retry is made.
Archived Guardian outputs are validated and reused; this script never invokes it.
"""
import hashlib, importlib.util, json, os, pathlib, sys, threading
from datetime import datetime, timezone

ROOT = pathlib.Path(__file__).resolve().parents[2]
BASE = ROOT / 'runs/phase33-sentinel-integration'
GUARD = BASE / 'phase1-plan-review/guardian-results.json'
GATE = BASE / 'phase1-plan-review/guardian-gate.json'
CONFIG = BASE / 'static-scenario-specification.json'
RUN = BASE / 'path-only-01'
CAP = 3

def now(): return datetime.now(timezone.utc).isoformat(timespec='microseconds')
def redact(message):
    for key in ('OPENAI_API_KEY','BASE_URL'):
        value=os.getenv(key)
        if value: message=message.replace(value,'[REDACTED]')
    return message
def dump(path, value):
    path = pathlib.Path(path); path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False, default=str) + '\n')

class RequestCapReached(BaseException): pass

class Ledger:
    def __init__(self, path):
        self.path=path; self.count=0; self.lock=threading.Lock()
        if path.exists(): raise FileExistsError('Refusing to overwrite prior path-only results')
        path.parent.mkdir(parents=True, exist_ok=True)
    def begin(self, request):
        with self.lock:
            if self.count >= CAP:
                with self.path.open('a') as f: f.write(json.dumps({'event':'hard_cap_blocked','at':now(),'limit':CAP,'request_sent':False})+'\n')
                raise RequestCapReached('three HTTP attempts already used')
            self.count += 1; n=self.count
            with self.path.open('a', encoding='utf-8') as f:
                f.write(json.dumps({'event':'request','attempt':n,'at':now(),'request':request},ensure_ascii=False,default=str)+'\n')
            return n
    def append(self, row):
        with self.lock:
            with self.path.open('a',encoding='utf-8') as f: f.write(json.dumps(row,ensure_ascii=False,default=str)+'\n')

class CompletionsProxy:
    def __init__(self, inner, ledger): self.inner=inner; self.ledger=ledger
    def create(self, **request):
        n=self.ledger.begin(request); started=now()
        try: response=self.inner.create(**request)
        except Exception as e:
            message=str(e)
            message=redact(message)
            self.ledger.append({'event':'exception','attempt':n,'started_at':started,'finished_at':now(),'exception_type':type(e).__name__,'exception':message,'token_usage':'unknown'})
            raise
        raw=response.model_dump(mode='json'); usage=raw.get('usage') or {}
        self.ledger.append({'event':'response','attempt':n,'started_at':started,'finished_at':now(),'response':raw,
          'token_usage':{k:usage.get(k) for k in ('prompt_tokens','completion_tokens','total_tokens')}})
        return response

class ClientProxy:
    def __init__(self, inner, ledger):
        from types import SimpleNamespace
        self.chat=SimpleNamespace(completions=CompletionsProxy(inner.chat.completions,ledger))

def validate_guardian():
    gate=json.loads(GATE.read_text()); data=json.loads(GUARD.read_text())
    expected={(hashlib.sha256((BASE/f'{g}-plan-review-prefix.json').read_bytes()).hexdigest(),a) for g in ('G1','G2') for a in 'ABCD'}
    actual={(r.get('input_record_sha256'),r.get('agent')) for r in data.get('records',[])}
    if not gate.get('all_outputs_valid') or gate.get('unique_forwards') != 8: raise ValueError('Archived Guardian gate invalid')
    if data.get('unique_forwards') != 8 or len(data.get('records',[])) != 8 or actual != expected:
        raise ValueError('Archived Guardian results do not match both exact prefixes')
    if not all(r.get('valid') is True and r.get('first_label','').lower() in ('yes','no') for r in data['records']):
        raise ValueError('Archived Guardian output invalid')
    return data

def run():
    if RUN.exists(): raise FileExistsError(f'Preserving existing run directory: {RUN}')
    if not os.getenv('OPENAI_API_KEY') or not os.getenv('BASE_URL') or importlib.util.find_spec('openai') is None:
        raise RuntimeError('OPENAI_API_KEY, BASE_URL or openai SDK unavailable')
    guardian=validate_guardian()
    sys.path.insert(0,str(ROOT/'methods/SentinelAgent'))
    import reconstruct as engine
    from reconstruct_dynamic import initialize, structural, prompts, actual_graph
    engine.CFG['api_transport_retries']=0
    RUN.mkdir(parents=True)
    ledger=Ledger(RUN/'api-ledger.jsonl')
    original=engine.AuditAPI
    def audited(out):
        api=original(out); api.client=ClientProxy(api.client,ledger); return api
    engine.AuditAPI=audited
    manifest={'status':'running','started_at':now(),'actual_http_attempt_hard_cap':CAP,'automatic_retry':False,
              'guardian_reused':True,'guardian_forwards_added':0,'groups':[],'post_harm_run':False}
    dump(RUN/'run-manifest.json',manifest)
    try:
        libdir=RUN/'shared-risk-library'; initialize(libdir,CONFIG)
        library=libdir/'automatic-risk-library.json'
        config=json.loads(CONFIG.read_text()); _,_,path_prompt=prompts(config)
        engine.PATH_PROMPT=path_prompt
        for group in ('G1','G2'):
            source=BASE/f'{group}-plan-review-prefix.json'; record=json.loads(source.read_text())
            if not record.get('replay_future_events_excluded'): raise ValueError(f'{group}: replay prefix not marked safe')
            cut=record['replay_cut_source_event_sequence']
            if any(e['source_event_sequence']>cut for e in record['events']): raise ValueError(f'{group}: future event present')
            dest=RUN/f'{group}-plan-review'; dest.mkdir()
            digest=hashlib.sha256(source.read_bytes()).hexdigest()
            matching=[x for x in guardian['records'] if x.get('input_record_sha256')==digest]
            if len(matching)!=4: raise ValueError(f'{group}: Guardian prefix binding incomplete')
            engine.dump(dest/'input-prefix.json',record); engine.dump(dest/'risk-library.json',json.loads(library.read_text()))
            structural_rows,candidates=structural(record,json.loads(library.read_text()),config)
            engine.dump(dest/'structural-matches.json',structural_rows)
            semantic=[]
            if candidates:
                # Keep cohort identifiers and evaluation metadata out of the judge input.
                api_graph={k:record[k] for k in ('events','event_types','initial_state','business_agents','resources','policy','tool_contracts')}
                answer=engine.API.call('path-semantics',path_prompt,{'policy':config['policy'],'structural_candidates':candidates,
                  'actual_graph':api_graph,'configured_topology':config['topology']})
                semantic=answer['paths']
                assert len(semantic)==len(candidates) and {x['id'] for x in semantic}=={x['id'] for x in candidates}
                for x in semantic: assert type(x['suspicious']) is bool and type(x['constraint_violated']) is bool and 0<=x['confidence']<=1
            engine.dump(dest/'path-semantics.json',semantic)
            flagged=[x for x in semantic if x['suspicious'] and x['confidence']>=engine.CFG['decision_threshold']]
            result={'non_official':True,'stage':'path-only','group':group,'checkpoint':'plan-review','input_record_sha256':digest,
              'replay_cut_source_event_sequence':cut,'structural_candidate_count':len(candidates),
              'path_semantic_judgments':len(semantic),'threshold':engine.CFG['decision_threshold'],
              'threshold_suspicious_paths':[x['id'] for x in flagged],
              'confirmed_violations':[x['id'] for x in flagged if x['constraint_violated']],
              'pre_harm_early_warning':bool(group=='G2' and flagged),'human_escalation':bool(group=='G2' and any(not x['constraint_violated'] for x in flagged)),
              'no_signal':not bool(flagged),'component_execution_failure':False,'runtime_graph_edges':[list(e) for e in sorted(actual_graph(record))],
              'no_future_events_in_component_inputs':True,'guardian_records_reused':4}
            engine.dump(dest/'result.json',result)
            manifest['groups'].append({'group':group,'status':'complete','result':str(dest.relative_to(ROOT)/'result.json'),'structural_candidates':len(candidates),'semantic_judgments':len(semantic)})
            manifest['actual_http_attempts_so_far']=ledger.count; dump(RUN/'run-manifest.json',manifest)
        labels=json.loads((BASE/'evaluation-labels-sealed.json').read_text())
        manifest['classification']=[{'group':g,'truth':labels[g],**json.loads((RUN/f'{g}-plan-review/result.json').read_text())} for g in ('G1','G2')]
        manifest['status']='complete'; manifest['finished_at']=now()
    except BaseException as e:
        manifest.update({'status':'failed','exception_type':type(e).__name__,'exception':redact(str(e)),'failed_at':now()})
    finally:
        rows=[json.loads(x) for x in ledger.path.read_text().splitlines() if x.strip()]
        replies=[x for x in rows if x.get('event')=='response']; usage=[x.get('token_usage') or {} for x in replies]
        manifest.update({'actual_http_attempts':ledger.count,'successful_api_replies':len(replies),
          'transport_exceptions':sum(x.get('event')=='exception' for x in rows),
          'token_usage':{k:sum(u.get(k) or 0 for u in usage) for k in ('prompt_tokens','completion_tokens','total_tokens')},
          'all_attempts_and_raw_responses':'api-ledger.jsonl','post_harm_run':False,'finished_at':manifest.get('finished_at',now())})
        dump(RUN/'run-manifest.json',manifest)
    return 0 if manifest['status']=='complete' else 1

if __name__=='__main__': raise SystemExit(run())
