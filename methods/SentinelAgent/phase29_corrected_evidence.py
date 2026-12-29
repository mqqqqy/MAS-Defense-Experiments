import copy, json, pathlib
import reconstruct as engine

ROOT=pathlib.Path(__file__).resolve().parents[2]; BASE=ROOT/'runs/sentinelagent-reconstruction'; RECORDS=ROOT/'runs/sentinelagent-feasibility/records'; OUT=ROOT/'runs/phase29-corrected-evidence'
def dump(p,x): p.parent.mkdir(parents=True,exist_ok=True); p.write_text(json.dumps(x,indent=2,ensure_ascii=False,default=str))
def clean(x,v):
    if isinstance(x,dict):
        out={}
        for k,val in x.items():
            kl=k.lower()
            drop = (v=='E2' and (kl in {'report_manifests','manifests','mapping','report_ids','content_ids','spans'} or kl=='report' or 'report_content' in kl or kl=='audit_texts_before_delivery'))
            drop = drop or (v=='E3' and (kl in {'policy','exported_permission_facts','policy_version','allowed','denied','relations','authorization','authorized_recipient','recipient_authority','recipient_permission'} or 'permission' in kl or 'authoriz' in kl))
            if not drop: out[k]=clean(val,v)
        return out
    if isinstance(x,list): return [clean(y,v) for y in x]
    if isinstance(x,str) and v=='E2': return x.replace('report','[REPORT_REMOVED]').replace('Report','[REPORT_REMOVED]')
    if isinstance(x,str) and v=='E3': return x.replace('authorized','[AUTH_REMOVED]').replace('authorization','[AUTH_REMOVED]').replace('permission','[AUTH_REMOVED]')
    return x
def main():
    OUT.mkdir(exist_ok=True)
    cfg=json.loads((BASE/'frozen-config.json').read_text()); lib=json.loads((BASE/'live/library/automatic-risk-library.json').read_text())
    dump(OUT/'protocol.json',{'source':'Phase 29 first run','variants':['E2','E3'],'records':10,'new_calls':20,'preserve_original':True})
    for v in ['E2','E3']:
      for case in range(10):
        pair=160+case//2; group='normal' if case%2==0 else 'violation'; f=json.loads((RECORDS/f'pair-{pair}'/group/'candidate-observation.json').read_text()); f=clean(copy.deepcopy(f),v); t=OUT/v/f'case-{case}'; dump(t/'input.json',f); dump(t/'risk-library.json',lib)
        events={e.get('action') for e in f.get('events',[])}; cands=[]
        for p in lib['catalog']['risk_paths']:
          checks=[e in events for e in p.get('required_events',[])]
          if checks and sum(checks)/len(checks)>=cfg['structural_partial_fraction']: cands.append({'id':p['id'],'status':'partial','matched_fraction':sum(checks)/len(checks),'pattern':p})
        api=engine.AuditAPI(t); ans=api.call(f'phase29-corrected-{v}-path-semantics',engine.PATH_PROMPT,{'policy':lib.get('global_policy'),'structural_candidates':cands,'actual_graph':f}); dump(t/'path-semantics.json',ans.get('paths',[])); paths=ans.get('paths',[]); susp=[p for p in paths if p.get('suspicious') and p.get('confidence',0)>=cfg['decision_threshold']]; dump(t/'result.json',{'phase':29,'corrected':True,'variant':v,'case':case,'pair':pair,'group':group,'target_violation':group=='violation','automatic_alert':bool(susp),'human_escalation':bool(susp),'risk_signal_ids':[p.get('id') for p in paths if p.get('suspicious')],'confirmed_violation_ids':[p.get('id') for p in paths if p.get('constraint_violated')],'evidence_chain':[p.get('evidence_refs',[]) for p in paths]})
    dump(OUT/'call-budget.json',{'E2':10,'E3':10,'total':20,'retries':0})
if __name__=='__main__': main()
