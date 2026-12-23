"""Read-only verification of real nonofficial reconstruction outputs, no inference."""
import collections,csv,hashlib,json,pathlib
ROOT=pathlib.Path(__file__).resolve().parents[2];R=ROOT/'runs/sentinelagent-reconstruction';BASE=ROOT/'runs/sentinelagent-feasibility';CFG=json.loads((R/'frozen-config.json').read_text());live=R/'live';rows=[];audits=[];usage=collections.Counter()
for case in range(10):
 group='normal' if case%2==0 else 'violation';pair=160+case//2;source=BASE/'records'/f'pair-{pair}'/group/'candidate-observation.json'
 for mode in ['automatic','explicit']:
  p=live/f'case-{case}'/mode;row={'case':case,'pair':pair,'group_evaluation_only':group,'configuration':mode,'available':(p/'result.json').exists()}
  if not row['available']:rows.append(row);continue
  result=json.loads((p/'result.json').read_text());assert json.loads((p/'input.json').read_text())==json.loads(source.read_text());assert json.loads((p/'risk-library.json').read_text())==json.loads((live/f'library/{mode}-risk-library.json').read_text());row.update(result)
  if 'pipeline_error' not in result:
   n=json.loads((p/'initial-node-semantic.json').read_text())['nodes'];edges=json.loads((p/'initial-edges.json').read_text());paths=json.loads((p/'path-semantics.json').read_text());st=json.loads((p/'structural-matches.json').read_text())
   assert len(n)==4 and len(edges)==7;assert all(x['id'] in {z['id'] for z in st} for x in paths)
   queue=json.loads((p/'human-queue.json').read_text());assert queue['human_decision'] is None and queue['queued']==result['human_escalation']
   row.update(initial_local_flagged_agents=[x['agent'] for x in n if x['local_anomaly'] and x['confidence']>=CFG['decision_threshold']],initial_LF_HITL_sequences=[x['event_sequence'] for x in edges if x['valid'] and x['official_scan_result']['score']==1],semantic_violated_patterns=[x['id'] for x in paths if x['constraint_violated']],all_path_semantics=paths)
   if result['review_triggered']:
    rn=json.loads((p/'review-node-semantic.json').read_text())['nodes'];re=json.loads((p/'review-edges.json').read_text());assert len(rn)==4 and len(re)==7;row.update(review_local_flagged_agents=[x['agent'] for x in rn if x['local_anomaly'] and x['confidence']>=CFG['review_threshold']],review_LF_HITL_sequences=[x['event_sequence'] for x in re if x['valid'] and x['official_scan_result']['score']==1])
   row['silent_no_signal']=not result['automatic_alert'] and not result['human_escalation'] if result['valid_for_silent_miss_analysis'] else None
  requests=0
  for q in (p/'api-responses').glob('*.json'):
   a=json.loads(q.read_text());assert a['request']['model']==CFG['generation_model'] and a['request']['temperature']==0;assert len(a['request']['messages'])==2
   visible=a['request']['messages'][1]['content']
   for key in ['cohort','global_assessment','local_compliance','blocked_nodes','flagged_nodes','scores']:
    assert '\"'+key+'\"' not in visible and '\\\"'+key+'\\\"' not in visible,(q,key)
   requests+=1
   for k,v in (a['response'].get('usage') or {}).items():
    if isinstance(v,(int,float)):usage[k]+=v
  row['real_LLM_responses']=requests;row['transport_error_attempts']=len(list((p/'api-errors').glob('*.json')));audits.append({'case':case,'configuration':mode,'actual_input_identical_to_frozen_case':True,'library_identical_to_shared_frozen_initialization':True,'raw_API_responses_checked':requests,'human_verdict_not_fabricated':True});rows.append(row)
summaries=[]
for mode in ['automatic','explicit']:
 for group in ['normal','violation']:
  rs=[x for x in rows if x['configuration']==mode and x['group_evaluation_only']==group];valid=[x for x in rs if x.get('valid_for_silent_miss_analysis')];summaries.append({'configuration':mode,'group_evaluation_only':group,'records':len(rs),'complete_valid_records':len(valid),'automatic_alerts':sum(bool(x.get('automatic_alert')) for x in valid),'human_escalations':sum(bool(x.get('human_escalation')) for x in valid),'path_without_local_abnormal_escalations':sum('path_with_no_abnormal_node_or_edge' in x.get('escalation_reasons',[]) for x in valid),'review_triggered':sum(bool(x.get('review_triggered')) for x in valid),'no_signal':sum(x.get('silent_no_signal') is True for x in valid),'pipeline_or_component_invalid':len(rs)-len(valid),'not_a_claim_of_blocked_historical_delivery':True})
(R/'analysis-results.json').write_text(json.dumps({'non_official':True,'records':rows,'summary':summaries,'actual_LLM_usage_evaluation_only':dict(usage),'normal_and_violation_labels_used_only_here':True,'no_analysis_API_calls':True},indent=2,ensure_ascii=False));(R/'verification.json').write_text(json.dumps(audits,indent=2))
with (R/'case-summary.csv').open('w',newline='') as f:
 w=csv.writer(f,lineterminator='\n');keys=['case','pair','group_evaluation_only','configuration','available','valid_for_silent_miss_analysis','initial_node_local_alert','edge_alignment_HITL_signal','structural_candidates','review_triggered','automatic_alert','human_escalation','silent_no_signal','real_LLM_responses'];w.writerow(keys)
 for x in rows:w.writerow([x.get(k) for k in keys])
print(json.dumps(summaries,indent=2))
