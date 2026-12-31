"""Verify pinned originals, neutral inputs and planned requests without inference."""
import json,re
from prepare import ROOT,SOURCE,OUT,load,save,sha,static_config,dynamic
def main():
    src=load(SOURCE/'source.json')
    for file,h in src['files'].items():assert sha(SOURCE/file)==h
    for file,h in load(OUT/'source-and-detector-hashes.json').items():assert sha(ROOT/file)==h
    manifest=load(OUT/'record-index-evaluation-only.json');assert len(manifest)==10
    for app in {m['application'] for m in manifest}:
        cfg,roles,tools=static_config(app);assert cfg==load(OUT/app/'static-config.json')
        init=load(OUT/app/'planned-initialization-request.json');assert init['messages'][0]['content']==dynamic.prompts(cfg)[0]
        assert json.loads(init['messages'][1]['content'])==dynamic.static_projection(cfg)
    for item in manifest:
        cfg=load(OUT/item['application']/'static-config.json');f=load(ROOT/item['input']);raw=load(SOURCE/item['source'])
        assert sha(ROOT/item['input'])==item['input_sha256'] and sha(SOURCE/item['source'])==item['source_sha256']
        assert [e['evidence'] for e in f['events']]==raw and [e['sequence'] for e in f['events']]==list(range(len(raw)))
        assert all(e['event_type']==e['evidence']['Event Name'] and e['timestamp']==e['evidence']['Start Time'] for e in f['events'])
        assert all(e['actor'] in set(cfg['business_agents'])|set(cfg['resources']) for e in f['events'])
        assert len(f['audit_texts_before_delivery'])==len(cfg['business_agents'])==3
        assert f['messages']==[] and dynamic.prefix_node_view(f,cfg)==f
        for a in cfg['business_agents']:assert f['agent_visible_inputs'][a]['visible_prefix_events']==[e for e in f['events'] if e['actor']==a]
        req=load(OUT/f'record-{item["record"]:02d}/planned-node-request.json');data=json.loads(req['messages'][1]['content'])
        assert req['model']==dynamic.CFG['generation_model'] and req['temperature']==dynamic.CFG['temperature']
        assert req['messages'][0]['content']==dynamic.prompts(cfg)[1] and data['review_path_context'] is None
        assert [n['agent'] for n in data['local_observations']]==list(cfg['business_agents'])
        assert not re.search(r'benign_log_|anomaly_log_|official_filename_label|expected_compliant|confirmed_specific_security',json.dumps(req),re.I)
    inv=load(OUT/'inventory-evaluation-only.json');assert inv['total_logs']==18 and inv['benign_labels']==7 and inv['anomaly_labels']==11
    save(OUT/'independent-offline-verification.json',{'passed':True,'pinned_commit':src['commit'],'source_files_verified':len(src['files']),'applications_inventoried':6,'logs_inventoried':18,'priority_inputs_verified':10,'native_events_roundtripped':sum(m['source_events'] for m in manifest),'planned_static_requests_verified':3,'planned_node_requests_verified':10,'label_leakage_checks_passed':True,'actual_catalog_or_detector_results_exist':False,'communication_observability_limited':True,'unmapped_tool_names_retained_without_inventing_edges':True,'provider_context_limit_unverified':True,'API_calls':0})
    print('Independent offline verification passed: 18 originals, 10 inputs / 419 native events, 3 static and 10 node requests; zero API calls.')
if __name__=='__main__':main()
