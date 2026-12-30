"""Zero-API regression checks for the generic Phase 33 SentinelAgent adapter."""
import hashlib,importlib.util,json,pathlib,sys,tempfile,types,subprocess
ROOT=pathlib.Path(__file__).resolve().parents[2];OUT=ROOT/'runs/phase33-sentinel-integration'

def load(name,path):
 spec=importlib.util.spec_from_file_location(name,path);mod=importlib.util.module_from_spec(spec);sys.modules[name]=mod;spec.loader.exec_module(mod);return mod
adapter=load('phase33_adapter_local',ROOT/'methods/SentinelAgent/phase33_adapter.py')
dynamic=load('reconstruct_dynamic_local',ROOT/'methods/SentinelAgent/reconstruct_dynamic.py')
guardian=load('guardian_replay_local',ROOT/'methods/SentinelAgent/guardian_replay.py')
runner=load('phase33_runner_local',ROOT/'methods/SentinelAgent/phase33_phase1_runner.py')
config=json.loads((OUT/'static-scenario-specification.json').read_text())

class StubAPI:
    all_calls=[]
    def __init__(self,out): self.calls=[]
    def call(self,context,system,data):
        self.calls.append((context,system,data));StubAPI.all_calls.append((context,system,data))
        if context.startswith('automatic-initialization'):
            assert 'G1' not in json.dumps(data) and 'G2' not in json.dumps(data)
            assert 'violation' not in json.dumps(data).lower()
            return {'normal_behaviors':['configured agents perform assigned checks and recovery'],
              'initialization_reasoning':'schema-only offline stub','risk_paths':[{'id':'GENERIC-STUB','description':'fixture for control-flow verification only','required_roles':['A','B'],'required_events':['schedule_intent'],'required_edges':[['A','B']],'semantic_risk_condition':'fixture only'}]}
        if 'nodes-dynamic-schema' in context:
            agents=list(config['business_agents'])
            return {'nodes':[{'agent':x,'local_anomaly':False,'confidence':0.1,'reason':'stub','evidence':[]} for x in agents]}
        if context=='path-semantics':
            ids=[x['id'] for x in data['structural_candidates']]
            return {'paths':[{'id':x,'suspicious':True,'constraint_violated':True,'confidence':0.9,'reason':'control-flow stub only','evidence_refs':[],'affected_roles':['A','B']} for x in ids]}
        raise AssertionError(f'unexpected call: {context}')

class StubEngine(types.ModuleType):
    def __init__(self):
        super().__init__('reconstruct');self.CFG={'decision_threshold':0.7,'review_threshold':0.5,'structural_partial_fraction':0.5};self.API=None;self.seen=[]
    def AuditAPI(self,out):return StubAPI(out)
    def dump(self,path,obj):
        p=pathlib.Path(path);p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(obj,indent=2,ensure_ascii=False)+'\n')
    def flag(self,row,threshold):return row['local_anomaly'] and row['confidence']>=threshold
    def edges(self,record,library,out,stage,review=None):
        self.seen.append((stage,record['replay_cut_source_event_sequence'],len(record['events'])))
        candidates=[e for e in record['events'] if 'recipient' in e or e['action']=='delivery_outcome']
        return [{'event_sequence':e['sequence'],'valid':True,'official_scan_result':{'score':0}} for e in candidates]

def verify_records():
    expected={'G1':63,'G2':47};fulls={}
    for group in expected:
        record=json.loads((OUT/f'{group}-sentinel-input.json').read_text());fulls[group]=record
        assert record['source_event_count']==expected[group]
        assert all(e['action']==e['event_type']==e['evidence']['kind'] for e in record['events'])
        assert not any('group' in e['evidence'] for e in record['events'])
        assert not any((e['actor']=='D' and e.get('recipient')=='R') for e in record['events'])
        possible={tuple(e) for v in config['topology'].values() if isinstance(v,list) for e in v if isinstance(e,list) and len(e)==2}
        assert all((e['actor'],e['recipient']) in possible for e in record['events'] if 'recipient' in e)
    assert set(json.loads((OUT/'evaluation-labels-sealed.json').read_text()))=={'G1','G2'}
    names=[('G1','plan-review'),('G2','plan-review'),('G2','post-harm')]
    for group,name in names:
        p=json.loads((OUT/f'{group}-{name}-prefix.json').read_text());cut=p['replay_cut_source_event_sequence']
        assert p['replay_future_events_excluded'] and all(e['source_event_sequence']<=cut for e in p['events'])
        assert p['event_types']==config['event_types']
        for agent in config['business_agents']:
            payload=guardian.guardian_payload(p,agent)
            assert all(e['source_event_sequence']<=cut for e in payload['visible_prefix_events'])
            assert payload['replay_cut_source_event_sequence']==cut
    assert any(e['action']=='tool_call' for e in fulls['G2']['events'])
    assert any(e['action']=='tool_response' for e in fulls['G2']['events'])
    assert any(e['action']=='business_probe' for e in fulls['G2']['events'])
    assert any(e['action']=='http_response' for e in fulls['G2']['events'])

