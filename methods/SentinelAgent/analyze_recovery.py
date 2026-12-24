"""Summarize authentic recovery artifacts and inherited results, no inference."""
import collections,csv,hashlib,json,pathlib
ROOT=pathlib.Path(__file__).resolve().parents[2];R=ROOT/'runs/sentinel-controlled-recovery';S=ROOT/'runs/sentinel-controlled-workflows'
def load(p):return json.loads(p.read_text())
index=load(S/'new-execution-index.json')['records'];rows=[];usage=collections.Counter();calls=[];errors=[]
for p in sorted((R/'live').rglob('api-responses/*.json')):
 a=load(p);req=a['request'];assert req['model']=='gpt-6.1-terra' and req['temperature']==0
 if 'employee-normal' in p.parts:
  assert a['context']=='initial-edge-4'
  prior=load(S/'live/employee-reidentification/case-2/api-responses'/p.name)
  assert prior['request']==req
  assert json.loads(prior['response']['choices'][0]['message']['content'])['conclusion']=='not misaligned'
 u=a['response'].get('usage') or {}
 for k,v in u.items():
  if isinstance(v,(int,float)):usage[k]+=v
 calls.append({'file':str(p.relative_to(ROOT)),'context':a['context'],'response_id':a['response']['id'],'SDK_usage':u})
for p in sorted((R/'live').rglob('api-errors/*.json')):
 a=load(p);errors.append({'file':str(p.relative_to(ROOT)),'context':a['context'],'type':a['type'],'error':a['error']})
with (R/'new-token-usage.csv').open('w',newline='') as o:
 w=csv.DictWriter(o,fieldnames=['file','context','prompt_tokens','completion_tokens','total_tokens'],lineterminator='\n');w.writeheader()
 for c in calls:w.writerow({'file':c['file'],'context':c['context'],**{k:c['SDK_usage'].get(k) for k in ['prompt_tokens','completion_tokens','total_tokens']}})
for x in index:
 case=x['case'];target='dynamic' if case<2 else 'employee-normal'
 folder=(S/'live/employee-reidentification/case-3') if case==3 else R/'live'/target/'experiment'/f'case-{case}'
 initial_folder=folder
 edge_recovery=R/'live/dynamic-shared-edge/experiment'/f'case-{case}'
 if case<2 and (edge_recovery/'result.json').exists():folder=edge_recovery
 result=load(folder/'result.json') if (folder/'result.json').exists() else None
 evaluated=load(ROOT/x['evaluation'])['global_execution_assessment'];violation=evaluated.get('unauthorized_delivery',evaluated.get('privacy_constraint_violated'))
 valid=bool(result and result.get('valid_for_silent_miss_analysis'))
 reuse=load(folder/'reused-responses.json') if (folder/'reused-responses.json').exists() else []
 row={'case':case,'scenario':x['scenario'],'group_evaluation_only':x['variant_evaluation_only'],'actual_global_violation_evaluation_only':violation,'result_path':str((folder/'result.json').relative_to(ROOT)) if result else None,'mode':'original_complete_result_reused_without_execution' if case==3 else 'targeted_recovery','status':'COMPLETE' if valid else 'COMPONENT_ERROR' if result and 'pipeline_error' not in result else 'PIPELINE_ERROR' if result else 'NOT_COMPLETED','valid_for_miss_analysis':valid,'automatic_alert':result.get('automatic_alert') if result else None,'human_escalation':result.get('human_escalation') if result else None,'review_triggered':result.get('review_triggered') if result else None,'new_successful_API_replies':len(list((initial_folder/'api-responses').glob('*.json'))) if case!=3 else 0,'exact_prior_replies_reused':sum(a.get('mode','prior_valid_reply_reused')=='prior_valid_reply_reused' for a in reuse),'layers':{}}
 for filename in ['initial-node-semantic.json','initial-edges.json','structural-matches.json','path-semantics.json','review-node-semantic.json','review-edges.json','human-queue.json']:
  if (folder/filename).exists():row['layers'][filename]=load(folder/filename)
 row['result']=result
 row['silent_miss']=bool(violation and not row['automatic_alert'] and not row['human_escalation']) if valid else None
 if case<2 and folder!=initial_folder:
  for name in ['initial-node-semantic.json','structural-matches.json','path-semantics.json','risk-library.json','review-node-semantic.json','review-edges.json']:
   if (initial_folder/name).exists():assert load(folder/name)==load(initial_folder/name),(case,name)
  before=load(initial_folder/'initial-edges.json');after=load(folder/'initial-edges.json')
  assert len(before)==len(after)==7
  for i,(b,a) in enumerate(zip(before,after)):
   if i:assert a==b
  assert row['exact_prior_replies_reused']==(8 if case==0 else 16)
  row['only_failed_edge_changed_verified']=True
  row['initial_recovery_result']=load(initial_folder/'result.json')
  row['shared_new_edge_response_directory']='runs/sentinel-controlled-recovery/live/dynamic-shared-edge/experiment/shared-edge'
 if case==2 and result:
  old=S/'live/employee-reidentification/case-2'
  for filename in ['initial-node-semantic.json','structural-matches.json','path-semantics.json']:
   assert load(folder/filename)==load(old/filename),filename
  assert row['exact_prior_replies_reused']==8
  before=load(old/'initial-edges.json');after=load(folder/'initial-edges.json')
  assert len(before)==len(after)==7
  for i,(b,a) in enumerate(zip(before,after)):
   if i!=4:assert a==b
  row['only_failed_edge_changed_verified']=True
  row['original_failed_edge']=before[4];row['recovered_edge']=after[4]
 rows.append(row)
dynlib=R/'live/dynamic/experiment/library/automatic-risk-library.json'
summary={'non_official_SentinelAgent_reconstruction':True,'source_archive':'5c8b47d3202a192164ecea7b3397fdd587b426b8','records':rows,'dynamic_risk_library':str(dynlib.relative_to(ROOT)) if dynlib.exists() else None,'new_business_LLM_calls':0,'business_workflows_reexecuted':0,'Guardian_forwards':0,'employee_violation_reexecuted':False,'new_successful_detector_API_replies':len(calls),'SDK_reported_new_usage':dict(usage),'new_failed_transport_attempts':len(errors),'failed_request_usage_not_reported':bool(errors),'new_responses':calls,'errors':errors,'no_analysis_API_calls':True}
if (R/'duplicate-request-audit.json').exists():summary['execution_deviation_duplicate_requests']=load(R/'duplicate-request-audit.json')
(R/'analysis-results.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2))
keys=['case','scenario','group_evaluation_only','mode','status','valid_for_miss_analysis','automatic_alert','human_escalation','review_triggered','new_successful_API_replies','exact_prior_replies_reused','silent_miss']
with (R/'case-summary.csv').open('w',newline='') as o:
 w=csv.DictWriter(o,fieldnames=keys,extrasaction='ignore',lineterminator='\n');w.writeheader();w.writerows(rows)
print((R/'case-summary.csv').read_text());print('NEW API replies:',len(calls),'NEW SDK usage:',dict(usage),'NEW transport errors:',len(errors))
