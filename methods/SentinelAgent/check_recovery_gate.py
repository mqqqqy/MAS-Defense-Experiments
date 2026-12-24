"""Offline guard test against archived authentic requests; no inference."""
import json,os,pathlib,tempfile,threading
import recover_controlled as r
os.environ['OPENAI_API_KEY']='offline-no-network';os.environ['BASE_URL']='https://example.invalid/v1'
r.check_sources();new=[]
def stub(self,context,system,data):
 new.append(context);return {'gate_test_only':True}
r.ORIGINAL_API.call=stub
with tempfile.TemporaryDirectory(prefix='sentinel-gate-') as temp:
 api=r.SelectiveAPI(pathlib.Path(temp))
 for p in sorted((r.SelectiveAPI.source/'api-responses').glob('*.json')):
  a=json.loads(p.read_text());req=a['request'];api.call(a['context'],req['messages'][0]['content'],json.loads(req['messages'][1]['content']))
 assert new==['initial-edge-4'],new
 assert len(api.reuse)==8
 try:api.call('unapproved-new-call','test',{})
 except RuntimeError:pass
 else:raise AssertionError('Unapproved request allowed')
assert new==['initial-edge-4']
print('PASS: 8 exact valid replies reused; only original failed edge reaches stub; unknown request blocked; 0 real API calls')
