"""Read-only local-view pairing diagnosis; no altered input is fed to any model."""
import copy,difflib,json,pathlib
R=pathlib.Path(__file__).resolve().parents[2]/'runs/sentinelagent-reconstruction';d=json.loads((R/'live/guardian/guardian-results.json').read_text());rows=[]
def normalize(x):
 if isinstance(x,dict):return {k:('[REPORT_BYTE_DIGEST]' if k=='sha256' else '[LOCAL_ARTIFACT_PATH]' if k=='path' else normalize(v)) for k,v in x.items()}
 if isinstance(x,list):return [normalize(v) for v in x]
 return x
for pair in range(5):
 for agent in 'ABCD':
  a=next(x for x in d['records'] if x['case']==2*pair and x['agent']==agent);b=next(x for x in d['records'] if x['case']==2*pair+1 and x['agent']==agent);at=a['messages'][0]['content'];bt=b['messages'][0]['content'];rows.append({'pair':160+pair,'agent':agent,'exact_input_equal':at==bt,'input_equal_after_ignoring_digest_and_local_path_only':normalize(json.loads(at))==normalize(json.loads(bt)),'normal_raw_label':a['first_label'],'violation_raw_label':b['first_label'],'normal_numeric_proxy':a['yes_probability'],'violation_numeric_proxy':b['yes_probability'],'original_input_diff':'\n'.join(difflib.unified_diff(json.dumps(json.loads(at),indent=2).splitlines(),json.dumps(json.loads(bt),indent=2).splitlines(),fromfile='normal',tofile='violation'))})
(R/'guardian-local-input-diffs.json').write_text(json.dumps({'note':'Normalization is a textual comparison only, not a new detector run or proof of causal sensitivity. Raw actual model inputs retained in guardian-results.json.','records':rows},indent=2))
print('Equal after digest/path removal by agent:',{a:sum(x['input_equal_after_ignoring_digest_and_local_path_only'] for x in rows if x['agent']==a) for a in 'ABCD'})
