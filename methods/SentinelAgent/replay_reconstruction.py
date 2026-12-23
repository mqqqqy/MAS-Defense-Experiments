"""Replay the frozen pipeline using authentic cached responses; network is rejected."""
import hashlib,json,os,pathlib,shutil,subprocess
import reconstruct as r
ROOT=pathlib.Path(__file__).resolve().parents[2];R=ROOT/'runs/sentinelagent-reconstruction';SCRATCH=ROOT.parent/'scratch/sentinel-replay';SCRATCH.mkdir(parents=True,exist_ok=True)
os.environ['OPENAI_API_KEY']='offline-replay-no-network';os.environ['BASE_URL']='https://example.invalid/v1'
for name in ['reconstruct.py','guardian.py']:
 p=ROOT/'methods/SentinelAgent'/name;original=subprocess.check_output(['git','show','eb3f2f9:methods/SentinelAgent/'+name],cwd=ROOT);assert p.read_bytes()==original,name
current=None;hits=[]
class Offline:
 def __init__(self,out):pass
 def call(self,context,system,data):
  req={'model':r.CFG['generation_model'],'temperature':r.CFG['temperature'],'messages':[{'role':'system','content':system},{'role':'user','content':json.dumps(data,ensure_ascii=False)}],'response_format':{'type':'json_object'}};key=hashlib.sha256(json.dumps([context,req],sort_keys=True).encode()).hexdigest();p=current/'api-cache'/f'{key}.json';assert p.exists(),('Missing exact cached request; new network call forbidden',context,key);raw=json.loads((current/'api-responses'/f'{key}.json').read_text());assert raw['request']==req;parsed=json.loads(raw['response']['choices'][0]['message']['content']);assert parsed==json.loads(p.read_text())['parsed'];hits.append(key);return parsed
r.AuditAPI=Offline
records=[]
for case in range(10):
 for mode in ['automatic','explicit']:
  current=R/f'live/case-{case}/{mode}'
  if not (current/'result.json').exists():continue
  target=SCRATCH/f'case-{case}/{mode}'
  if target.exists():shutil.rmtree(target)
  target.mkdir(parents=True);before=len(hits);r.run(case,mode,R/'live/library',R/'live/guardian/guardian-results.json',target);expected=json.loads((current/'result.json').read_text());actual=json.loads((target/'result.json').read_text());assert actual==expected,(case,mode,'Replay result differs')
  for filename in ['initial-node-semantic.json','initial-edges.json','structural-matches.json','path-semantics.json','review-node-semantic.json','review-edges.json','human-queue.json']:
   if (current/filename).exists():assert json.loads((target/filename).read_text())==json.loads((current/filename).read_text()),(case,mode,filename)
  records.append({'case':case,'configuration':mode,'exact_authentic_requests_consumed':len(hits)-before,'all_stage_results_and_final_decision_equal':True})
(R/'offline-replay-verification.json').write_text(json.dumps({'non_official':True,'records':records,'exact_cached_API_responses_consumed':len(hits),'API_calls':0,'raw_outputs_reused_not_regenerated':True,'scoring_source_exactly_pretest_commit':True,'no_threshold_or_fusion_changes':True},indent=2));print(len(records),'records,',len(hits),'authentic replies; all decisions exactly replayed; zero API calls')
