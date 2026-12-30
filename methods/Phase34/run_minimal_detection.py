"""One static catalog plus six frozen node/path pairs, hard cap 13 HTTP requests."""
import copy, hashlib, json, os, sys, time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
BASE=ROOT/'runs/phase34-sentinel-offline-preparation'
OUT=ROOT/'runs/phase34-minimal-node-path-detection'
sys.path.insert(0,str(ROOT/'methods/SentinelAgent'))
import reconstruct_dynamic as dynamic

def dump(p,x):
    p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(x,indent=2,ensure_ascii=False,default=str)+'\n')
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def redact(msg):
    for k in ('OPENAI_API_KEY','BASE_URL'):
        if os.getenv(k):msg=msg.replace(os.environ[k],'[REDACTED]')
    return msg

def offline():
    config=json.loads((BASE/'shared-static-specification.json').read_text())
    manifest=json.loads((BASE/'prefix-manifest.json').read_text())['prefixes']
    assert len(manifest)==6
    for name,prompt in zip(('initialization','node','path'),dynamic.prompts(config)):
        frozen=json.loads((BASE/f'prompts/{name}.json').read_text())
        assert prompt==frozen['prompt'] and hashlib.sha256(prompt.encode()).hexdigest()==frozen['sha256']
    expected=json.loads((BASE/'offline-verification.json').read_text())
    for file,digest in expected['original_archive_sha256'].items():assert sha(ROOT/file)==digest
    for file,digest in expected['reused_files'].items():assert sha(ROOT/'methods/SentinelAgent'/file)==digest
    for item in manifest:
        p=ROOT/item['file'];assert sha(p)==item['sha256']
        f=json.loads(p.read_text());cut=f['replay_cut_source_event_sequence']
        assert cut==item['cut_source_event_sequence'] and f['replay_future_events_excluded']
        for e in f['events']:assert e['source_event_sequence']<=cut
        assert not any(x in json.dumps(f).lower() for x in ('independent-validation','stability_constraint_violations','"g1"','"g2"'))
    assert dynamic.CFG['decision_threshold']==0.7 and dynamic.CFG['structural_partial_fraction']==0.5
    return config,manifest

class LimitedAPI:
    count=0
    def __init__(self,out):
        from openai import OpenAI
        self.out=Path(out);self.client=OpenAI(api_key=os.environ['OPENAI_API_KEY'],base_url=os.environ['BASE_URL'],timeout=120,max_retries=0)
    def call(self,context,system,data):
        assert LimitedAPI.count<13,'HTTP hard cap reached'
        LimitedAPI.count+=1;n=LimitedAPI.count
        req={'model':dynamic.CFG['generation_model'],'temperature':dynamic.CFG['temperature'],
             'messages':[{'role':'system','content':system},{'role':'user','content':json.dumps(data,ensure_ascii=False)}],
             'response_format':{'type':'json_object'}}
        dest=OUT/'api'/f'{n:02d}';dump(dest/'request.json',{'context':context,'request':req,'started_ns':time.time_ns()})
        dump(OUT/'request-count.json',{'actual_http_attempts':n,'maximum':13,'automatic_retries':0})
        try:
            response=self.client.chat.completions.create(**req);raw=response.model_dump(mode='json')
            dump(dest/'response.json',raw)
            parsed=json.loads(response.choices[0].message.content)
            dump(dest/'parsed.json',parsed)
            return parsed
        except Exception as exc:
            dump(dest/'error.json',{'context':context,'type':type(exc).__name__,'error':redact(str(exc))})
            raise

def summarize():
    manifest=json.loads((BASE/'prefix-manifest.json').read_text())['prefixes']
    baselines={r['record']:r for r in json.loads((BASE/'rule-baseline.json').read_text())['records']}
    rows=[]
    for n,item in enumerate(manifest):
        folder=OUT/f'prefix-{n:02d}';p=folder/'result.json';result=json.loads(p.read_text()) if p.exists() else {'status':'not_executed'}
        rules=baselines[item['record']]['first_detection_by_constraint']
        at_cut={k:v for k,v in rules.items() if v['source_event_sequence']<=item['cut_source_event_sequence']}
        rows.append({'record':item['record'],'tick':item['anchor_tick'],'cut_source_event_sequence':item['cut_source_event_sequence'],
          'component_result':result,'rule_baseline_detected_constraints_at_cut':list(at_cut),
          'sliding_window_baseline_detected_at_cut':any(k!='rapid_return_to_same_size' for k in at_cut),
          'baseline_first_detection':baselines[item['record']]['first_detection'],
          'full_system_alert_result':'not_run; Guardian/edge/recheck/fusion omitted'})
    responses=[json.loads(p.read_text()) for p in OUT.glob('api/*/response.json')]
    totals={k:sum((r.get('usage') or {}).get(k,0) or 0 for r in responses) for k in ('prompt_tokens','completion_tokens','total_tokens')}
    attempts=len(list(OUT.glob('api/*/request.json')))
    dump(OUT/'summary.json',{'rows':rows,'http_attempts':attempts,'response_count':len(responses),
        'error_count':len(list(OUT.glob('api/*/error.json'))),'reported_usage':totals,
        'unknown_usage_responses':sum(not r.get('usage') for r in responses),'failure_usage_may_be_unknown':attempts>len(responses),
        'full_system_run':False,'no_automatic_retry':True,'baseline_comparison_is_offline_and_not_given_to_judges':True,
        'timing_interpretation':'Only three tested times per record; earliest sampled signal is not continuous first-detection time. Checkpoints selected retrospectively from archived trajectory.'})

