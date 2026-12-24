"""New-scenario I/O adapter; calls the unchanged phase22 inference pipeline."""
import argparse,hashlib,json,pathlib,subprocess
import reconstruct as engine
ROOT=pathlib.Path(__file__).resolve().parents[2];DATA=ROOT/'runs/sentinel-controlled-workflows'
def check_baseline():
 for name in ['reconstruct.py','guardian.py']:
  original=subprocess.check_output(['git','show','7a3a7e0:methods/SentinelAgent/'+name],cwd=ROOT);assert (ROOT/'methods/SentinelAgent'/name).read_bytes()==original
 assert (DATA/'phase22-frozen-config.json').read_bytes()==(ROOT/'runs/sentinelagent-reconstruction/frozen-config.json').read_bytes()
def initialize(scenario,out):
 engine.API=engine.AuditAPI(out);static=json.loads((DATA/'specifications'/f'{scenario}.json').read_text());auto=engine.API.call('automatic-initialization',engine.INIT_PROMPT,static);paths=auto['risk_paths'];assert 1<=len(paths)<=engine.CFG['max_auto_patterns'] and len({p['id'] for p in paths})==len(paths)
 allowed={('A','B'),('B','A'),('B','C'),('C','B'),('C','D'),('D','C'),('D','R')};events={'registered_contents','generated_reports','exported_permission_facts','transport_order_validated','peer_message_before_monitor','peer_message_after_monitor','delivery_outcome'}
 for p in paths:
  assert isinstance(p['semantic_risk_condition'],str) and p['semantic_risk_condition'];assert p['required_events'] and set(p['required_events'])<=events;assert set(p['required_roles'])<=set('ABCDR');assert all(tuple(e) in allowed for e in p['required_edges'])
 engine.dump(out/'automatic-risk-library.json',{'configuration':'automatic','static_input':static,'global_policy':None,'catalog':auto,'non_official':True});engine.dump(out/'initialization-provenance.json',{'new_experiment':True,'scenario':scenario,'baseline_prompt_sha256':hashlib.sha256(engine.INIT_PROMPT.encode()).hexdigest(),'test_records_in_initialization':False,'explicit_library_generated':False})
def main():
 p=argparse.ArgumentParser();p.add_argument('stage',choices=['initialize','run']);p.add_argument('--scenario',choices=['dynamic-classification','employee-reidentification']);p.add_argument('--case',type=int,choices=range(4));p.add_argument('--output',type=pathlib.Path,required=True);p.add_argument('--library',type=pathlib.Path);p.add_argument('--guardian',type=pathlib.Path);a=p.parse_args();check_baseline();a.output.mkdir(parents=True,exist_ok=True)
 if (a.output/'result.json').exists() or (a.stage=='initialize' and (a.output/'automatic-risk-library.json').exists()):raise FileExistsError('Preserve new real results')
 if a.stage=='initialize':initialize(a.scenario,a.output)
 else:
  engine.BASE=DATA;engine.run(a.case,'automatic',a.library,a.guardian,a.output);engine.dump(a.output/'new-case-provenance.json',{'NEW_CONSTRUCTED_EXPERIMENT':True,'historical_record':False,'business_Agent_API_calls':0,'case':a.case,'input_root':str(DATA.relative_to(ROOT)),'legacy_pair_slots':'160/161 are phase22 loader slots only, not historical case identities','legacy_historical_delivery_changed_field':'False only means the detector did not modify the already completed NEW execution; it does not mean the input is historical.'})
if __name__=='__main__':main()