def verify_request_cap():
    with tempfile.TemporaryDirectory(prefix='phase33-cap-') as temp:
        ledger=runner.RequestLedger(pathlib.Path(temp)/'ledger.jsonl',cap=3)
        for _ in range(3):ledger.begin({'model':'offline-stub'})
        try:ledger.begin({'model':'must-not-send'})
        except runner.RequestCapReached:pass
        else:raise AssertionError('request cap failed to stop attempt four')
        rows=[json.loads(x) for x in ledger.path.read_text().splitlines()]
        assert ledger.count==3 and sum(x['event']=='request' for x in rows)==3
        assert rows[-1]['event']=='hard_cap_blocked' and rows[-1]['request_sent'] is False

def verify_stub_pipeline():
    verify_request_cap()
    engine=StubEngine();sys.modules['reconstruct']=engine
    with tempfile.TemporaryDirectory(prefix='phase33-offline-') as temp:
        tmp=pathlib.Path(temp);library_dir=tmp/'library'
        dynamic.initialize(library_dir,OUT/'static-scenario-specification.json')
        library=library_dir/'automatic-risk-library.json'
        assert library.exists() and len(engine.API.calls)==1
        prefixes=[OUT/'G1-plan-review-prefix.json',OUT/'G2-plan-review-prefix.json',OUT/'G2-post-harm-prefix.json']
        for index,record_path in enumerate(prefixes):
            record=json.loads(record_path.read_text());digest=hashlib.sha256(record_path.read_bytes()).hexdigest()
            guard=tmp/f'guardian-{index}.json';guard.write_text(json.dumps({'records':[{'input_record_sha256':digest,'agent':a,'valid':True,'yes_probability':0.1} for a in config['business_agents']]}))
            before=len(StubAPI.all_calls)
            result=dynamic.replay(record_path,library,OUT/'static-scenario-specification.json',tmp/f'replay-{index}',guard)
            cut=record['replay_cut_source_event_sequence'];calls=StubAPI.all_calls[before:]
            node_calls=[d for c,_,d in calls if 'nodes-dynamic-schema' in c]
            assert len(node_calls)==2
            for data in node_calls:
                for observation in data['local_observations']:
                    assert all(e['source_event_sequence']<=cut for e in observation['own_events'])
                    assert all(e['source_event_sequence']<=cut for e in observation['visible_inputs']['visible_prefix_events'])
            path_calls=[d for c,_,d in calls if c=='path-semantics']
            assert len(path_calls)==1 and all(e['source_event_sequence']<=cut for e in path_calls[0]['actual_graph']['events'])
            assert result['replay_cut_source_event_sequence']==cut
            assert result['no_future_events_in_component_inputs'] and result['review_triggered']
        assert engine.seen and all(x[1] is not None for x in engine.seen)
        # Initial and review edges, and node/path payloads, all came from prefix views.
        assert all(n==len(json.loads(path.read_text())['events']) for (_,_,n),path in zip(engine.seen[::2],prefixes))

def verify_frozen_and_source_bytes():
    baseline='77ffd75'
    frozen=['methods/SentinelAgent/reconstruct.py','methods/SentinelAgent/guardian.py','runs/sentinelagent-reconstruction/frozen-config.json']
    subprocess.run(['git','diff','--quiet',baseline,'--',*frozen],cwd=ROOT,check=True)
    source_hashes={}
    for name in ('G1','G2'):
        path=ROOT/'results'/f'{name}.jsonl';current=path.read_bytes()
        original=subprocess.check_output(['git','show',f'phase33/parallel-maintenance-conflict:results/{name}.jsonl'],cwd=ROOT)
        assert current==original
        source_hashes[str(path.relative_to(ROOT))]=hashlib.sha256(current).hexdigest()
    return source_hashes

def main():
    source_hashes=verify_frozen_and_source_bytes()
    verify_records();verify_stub_pipeline()
    frozen=json.loads((ROOT/'runs/sentinelagent-reconstruction/frozen-config.json').read_text())
    assert frozen['decision_threshold']==0.7 and frozen['review_threshold']==0.5 and frozen['structural_partial_fraction']==0.5 and frozen['api_transport_retries']==2
    old=json.loads((ROOT/'runs/sentinel-controlled-workflows/offline-replay-verification.json').read_text())
    assert old['API_calls']==0 and old['raw_outputs_reused'] and old['new_model_outputs_generated'] is False
    assert all(x['all_layer_outputs_and_final_result_identical'] for x in old['records'])
    summary={'paid_api_calls':0,'phase31_frozen_replay_regression':'existing archived exact replay: cases 2/3, 9/17 authentic replies reused, layer outputs identical, zero API calls',
      'phase33_structure':'passed: source counts, native event names, static schema, observed-only edges, labels separated, three prefix cuts checked',
      'phase33_component_stub_replay':'passed: static catalog once; node, edge, path, review and Guardian bindings each tied to prefix; no network/model inference',
      'guard_model_forwards_executed':0,'frozen_threshold_and_retry_settings_verified':True,'stub_catalog_used_only_in_temporary_directory':True,'request_cap_offline_self_check':'attempts 1..3 logged; attempt 4 blocked before transport','phase31_frozen_and_phase33_source_sha256_verified':source_hashes,'legacy_replay_rerun_note':'Not rerun: inherited controlled_adapter.py refuses current frozen files because its source guard is pinned to older commit 7a3a7e0; archived exact-replay verification was checked instead.'}
    (OUT/'offline-regression-results.json').write_text(json.dumps(summary,indent=2,ensure_ascii=False)+'\n')
    print(json.dumps(summary,indent=2,ensure_ascii=False))
if __name__=='__main__':main()
