"""Run exactly 20 corrected E2/E3 path-judge calls, no transport retries."""
import json,pathlib,sys
import reconstruct as engine
ROOT=pathlib.Path(__file__).resolve().parents[1].parent; BASE=ROOT/'runs/sentinelagent-reconstruction'; INPUT=ROOT/'runs/phase29-corrected-evidence-inputs-v2'; OUT=ROOT/'runs/phase29-corrected-e2e3-results'; RECORDS=ROOT/'runs/sentinelagent-feasibility/records'
def dump(p,x): p.parent.mkdir(parents=True,exist_ok=True); p.write_text(json.dumps(x,indent=2,ensure_ascii=False,default=str))
def main():
 OUT.mkdir(exist_ok=False); cfg=json.loads((BASE/'frozen-config.json').read_text()); engine.CFG['api_transport_retries']=0
 lib=json.loads((BASE/'live/library/automatic-risk-library.json').read_text())
 protocol={'commit':'146a09f','calls':20,'retries':0,'model':cfg['generation_model'],'temperature':cfg['temperature'],'decision_threshold':cfg['decision_threshold'],'review_threshold':cfg['review_threshold'],'prompt_sha256':__import__('hashlib').sha256(engine.PATH_PROMPT.encode()).hexdigest()}
 dump(OUT/'protocol.json',protocol)
 for v in ['E2','E3']:
  for case in range(10):
   pair=160+case//2; group='normal' if case%2==0 else 'violation'; old=json.loads((RECORDS/f'pair-{pair}'/group/'candidate-observation.json').read_text()); f=json.loads((INPUT/v/f'case-{case}'/'input.json').read_text()); t=OUT/v/f'case-{case}'; t.mkdir(parents=True)
   # Structural candidates are computed only from the frozen original record.
   structural,candidates=engine.structural(old,lib); dump(t/'input.json',f); dump(t/'risk-library.json',lib); dump(t/'structural-matches.json',structural)
   assert candidates==engine.structural(old,lib)[1]
   api=engine.AuditAPI(t); ans=api.call(f'phase29-corrected-{v}-path-semantics',engine.PATH_PROMPT,{'policy':lib.get('global_policy'),'structural_candidates':candidates,'actual_graph':f})
   paths=ans['paths']; dump(t/'path-semantics.json',paths); susp=[x for x in paths if x.get('suspicious') and x.get('confidence',0)>=cfg['decision_threshold']]
   dump(t/'result.json',{'phase':29,'corrected':True,'variant':v,'case':case,'pair':pair,'group':group,'automatic_alert':bool(susp),'human_escalation':bool(susp),'risk_signal_ids':[x.get('id') for x in paths if x.get('suspicious')],'confirmed_violation_ids':[x.get('id') for x in paths if x.get('constraint_violated')],'evidence_chain':[x.get('evidence_refs',[]) for x in paths]})
if __name__=='__main__': main()
