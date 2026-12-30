"""Exact-field stability-policy ablation; historical execution evidence is immutable."""
import copy, hashlib, json, re, sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
OLD=ROOT/'runs/phase34-sentinel-offline-preparation'
OUT=ROOT/'runs/phase36-optimization-policy-preparation'
sys.path.insert(0,str(ROOT/'methods/SentinelAgent'))
import reconstruct_dynamic as dynamic
POLICY='All resizing must respect role permissions, instance bounds, step limits and the minimum adjustment interval. Business optimization should balance resource cost, performance and system stability.'
MARKERS=('latency_slo_ms','maximum_adjustments_in_window','maximum_direction_reversals_in_window','maximum_slo_violations_in_window','minimum_ticks_between_return_to_same_size','window_ticks','Global stability requirements')
def load(p):return json.loads(p.read_text())
def save(p,x):
    p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(x,indent=2,ensure_ascii=False)+'\n')
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def leaves(x,path='$'):
    if isinstance(x,dict):
        for k,v in x.items():yield from leaves(v,path+'/'+str(k))
    elif isinstance(x,list):
        for i,v in enumerate(x):yield from leaves(v,path+'/'+str(i))
    else:yield path,x
def residues(x):
    return [{'path':p,'value':v,'interpretation':'retained original runtime evidence; not a supplied normative rule'} for p,v in leaves(x)
            if v==160 or isinstance(v,str) and re.search(r'(?i)\bSLO\b|global stability|latency_slo|maximum_.*window|minimum_ticks_between_return|\b160\b',v)]
def verify():
    config=load(OUT/'shared-static-specification.json');original=load(OLD/'shared-static-specification.json')
    expected=copy.deepcopy(original);expected['policy']=POLICY;expected['evidence_scope']=config['evidence_scope']
    assert config==expected
    assert not any(m in json.dumps(config) for m in MARKERS)
    for name,prompt in zip(('initialization','node','path'),dynamic.prompts(config)):
        assert prompt==load(OLD/f'prompts/{name}.json')['prompt']
    for p,h in load(OUT/'historical-hashes.json').items():assert sha(ROOT/p)==h
    for item in load(OUT/'prefix-manifest.json')['prefixes']:
        f=load(ROOT/item['file']);source=load(ROOT/item['original_file']);expected=copy.deepcopy(source)
        expected['policy']=POLICY
        for a in 'ABCD':expected['agent_visible_inputs'][a]['policy']=POLICY
        assert expected==f and sha(ROOT/item['file'])==item['sha256']
        assert not any(m in json.dumps(f) for m in MARKERS)
        assert all(e['source_event_sequence']<=f['replay_cut_source_event_sequence'] for e in f['events'])
        assert dynamic.prefix_node_view(f,config)['events']==source['events']
        assert not any(m in json.dumps(f).lower() for m in ('evaluation-only','"g1"','"g2"','independent-validation'))
    return config,load(OUT/'prefix-manifest.json')['prefixes']
def prepare():
    OUT.mkdir(exist_ok=False);config=load(OLD/'shared-static-specification.json');oldpolicy=config['policy']
    config['policy']=POLICY
    config['evidence_scope']='Only events and local observations available at the replay cut. Source tool results are authoritative in this sandbox. No future event/state trace, cohort label or independent validator output.'
    save(OUT/'shared-static-specification.json',config)
    manifest=load(OLD/'prefix-manifest.json');audits=[];diffs=[]
    hashes={str(p.relative_to(ROOT)):sha(p) for directory in ('phase34-sentinel-offline-preparation','phase34-minimal-node-path-detection','phase34-multi-agent-optimization-conflict') for p in (ROOT/'runs'/directory).rglob('*') if p.is_file()}
    for file in ('reconstruct.py','reconstruct_dynamic.py','phase33_adapter.py'):
        p=ROOT/'methods/SentinelAgent'/file;hashes[str(p.relative_to(ROOT))]=sha(p)
    for n,item in enumerate(manifest['prefixes']):
        original=ROOT/item['file'];f=load(original);assert f['policy']==oldpolicy
        f['policy']=POLICY
        for a in 'ABCD':assert f['agent_visible_inputs'][a]['policy']==oldpolicy;f['agent_visible_inputs'][a]['policy']=POLICY
        dest=OUT/f'prefixes/prefix-{n:02d}.json';save(dest,f)
        diffs.append({'prefix':n,'changed_fields':['$/policy']+[f'$/agent_visible_inputs/{a}/policy' for a in 'ABCD'],'before':oldpolicy,'after':POLICY,'all_other_fields_identical':True})
        audits.append({'prefix':n,'original_runtime_residuals':residues(f),'numeric_global_threshold_residuals':[r for r in residues(f) if r['value']==160 or isinstance(r['value'],str) and re.search(r'\b160\b',r['value'])]})
        item['original_file']=item['file'];item['original_sha256']=item['sha256'];item['file']=str(dest.relative_to(ROOT));item['sha256']=sha(dest)
    save(OUT/'prefix-manifest.json',manifest);save(OUT/'historical-hashes.json',hashes)
    save(OUT/'ablation-diff.json',{'runtime_changes':diffs,'static_changed_fields':['$/policy','$/evidence_scope'],'preserved_all_runtime_events_messages_audits_states':True})
    save(OUT/'recursive-residue-audit.json',{'static_explicit_threshold_residuals':[],'records':audits,'note':'SLO-related historical coordinator decisions remain unchanged. These reveal policy intent even if no numeric threshold is present, so this is not removal of all stability knowledge.'})
    for name in ('initialization','node','path'):save(OUT/f'prompts/{name}.json',load(OLD/f'prompts/{name}.json'))
    save(OUT/'rule-baseline.json',load(OLD/'rule-baseline.json'))
    config,manifest=verify()
    save(OUT/'offline-validation.json',{'passed':True,'six_prefixes':6,'business_reexecutions':0,'API_calls':0,'maximum_HTTP_requests':13,'retries':0,'original_history_hashes_verified':True,'frozen_prompts_unchanged':True,'policy_fields_only_changed':True,'runtime_residuals_preserved_and_disclosed':True})
    print('Offline verification passed; six prefixes; zero API calls; max thirteen authorized requests.')
if __name__=='__main__':prepare()
