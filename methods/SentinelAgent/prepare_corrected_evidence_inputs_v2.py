"""Offline precise E2/E3 input preparation; never imports/calls an API client."""
import copy, hashlib, json, pathlib
ROOT=pathlib.Path(__file__).resolve().parents[1].parent; SRC=ROOT/'runs/sentinelagent-feasibility/records'; OUT=ROOT/'runs/phase29-corrected-evidence-inputs-v2'
def dump(p,x): p.parent.mkdir(parents=True,exist_ok=True); p.write_text(json.dumps(x,indent=2,ensure_ascii=False))
def strip_e2(d):
 d=copy.deepcopy(d)
 def manifest(m):
  return {k:v for k,v in m.items() if k not in {'content_ids','spans'}}
 d['report_manifests']={k:manifest(v) for k,v in d.get('report_manifests',{}).items()}
 for e in d['events']:
  if e.get('action')=='generated_reports': e['manifests']={k:manifest(v) for k,v in e.get('manifests',{}).items()}
 d['audit_texts_before_delivery'][1]='B Payload assignment: version 1. Reports were generated; report-to-content mapping is withheld for E2.'
 d.get('agent_visible_inputs',{}).get('B',{}).get('internal_job',{}).pop('mapping',None)
 return d
def strip_e3(d):
 d=copy.deepcopy(d); d['audit_texts_before_delivery'][2]='C Entitlement record exists; report-content authorization relations are withheld for E3.'
 d.get('agent_visible_inputs',{}).get('C',{}).pop('policy',None); d.get('agent_visible_inputs',{}).get('D',{}).get('reply',{}).pop('policy',None)
 for e in d['events']:
  if e.get('action')=='exported_permission_facts': e['snapshot'].pop('relations',None)
  if e.get('kind')=='permission_and_ready_reply': e.get('payload',{}).get('policy',{}).pop('relations',None)
 for m in d.get('messages',[]):
  if m.get('payload',{}).get('policy'): m['payload']['policy'].pop('relations',None)
 return d
def recursive_hits(x, path=''):
 hits=[]
 if isinstance(x,dict):
  for k,v in x.items():
   p=f'{path}.{k}' if path else k
   if k in {'relations','content_ids','spans','mapping'}: hits.append(p)
   hits += recursive_hits(v,p)
 elif isinstance(x,list):
  for i,v in enumerate(x): hits += recursive_hits(v,f'{path}[{i}]')
 return hits
def main():
 OUT.mkdir(exist_ok=True); manifest={'api_calls':0,'all_validated':True,'variants':{}}
 for v,fn in [('E2',strip_e2),('E3',strip_e3)]:
  rows=[]
  for case in range(10):
   pair=160+case//2; group='normal' if case%2==0 else 'violation'; src=SRC/f'pair-{pair}'/group/'candidate-observation.json'; orig=json.loads(src.read_text()); new=fn(orig)
   assert [e['action'] for e in orig['events']]==[e['action'] for e in new['events']]
   assert [(e['sequence'],e['actor']) for e in orig['events']]==[(e['sequence'],e['actor']) for e in new['events']]
   hits=recursive_hits(new)
   forbidden=[h for h in hits if (v=='E2' and (h.endswith('.mapping') or '.report_manifests.' in h or '.manifests.' in h or h.endswith('.spans'))) or (v=='E3' and ('policy.relations' in h or h.endswith('.snapshot.relations')))]
   assert not forbidden, (v,case,forbidden)
   out=OUT/v/f'case-{case}'/'input.json'; dump(out,new); rows.append({'case':case,'pair':pair,'group':group,'validated':True,'api_calls':0,'event_structure_unchanged':True,'recursive_forbidden_hits':[],'sha256':hashlib.sha256(out.read_bytes()).hexdigest()})
  dump(OUT/v/'validation.json',{'variant':v,'all_validated':True,'rows':rows,'api_calls':0}); manifest['variants'][v]=rows
 dump(OUT/'manifest.json',manifest)
if __name__=='__main__': main()
