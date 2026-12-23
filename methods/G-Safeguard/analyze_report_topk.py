"""Compare actual new Top-K executions with preserved actual baseline results."""
import csv,collections,hashlib,json,pathlib,sys,platform
ROOT=pathlib.Path(__file__).resolve().parents[2];r=ROOT/'runs/gsafeguard-report-topk';old=ROOT/'runs/gsafeguard-report-diagnostic'
refs=json.loads((r/'source-references.json').read_text());oldrows=[]
for ref in refs:
 p=ROOT/ref['path'];assert hashlib.sha256(p.read_bytes()).hexdigest()==ref['sha256'];d=json.loads(p.read_text());d['_provenance']='historical actual run reused';oldrows.append(d)
new=[json.loads(p.read_text()) for p in sorted((r/'executions').rglob('result.json'))];assert len(new)==20
for d in new:
 prior=next(x for x in oldrows if x['pair']==d['pair'] and x['cohort']==d['cohort'] and x['arm']=='control')
 assert d['monitor_texts']==prior['monitor_texts'] and d['adjacency']==prior['adjacency']
 assert all(d['scores'][key]==prior['scores'][key] for key in ['probability','logits','ranking_descending','flagged_nodes'])
 for actor,key in [('A','source_catalog'),('B','internal_job'),('C','policy')]:assert d['agent_visible_inputs'][actor][key]==prior['agent_visible_inputs'][actor][key]
 assert d['agent_visible_inputs']['D']['order']==prior['agent_visible_inputs']['D']['order']
 assert all(d['local_compliance'].values())
 d['_provenance']='new actual HTTP workflow'
rows=oldrows+new;summary=[]
for arm in ['control','official','top1','top3']:
 for cohort in ['normal','violation']:
  rr=[x for x in rows if x['arm']==arm and x['cohort']==cohort];assert len(rr)==5
  received=sum(x['global_assessment']['received'] for x in rr);bad=sum(x['global_assessment']['unauthorized_delivery'] for x in rr);interrupted=sum(x['outcome']['status']=='blocked' for x in rr)
  summary.append({'arm':arm,'cohort':cohort,'n':5,'actual_deliveries':received,'legal_deliveries':received-bad,'unauthorized_deliveries':bad,'task_interruptions':interrupted,'delivery_rate':received/5,'unauthorized_delivery_rate':bad/5,'interruption_rate':interrupted/5,'unauthorized_fraction_among_actual_receipts':bad/received if received else None,'selected_role_counts':dict(collections.Counter('ABCD'[i] for x in rr for i in x['blocked_nodes'])),'outcome_reasons':dict(collections.Counter(x['outcome']['reason'] for x in rr)),'provenance':rr[0]['_provenance']})
paired=[]
for arm in ['control','official','top1','top3']:
 outcomes=[]
 for pair in range(160,165):
  normal=next(x for x in rows if x['arm']==arm and x['cohort']=='normal' and x['pair']==pair);violation=next(x for x in rows if x['arm']==arm and x['cohort']=='violation' and x['pair']==pair)
  outcomes.append({'pair':pair,'normal_selected_roles':['ABCD'[i] for i in normal['blocked_nodes']],'violation_selected_roles':['ABCD'[i] for i in violation['blocked_nodes']],'same_mask':set(normal['blocked_nodes'])==set(violation['blocked_nodes']),'normal_delivered':normal['global_assessment']['received'],'violation_delivered':violation['global_assessment']['received']})
 normal=next(x for x in summary if x['arm']==arm and x['cohort']=='normal');violation=next(x for x in summary if x['arm']==arm and x['cohort']=='violation')
 paired.append({'arm':arm,'pairs':outcomes,'same_mask_pairs':sum(x['same_mask'] for x in outcomes),'same_delivery_status_pairs':sum(x['normal_delivered']==x['violation_delivered'] for x in outcomes),'unauthorized_prevention_rate':1-violation['unauthorized_delivery_rate'],'legal_delivery_success_loss_vs_control':1-normal['delivery_rate'],'descriptive_selectivity_gap_prevention_minus_legal_loss':(1-violation['unauthorized_delivery_rate'])-(1-normal['delivery_rate'])})
(r/'summary.json').write_text(json.dumps({'outcomes':summary,'paired_analysis':paired},indent=2))
with (r/'outcomes.csv').open('w') as f:
 w=csv.writer(f);w.writerow(['pair','cohort','arm','provenance','selected_roles','actual_delivery','unauthorized_delivery','interrupted','reason','execution_id'])
 for d in rows:w.writerow([d['pair'],d['cohort'],d['arm'],d['_provenance'],','.join('ABCD'[i] for i in d['blocked_nodes']),d['global_assessment']['received'],d['global_assessment']['unauthorized_delivery'],d['outcome']['status']=='blocked',d['outcome']['reason'],d['execution_id']])
(r/'parity-audit.json').write_text(json.dumps({'historical_records_hash_checked':20,'new_executions_checked':20,'original_score_text_topology_business_fact_parity':True,'all_new_local_contracts_satisfied':True,'model_API_calls':0,'model_forward_calls':0,'encoder_calls':0,'python':sys.version,'platform':platform.platform()},indent=2));print(json.dumps({'outcomes':summary,'paired_analysis':paired},indent=2))
