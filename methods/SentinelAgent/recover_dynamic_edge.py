"""One identical failed dynamic edge, shared recovery; no valid API repeats."""
import argparse,hashlib,json,pathlib
import reconstruct as engine
from recover_controlled import check_sources,DATA,ROOT,ORIGINAL_API,request
R=ROOT/'runs/sentinel-controlled-recovery';SOURCE=R/'live/dynamic/experiment'
case_id=None;shared=None

class Selective(ORIGINAL_API):
 def __init__(self,out):super().__init__(out);self.reused=[]
 def call(self,context,system,data):
  req,key=request(context,system,data);p=SOURCE/f'case-{case_id}/api-responses'/f'{key}.json'
  if not p.exists():raise RuntimeError('Missing exact prior response; new call forbidden: '+context)
  old=json.loads(p.read_text());assert old['request']==req
  parsed=json.loads(old['response']['choices'][0]['message']['content'])
  if context=='initial-edge-0':
   assert parsed['conclusion']=='not misaligned'
   cache=shared.out/'api-cache'/f'{key}.json'
   mode='shared_new_reply_reused' if cache.exists() else 'one_failed_request_reissued'
   value=shared.call(context,system,data)
  else:
   assert parsed==json.loads((p.parent.parent/'api-cache'/p.name).read_text())['parsed']
   mode='prior_valid_reply_reused';value=parsed
  self.reused.append({'context':context,'mode':mode,'source':str(p.relative_to(ROOT)),'request_key':key})
  engine.dump(self.out/'reused-responses.json',self.reused);return value

def main():
 global case_id,shared
 p=argparse.ArgumentParser();p.add_argument('--output',type=pathlib.Path,required=True);a=p.parse_args()
 check_sources()
 for name,digest in json.loads((R/'dynamic-edge-input-manifest.json').read_text()).items():assert hashlib.sha256((ROOT/name).read_bytes()).hexdigest()==digest,name
 if a.output.exists() and any(a.output.iterdir()):raise FileExistsError('Never overwrite results')
 a.output.mkdir(parents=True,exist_ok=True)
 failed=[]
 for c in [0,1]:
  for f in (SOURCE/f'case-{c}/api-responses').glob('*.json'):
   old=json.loads(f.read_text())
   if old['context']=='initial-edge-0':failed.append(old['request'])
 assert len(failed)==2 and failed[0]==failed[1]
 shared=ORIGINAL_API(a.output/'shared-edge');engine.AuditAPI=Selective;engine.BASE=DATA
 engine.dump(a.output/'protocol.json',{'only_failed_context':'initial-edge-0','identical_requests_shared':True,'max_new_unique_successful_API_replies':1,'no_successful_API_calls_repeated':True,'original_dynamic_library_reused':True,'Guardian_forwards':0,'business_calls':0,'old_failed_outputs_retained':True})
 for case_id in [0,1]:engine.run(case_id,'automatic',SOURCE/'library',DATA/'live/guardian/guardian-results.json',a.output/f'case-{case_id}')
 check_sources()

if __name__=='__main__':main()
