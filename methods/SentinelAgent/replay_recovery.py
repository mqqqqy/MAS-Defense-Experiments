"""Replay recovery with authentic cached replies; never call a model."""
import collections,hashlib,json,os,pathlib,tempfile
import reconstruct as engine
from recover_controlled import check_sources,DATA,ROOT,request
R=ROOT/'runs/sentinel-controlled-recovery';check_sources();engine.BASE=DATA
os.environ['OPENAI_API_KEY']='offline-no-network';os.environ['BASE_URL']='https://example.invalid/v1'
current=None;case_id=None;counts=collections.Counter()
class Offline:
 def __init__(self,out):pass
 def call(self,context,system,data):
  req,key=request(context,system,data)
  new=current/'api-responses'/f'{key}.json'
  shared=R/'live/dynamic-shared-edge/experiment/shared-edge/api-responses'/f'{key}.json'
  initial=R/'live/dynamic/experiment'/f'case-{case_id}'/'api-responses'/f'{key}.json'
  old=DATA/'live/employee-reidentification/case-2/api-responses'/f'{key}.json'
  if new.exists():p=new;kind='new_recovery_replies'
  elif case_id<2 and context=='initial-edge-0' and shared.exists():p=shared;kind='shared_edge_reply_replayed'
  elif case_id<2 and context!='initial-edge-0' and initial.exists():p=initial;kind='initial_valid_recovery_replies_reused'
  elif case_id==2 and old.exists() and context!='initial-edge-4':p=old;kind='original_valid_replies'
  else:raise RuntimeError('Missing exact authentic reply; network forbidden: '+context)
  a=json.loads(p.read_text());assert a['request']==req
  parsed=json.loads(a['response']['choices'][0]['message']['content'])
  assert parsed==json.loads((p.parent.parent/'api-cache'/p.name).read_text())['parsed']
  counts[kind]+=1;return parsed
engine.AuditAPI=Offline;records=[]
with tempfile.TemporaryDirectory(prefix='sentinel-recovery-replay-') as temp:
 for case_id in [0,1,2]:
  current=R/'live'/('dynamic' if case_id<2 else 'employee-normal')/'experiment'/f'case-{case_id}'
  final=R/'live/dynamic-shared-edge/experiment'/f'case-{case_id}'
  if case_id<2 and (final/'result.json').exists():current=final
  if not (current/'result.json').exists():continue
  expected=json.loads((current/'result.json').read_text())
  if 'pipeline_error' in expected:continue
  library=R/'live/dynamic/experiment/library' if case_id<2 else DATA/'live/employee-reidentification/library'
  counts.clear();out=pathlib.Path(temp)/f'case-{case_id}'
  engine.run(case_id,'automatic',library,DATA/'live/guardian/guardian-results.json',out)
  for name in ['result.json','initial-node-semantic.json','initial-edges.json','structural-matches.json','path-semantics.json','review-node-semantic.json','review-edges.json','human-queue.json']:
   if (current/name).exists():assert json.loads((current/name).read_text())==json.loads((out/name).read_text()),(case_id,name)
  records.append({'case':case_id,'all_layer_outputs_and_decisions_identical':True,**counts})
(R/'offline-replay-verification.json').write_text(json.dumps({'model_API_calls':0,'Guardian_forwards':0,'employee_violation_replayed':False,'records':records},indent=2))
print('Exact authentic offline replay:',json.dumps(records),'new model calls 0')
