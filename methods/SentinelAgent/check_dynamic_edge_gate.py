"""Offline routing test only; test stub responses are not experiment data."""
import collections,json,pathlib,tempfile
import recover_dynamic_edge as r
def init(self,out):self.out=out
r.ORIGINAL_API.__init__=init
counts=collections.Counter()
class Stub:
 def __init__(self,out):self.out=out
 def call(self,context,system,data):
  req,key=r.request(context,system,data);p=self.out/'api-cache'/f'{key}.json'
  if p.exists():return json.loads(p.read_text())['parsed']
  counts['uncached_stub_calls']+=1
  result={'observation':'OFFLINE ROUTING TEST ONLY','thought':'STUB','conclusion':False}
  r.engine.dump(p,{'parsed':result});return result
with tempfile.TemporaryDirectory(prefix='sentinel-shared-edge-gate-') as temp:
 r.shared=Stub(pathlib.Path(temp)/'shared')
 for c in [0,1]:
  r.case_id=c;api=r.Selective(pathlib.Path(temp)/f'case-{c}')
  for p in sorted((r.SOURCE/f'case-{c}/api-responses').glob('*.json')):
   a=json.loads(p.read_text());req=a['request'];api.call(a['context'],req['messages'][0]['content'],json.loads(req['messages'][1]['content']))
  counts.update(x['mode'] for x in api.reused)
 assert counts=={'uncached_stub_calls':1,'one_failed_request_reissued':1,'shared_new_reply_reused':1,'prior_valid_reply_reused':24},counts
 try:api.call('unapproved','test',{})
 except RuntimeError:pass
 else:raise AssertionError('Unknown request not blocked')
print('PASS: 24 valid replies reused; identical failed requests share 1 uncached stub reply; unknown blocked; real API calls 0')