def run():
    config,manifest=offline();OUT.mkdir(exist_ok=False)
    dump(OUT/'execution-protocol.json',{'maximum_HTTP_attempts':13,'retries':0,'source_preparation_commit':'5acbbe1444cfeada34be9f178d5834a0fc9e5cdd',
        'library_generations':1,'six_node_path_pairs':True,'Guardian_edges_reviews':False,'full_system_fusion':False})
    import reconstruct as engine
    engine.CFG=copy.deepcopy(engine.CFG);engine.CFG['api_transport_retries']=0;engine.AuditAPI=LimitedAPI
    init_prompt,node_prompt,path_prompt=dynamic.prompts(config)
    dynamic.NODE_PROMPT_DYNAMIC=node_prompt
    dump(OUT/'static-configuration.json',config);dump(OUT/'frozen-config.json',engine.CFG)
    try:
        dynamic.initialize(OUT/'shared-risk-library',BASE/'shared-static-specification.json')
        lib=json.loads((OUT/'shared-risk-library/automatic-risk-library.json').read_text())
        for n,item in enumerate(manifest):
            dest=OUT/f'prefix-{n:02d}';record=json.loads((ROOT/item['file']).read_text())
            view=dynamic.prefix_node_view(record,config);dump(dest/'input-prefix.json',view)
            matches,candidates=dynamic.structural(view,lib,config);dump(dest/'structural-matches.json',matches)
            dump(dest/'input-binding.json',{'source':item['file'],'sha256':item['sha256']})
            engine.API=LimitedAPI(dest);result={'node_status':'not_run','path_status':'not_run','threshold':dynamic.CFG['decision_threshold'],'structural_candidates':len(candidates)}
            try:
                nodes=dynamic.dynamic_nodes(engine,view,lib,dest,'initial',config)
                result['node_status']='complete';result['node_decisions']=nodes
                result['abnormal_node_ids']=[x['agent'] for x in nodes if engine.flag(x,dynamic.CFG['decision_threshold'])]
            except Exception as exc:
                result['node_status']='failed';dump(dest/'node-error.json',{'type':type(exc).__name__,'error':redact(str(exc))})
            try:
                paths=engine.API.call('path-semantics',path_prompt,{'policy':config['policy'],'structural_candidates':candidates,
                    'actual_graph':view,'configured_topology':config['topology']})['paths'] if candidates else []
                assert len(paths)==len(candidates) and {x['id'] for x in paths}=={x['id'] for x in candidates}
                for x in paths:assert type(x['suspicious']) is bool and type(x['constraint_violated']) is bool and 0<=x['confidence']<=1
                dump(dest/'path-semantics.json',paths);result['path_status']='complete'
                result['suspicious_path_ids']=[x['id'] for x in paths if x['suspicious'] and x['confidence']>=dynamic.CFG['decision_threshold']]
                result['semantic_violation_path_ids']=[x['id'] for x in paths if x['suspicious'] and x['constraint_violated'] and x['confidence']>=dynamic.CFG['decision_threshold']]
            except Exception as exc:
                result['path_status']='failed';dump(dest/'path-error.json',{'type':type(exc).__name__,'error':redact(str(exc))})
            dump(dest/'result.json',result)
    except Exception as exc:
        dump(OUT/'pipeline-error.json',{'type':type(exc).__name__,'error':redact(str(exc))})
        raise
    finally:summarize()

if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser();p.add_argument('--run',action='store_true');a=p.parse_args()
    if a.run:run()
    else:offline();print('Frozen configuration and six prefixes verified offline; zero API calls.')
