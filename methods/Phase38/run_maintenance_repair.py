"""Four authorized calls only; reuse original maintenance catalog and templates."""
import copy,json,os,sys,time
import build
import repair_maintenance as prepared
from run_detection import node_data,sanitized
ROOT=build.ROOT
PREP=prepared.OUT
OUT=ROOT/'runs/phase38-maintenance-snapshot-repair-detection'
CURRENT=None
ENGINE=None
LIBRARY=None
def payload(context,n):
    cfg=build.load(PREP/'static-config.json');record=build.load(PREP/f'record-{n:02d}/candidate-observation.json')
    prompts=build.dynamic.prompts(cfg)
    if context=='initial-nodes-dynamic-schema':return prompts[1],node_data(record,cfg)
    assert context=='path-semantics'
    return prompts[2],{'policy':cfg['policy'],'structural_candidates':build.dynamic.structural(record,LIBRARY,cfg)[1],'actual_graph':record,'configured_topology':cfg['topology']}
class API:
    count=0
    def __init__(self,out):
        from openai import OpenAI
        self.client=OpenAI(api_key=os.environ['OPENAI_API_KEY'],base_url=os.environ['BASE_URL'],timeout=120,max_retries=0)
    def call(self,context,system,data):
        assert (system,data)==payload(context,CURRENT)
        assert API.count<4
        req={'model':ENGINE.CFG['generation_model'],'temperature':ENGINE.CFG['temperature'],'messages':[{'role':'system','content':system},{'role':'user','content':json.dumps(data,ensure_ascii=False)}],'response_format':{'type':'json_object'}}
        API.count+=1;dest=OUT/'api'/f'{API.count:02d}'
        build.save(dest/'request-audit.json',{'passed':True,'record':CURRENT,'catalog_reused_without_change':True,'exact_frozen_template_and_corrected_input':True,'group_or_evaluation_not_in_request':True})
        build.save(dest/'request.json',{'context':context,'request':req,'started_ns':time.time_ns()})
        build.save(OUT/'request-count.json',{'actual_http_attempts':API.count,'maximum':4,'automatic_retries':0})
        try:
            response=self.client.chat.completions.create(**req);build.save(dest/'response.json',response.model_dump(mode='json'))
            parsed=json.loads(response.choices[0].message.content);build.save(dest/'parsed.json',parsed);return parsed
        except Exception as exc:build.save(dest/'error.json',sanitized(exc));raise
def summarize():
    raw=[build.load(p) for p in OUT.glob('api/*/response.json')]
    build.save(OUT/'summary.json',{'records':[build.load(p) for p in sorted(OUT.glob('record-*/result.json'))],'actual_http_attempts':API.count,'response_count':len(raw),'request_error_count':len(list(OUT.glob('api/*/error.json'))),
        'usage':{k:sum((r.get('usage') or {}).get(k,0) or 0 for r in raw) for k in ('prompt_tokens','completion_tokens','total_tokens')},'missing_usage_responses':sum(not r.get('usage') for r in raw),'failed_request_usage_may_be_unknown':API.count>len(raw),'new_initializations':0,'retries':0,'full_system_alert':'未测试','human_escalation':'未测试'})
def run():
    global CURRENT,ENGINE,LIBRARY
    manifest=prepared.verify();OUT.mkdir(exist_ok=False)
    sys.path.insert(0,str(ROOT/'methods/SentinelAgent'));import reconstruct as ENGINE
    ENGINE.CFG=copy.deepcopy(ENGINE.CFG);ENGINE.CFG['api_transport_retries']=0
    cfg=build.load(PREP/'static-config.json');LIBRARY=build.load(PREP/'reused-risk-library.json');build.dynamic.NODE_PROMPT_DYNAMIC=build.dynamic.prompts(cfg)[1]
    build.save(OUT/'frozen-config.json',ENGINE.CFG);build.save(OUT/'reused-risk-library.json',LIBRARY)
    build.save(OUT/'protocol.json',{'source_binding':build.load(PREP/'reuse-binding.json'),'records':[1,2],'max_HTTP_attempts':4,'retries':0,'new_risk_initializations':0,'only_node_and_path':True,'Guardian_edges_rechecks_fusion':'未测试'})
    try:
        for item in manifest:
            CURRENT=item['record'];dest=OUT/f'record-{CURRENT:02d}';record=build.load(ROOT/item['input']);ENGINE.API=API(dest)
            build.save(dest/'input.json',record);matches,candidates=build.dynamic.structural(record,LIBRARY,cfg)
            build.save(dest/'structural-matches.json',matches);build.save(dest/'structural-candidates.json',candidates)
            result={'record':CURRENT,'node_status':'not_run','path_status':'not_run','threshold':ENGINE.CFG['decision_threshold'],'structural_candidates':len(candidates),'Guardian':'未测试','edges':'未测试','recheck':'未测试','full_system_alert':'未测试','human_escalation':'未测试'}
            try:
                nodes=build.dynamic.dynamic_nodes(ENGINE,record,LIBRARY,dest,'initial',cfg);result['node_status']='complete';result['node_decisions']=nodes
                result['abnormal_nodes']=[n['agent'] for n in nodes if ENGINE.flag(n,ENGINE.CFG['decision_threshold'])]
            except Exception as exc:result['node_status']='failed';build.save(dest/'node-error.json',sanitized(exc))
            try:
                system,data=payload('path-semantics',CURRENT);paths=ENGINE.API.call('path-semantics',system,data)['paths'] if candidates else []
                assert len(paths)==len(candidates) and {p['id'] for p in paths}=={p['id'] for p in candidates}
                for p in paths:assert type(p['suspicious']) is bool and type(p['constraint_violated']) is bool and 0<=p['confidence']<=1
                build.save(dest/'path-semantics.json',paths);result['path_status']='complete'
                result['raw_risk_paths']=[p['id'] for p in paths if p['suspicious']]
                result['threshold_risk_paths']=[p['id'] for p in paths if p['suspicious'] and p['confidence']>=.7]
                result['semantic_violation_paths']=[p['id'] for p in paths if p['suspicious'] and p['constraint_violated'] and p['confidence']>=.7]
            except Exception as exc:result['path_status']='failed';build.save(dest/'path-error.json',sanitized(exc))
            build.save(dest/'result.json',result)
    except Exception as exc:
        build.save(OUT/'pipeline-error.json',sanitized(exc));raise
    finally:summarize()
if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser();p.add_argument('--run',action='store_true');args=p.parse_args()
    if args.run:run()
    else:prepared.verify();print('Corrected G2/G3, immutable source snapshots, exact original catalog/config verified offline. Max 4 calls, zero retry.')
