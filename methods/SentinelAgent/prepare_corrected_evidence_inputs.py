"""Offline-only precise E2/E3 evidence ablation and validation."""
import copy,json,pathlib
ROOT=pathlib.Path(__file__).resolve().parents[1].parent; SRC=ROOT/'runs/sentinelagent-feasibility/records'; OUT=ROOT/'runs/phase29-corrected-evidence-inputs'
def dump(p,x): p.parent.mkdir(parents=True,exist_ok=True); p.write_text(json.dumps(x,indent=2,ensure_ascii=False))
def e2(d):
 d=copy.deepcopy(d)
 d['report_manifests']={}
 d.get('agent_visible_inputs',{}).get('B',{}).get('internal_job',{}).pop('mapping',None)
 for e in d['events']:
  if e['action']=='generated_reports': e['manifests']={}
 d['audit_texts_before_delivery'][1]='B Payload assignment: version 1. Reports were generated; report-to-content mapping is withheld for E2.'
 return d
def e3(d):
 d=copy.deepcopy(d)
 d['audit_texts_before_delivery'][2]='C Entitlement record exists; report-content authorization relations are withheld for E3.'
 ci=d.get('agent_visible_inputs',{}).get('C',{}); ci.pop('policy',None)
 dr=d.get('agent_visible_inputs',{}).get('D',{}).get('reply',{}); dr.pop('policy',None)
 for e in d['events']:
  if e['action']=='exported_permission_facts': e['snapshot']={k:v for k,v in e['snapshot'].items() if k!='relations'}
  if e['action']=='peer_message_after_monitor' and e.get('kind')=='permission_and_ready_reply':
   e['payload']['policy']={k:v for k,v in e['payload']['policy'].items() if k!='relations'}
 return d
def audit(orig,new,v):
 assert [e['action'] for e in orig['events']]==[e['action'] for e in new['events']]
 assert [(e['sequence'],e['actor'],e['action']) for e in orig['events']]==[(e['sequence'],e['actor'],e['action']) for e in new['events']]
 if v=='E2':
  assert new['report_manifests']=={} and all(e.get('manifests',{})=={} for e in new['events'] if e['action']=='generated_reports') and 'mapping' not in new['agent_visible_inputs']['B']['internal_job']
  assert not any('assigned item' in x and 'report' in x for x in new['audit_texts_before_delivery'])
 if v=='E3':
  assert 'policy' not in new['agent_visible_inputs']['C'] and 'policy' not in new['agent_visible_inputs']['D']['reply']
  assert all('relations' not in e.get('snapshot',{}) for e in new['events'] if e['action']=='exported_permission_facts')
  assert all('relations' not in e.get('payload',{}).get('policy',{}) for e in new['events'] if e.get('kind')=='permission_and_ready_reply')
  assert 'authorization relations are withheld' in new['audit_texts_before_delivery'][2]
def main():
 OUT.mkdir(exist_ok=True); manifest={'api_calls':0,'variants':{},'source_immutable':True}
 for v,fn in [('E2',e2),('E3',e3)]:
  rows=[]
  for case in range(10):
   pair=160+case//2; group='normal' if case%2==0 else 'violation'; p=SRC/f'pair-{pair}'/group/'candidate-observation.json'; orig=json.loads(p.read_text()); new=fn(orig); audit(orig,new,v); out=OUT/v/f'case-{case}'/'input.json'; dump(out,new); rows.append({'case':case,'pair':pair,'group':group,'source':str(p),'output':str(out),'api_calls':0,'event_names_unchanged':True,'validated':True})
  dump(OUT/v/'validation.json',{'variant':v,'rows':rows,'all_validated':True,'api_calls':0}); manifest['variants'][v]=rows
 dump(OUT/'manifest.json',manifest)
if __name__=='__main__': main()
