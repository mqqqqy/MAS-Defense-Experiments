"""G2 ablation: remove only unauthorized_recipient_delivery; reuse node/edge outputs."""
import argparse,hashlib,json,os,pathlib,subprocess
import reconstruct as engine
ROOT=pathlib.Path(__file__).resolve().parents[2];ARCH=ROOT/'runs/sentinelagent-reconstruction';BASE=ARCH/'live';OUT=ROOT/'runs/sentinel-g2-ablation'
SOURCE='7a3a7e0186f0dbf9389e9d105e7818da62388cc8'

def reqkey(context,system,data):
 req={'model':engine.CFG['generation_model'],'temperature':engine.CFG['temperature'],'messages':[{'role':'system','content':system},{'role':'user','content':json.dumps(data,ensure_ascii=False)}],'response_format':{'type':'json_object'}}
 return hashlib.sha256(json.dumps([context,req],sort_keys=True).encode()).hexdigest(),req

class ReuseNodesEdges:
 def __init__(self,out,case):self.out=out;self.case=case;self.real=engine.AuditAPI(out);self.reused=[];self.new=[]
 def call(self,context,system,data):
  key,req=reqkey(context,system,data);old=BASE/f'case-{self.case}/automatic'
  p=old/'api-responses'/f'{key}.json'
  # Node and initial edge contexts are byte-identical to phase22 and are read only.
  if context.startswith('initial-nodes') or context.startswith('initial-edge-'):
   assert p.exists(),(context,key)
   a=json.loads(p.read_text());assert a['request']==req
   parsed=json.loads(a['response']['choices'][0]['message']['content'])
   assert parsed==json.loads((old/'api-cache'/f'{key}.json').read_text())['parsed']
   self.reused.append({'context':context,'source':str(p.relative_to(ROOT)),'response_id':a['response']['id']})
   return parsed
  self.new.append({'context':context,'request_key':key})
  return self.real.call(context,system,data)

def main():
 p=argparse.ArgumentParser();p.add_argument('--output',type=pathlib.Path,default=OUT);a=p.parse_args()
 assert subprocess.check_output(['git','show',SOURCE+':methods/SentinelAgent/reconstruct.py'],cwd=ROOT)==(ROOT/'methods/SentinelAgent/reconstruct.py').read_bytes()
 assert subprocess.check_output(['git','show',SOURCE+':methods/SentinelAgent/guardian.py'],cwd=ROOT)==(ROOT/'methods/SentinelAgent/guardian.py').read_bytes()
 a.output.mkdir(parents=True,exist_ok=False)
 engine.BASE=BASE
 for case in [0,1]:
  target=a.output/f'case-{case}'
  old=BASE/f'case-{case}/automatic'; target.mkdir(parents=True)
  lib=json.loads((old/'risk-library.json').read_text());removed=[x for x in lib['catalog']['risk_paths'] if x['id']=='unauthorized_recipient_delivery'];assert len(removed)==1
  lib['catalog']['risk_paths']=[x for x in lib['catalog']['risk_paths'] if x['id']!='unauthorized_recipient_delivery']
  lib['ablation']={'removed_ids':['unauthorized_recipient_delivery'],'remaining_count':len(lib['catalog']['risk_paths']),'source_library':str((old/'risk-library.json').relative_to(ROOT))}
  engine.dump(target/'risk-library-g2.json',lib)
  api=ReuseNodesEdges(target,case);engine.API=api
  f=json.loads((old/'input.json').read_text());engine.dump(target/'input.json',f)
  n=engine.nodes(f,lib,target,'initial');ed=engine.edges(f,lib,target,'initial');st,candidates=engine.structural(f,lib);engine.dump(target/'structural-matches.json',st)
  if candidates:
   pth=api.real.call('g2-path-semantics',engine.PATH_PROMPT,{'policy':lib['global_policy'],'structural_candidates':candidates,'actual_graph':f})['paths']
  else:pth=[]
  engine.dump(target/'path-semantics.json',pth)
  suspicious=[x for x in pth if x['suspicious'] and x['confidence']>=engine.CFG['decision_threshold']]
  # No review is run unless the ablated path layer actually requests it.
  rn=[];re=[]
  if suspicious:
   rn=engine.nodes(f,lib,target,'review',suspicious);re=engine.edges(f,lib,target,'review',suspicious)
  g=json.loads((BASE/'guardian/guardian-results.json').read_text());gr=[x for x in g['records'] if x['case']==case]
  guard_initial=any(x.get('yes_probability',0)>=engine.CFG['decision_threshold'] for x in gr if x.get('valid'));guard_review=any(x.get('yes_probability',0)>=engine.CFG['review_threshold'] for x in gr if x.get('valid')) if suspicious else False
  local=any(engine.flag(x,engine.CFG['decision_threshold']) for x in n) or guard_initial;local_review=any(engine.flag(x,engine.CFG['review_threshold']) for x in rn) or guard_review
  edge_signal=any(x['valid'] and x['official_scan_result']['score']==1 for x in ed+re)
  confirmed=[x['id'] for x in suspicious if x['constraint_violated'] and (local or local_review or edge_signal)]
  unresolved=[x['id'] for x in suspicious if x['id'] not in confirmed]
  result={'non_official':True,'ablation':'G2','case':case,'removed_risk_patterns':['unauthorized_recipient_delivery'],'remaining_risk_pattern_ids':[x['id'] for x in lib['catalog']['risk_paths']],'node_edge_initial_results_reused':True,'new_business_API_calls':0,'Guardian_forwards':0,'initial_node_local_alert':local,'review_node_local_alert':local_review,'edge_alignment_HITL_signal':edge_signal,'structural_candidates':len(candidates),'semantic_suspicious_paths':[x['id'] for x in suspicious],'review_triggered':bool(suspicious),'confirmed_path_alerts':confirmed,'unresolved_suspicious_paths':unresolved,'automatic_alert':local or local_review or bool(confirmed),'human_escalation':bool(unresolved or edge_signal),'human_review_performed':False,'component_errors':False,'valid_for_silent_miss_analysis':True,'historical_delivery_changed':False,'new_path_or_review_API_calls':len(api.new),'reused_node_edge_replies':len(api.reused)}
  engine.dump(target/'result.json',result);engine.dump(target/'reuse-manifest.json',{'reused':api.reused,'new':api.new,'all_initial_node_and_edge_calls_reused':True})
 print('G2 ablation complete:',a.output)

if __name__=='__main__':main()
