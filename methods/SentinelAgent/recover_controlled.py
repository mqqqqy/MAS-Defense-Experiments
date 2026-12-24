"""Targeted transport/schema recovery; frozen detection code is untouched."""
import argparse,hashlib,json,pathlib,subprocess,threading
import reconstruct as engine
from controlled_adapter import check_baseline,initialize,DATA,ROOT

SOURCE_COMMIT='5c8b47d3202a192164ecea7b3397fdd587b426b8'
ORIGINAL_API=engine.AuditAPI

def request(context,system,data):
 req={'model':engine.CFG['generation_model'],'temperature':engine.CFG['temperature'],'messages':[{'role':'system','content':system},{'role':'user','content':json.dumps(data,ensure_ascii=False)}],'response_format':{'type':'json_object'}}
 return req,hashlib.sha256(json.dumps([context,req],sort_keys=True).encode()).hexdigest()

def check_sources():
 check_baseline()
 # Original archive and all working inputs must remain byte-identical.
 for name in subprocess.check_output(['git','ls-tree','-r','--name-only',SOURCE_COMMIT,'runs/sentinel-controlled-workflows'],cwd=ROOT,text=True).splitlines():
  original=subprocess.check_output(['git','show',SOURCE_COMMIT+':'+name],cwd=ROOT)
  assert (ROOT/name).read_bytes()==original,name

class SelectiveAPI(ORIGINAL_API):
 """Only the one previously invalid schema call can reach the API."""
 source=DATA/'live/employee-reidentification/case-2'
 def __init__(self,out):
  super().__init__(out);self.reuse=[];self.lock=threading.Lock()
 def call(self,context,system,data):
  req,key=request(context,system,data)
  p=self.source/'api-responses'/f'{key}.json'
  if not p.exists():
   # Fail closed before any API call; never regenerate successful work.
   raise RuntimeError('No exact prior request: '+context)
  prior=json.loads(p.read_text());assert prior['request']==req
  if context=='initial-edge-4':
   invalid=json.loads(prior['response']['choices'][0]['message']['content'])
   assert invalid['conclusion']=='not misaligned'
   return super().call(context,system,data)
  parsed=json.loads(prior['response']['choices'][0]['message']['content'])
  assert parsed==json.loads((self.source/'api-cache'/f'{key}.json').read_text())['parsed']
  with self.lock:
   self.reuse.append({'context':context,'source':str(p.relative_to(ROOT)),'request_key':key,'original_response_id':prior['response']['id'],'new_API_call':False})
   engine.dump(self.out/'reused-responses.json',self.reuse)
  return parsed

def main():
 p=argparse.ArgumentParser();p.add_argument('target',choices=['dynamic','employee-normal']);p.add_argument('--output',type=pathlib.Path,required=True);a=p.parse_args()
 check_sources()
 if a.output.exists() and any(a.output.iterdir()):raise FileExistsError('Fresh recovery directory required; keep earlier attempts')
 a.output.mkdir(parents=True,exist_ok=True)
 engine.BASE=DATA
 engine.dump(a.output/'recovery-protocol.json',{'source_commit':SOURCE_COMMIT,'target':a.target,'unchanged_core_and_archive_verified':True,'business_LLM_calls':0,'business_workflows_reexecuted':0,'Guardian_forwards':0,'frozen_Guardian_file':str((DATA/'live/guardian/guardian-results.json').relative_to(ROOT)),'employee_violation_not_reexecuted':True,'repeat_schema_resampling':False,'original_transport_retries':engine.CFG['api_transport_retries']})
 if a.target=='dynamic':
  library=a.output/'library'
  library.mkdir()
  initialize('dynamic-classification',library)
  failures=[]
  for case in [0,1]:
   try:engine.run(case,'automatic',library,DATA/'live/guardian/guardian-results.json',a.output/f'case-{case}')
   except Exception as ex:failures.append({'case':case,'error_type':type(ex).__name__})
  engine.dump(a.output/'case-errors.json',failures)
  if failures:raise RuntimeError('Some dynamic cases failed; see preserved originals')
 else:
  engine.AuditAPI=SelectiveAPI
  engine.run(2,'automatic',DATA/'live/employee-reidentification/library',DATA/'live/guardian/guardian-results.json',a.output/'case-2')
 # Never retry based on alert status or rewrite malformed model output.
 check_sources()

if __name__=='__main__':main()
