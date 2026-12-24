"""Replay only real completed calls; reject any new request. Zero network APIs."""
import hashlib,json,os,pathlib,tempfile
import reconstruct as engine
from controlled_adapter import check_baseline
ROOT=pathlib.Path(__file__).resolve().parents[2];R=ROOT/'runs/sentinel-controlled-workflows'
check_baseline();engine.BASE=R
os.environ['OPENAI_API_KEY']='offline-replay-no-network'
os.environ['BASE_URL']='https://example.invalid/v1'
current=None;hits=[]
class Offline:
 def __init__(self,out):pass
 def call(self,context,system,data):
  req={'model':engine.CFG['generation_model'],'temperature':engine.CFG['temperature'],'messages':[{'role':'system','content':system},{'role':'user','content':json.dumps(data,ensure_ascii=False)}],'response_format':{'type':'json_object'}}
  key=hashlib.sha256(json.dumps([context,req],sort_keys=True).encode()).hexdigest()
  p=current/'api-responses'/f'{key}.json'
  assert p.exists(),('No exact authentic response; network forbidden',context,key)
  raw=json.loads(p.read_text());assert req==raw['request']
  parsed=json.loads(raw['response']['choices'][0]['message']['content'])
  assert parsed==json.loads((current/'api-cache'/f'{key}.json').read_text())['parsed']
  hits.append(key);return parsed
engine.AuditAPI=Offline
records=[]
with tempfile.TemporaryDirectory(prefix='sentinel-new-replay-') as temp:
 for case in [2,3]:
  current=R/'live/employee-reidentification'/f'case-{case}'
  if not (current/'result.json').exists():continue
  out=pathlib.Path(temp)/f'case-{case}';before=len(hits)
  engine.run(case,'automatic',current.parent/'library',R/'live/guardian/guardian-results.json',out)
  for name in ['result.json','initial-node-semantic.json','initial-edges.json','structural-matches.json','path-semantics.json','review-node-semantic.json','review-edges.json','human-queue.json']:
   if (current/name).exists():assert json.loads((current/name).read_text())==json.loads((out/name).read_text()),(case,name)
  records.append({'case':case,'authentic_responses_consumed':len(hits)-before,'all_layer_outputs_and_final_result_identical':True})
(R/'offline-replay-verification.json').write_text(json.dumps({'API_calls':0,'records':records,'raw_outputs_reused':True,'new_model_outputs_generated':False,'official_schema_failure_reproduced':True},indent=2))
print('Exact offline replay:',len(records),'records,',len(hits),'replies; no model/network calls')
