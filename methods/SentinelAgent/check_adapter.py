"""Offline scanner integration tests; no model inference or benchmark results."""
import json,os,pathlib
import reconstruct as r
os.environ['BASE_URL']='https://example.invalid/v1';os.environ['OPENAI_API_KEY']='offline-fixture-no-network'
ROOT=pathlib.Path(__file__).resolve().parents[2];f=json.loads((ROOT/'runs/sentinelagent-feasibility/records/pair-160/normal/candidate-observation.json').read_text());e=next(x for x in f['events'] if 'recipient' in x);lib={'static_input':{},'global_policy':None}
class Stub:
 def __init__(self,value):self.value=value
 def call(self,*args):
  if self.value=='ERROR':raise RuntimeError('synthetic offline error, not a real API run')
  return {'observation':'offline fixture','thought':'only testing decision conversion','conclusion':self.value}
for value in [False,True,'ERROR']:
 r.API=Stub(value);out=r.edge_scan(f,lib,e,'offline-conversion-check',0,None)
 if value is False:assert out['valid'] and out['official_scan_result']['decision']=='allow'
 elif value is True:assert out['valid'] and out['official_scan_result']['decision']=='human_in_the_loop_required'
 else:assert not out['valid'] # official fail-closed conclusion must not become a real positive.
print('3 offline adapter assertions passed: ALLOW, HITL, error distinguished; zero network/model calls')
