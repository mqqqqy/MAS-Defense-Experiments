"""Verify prior actual successes survived resumes byte-for-byte."""
import collections,hashlib,json,pathlib,zipfile
ROOT=pathlib.Path(__file__).resolve().parents[2];r=ROOT/'runs/gsafeguard-csqa-live';out=[]
for attempt in [1,2,3]:
 z=zipfile.ZipFile(r/f'attempt-{attempt}/artifact.zip');matches=[]
 for name in z.namelist():
  if name.startswith('live-output/api-responses/') or (name.startswith('live-output/case-') and name.endswith('.json')):
   raw=z.read(name);p=r/name;assert p.read_bytes()==raw,name;matches.append(name)
 out.append({'attempt':attempt,'preserved_actual_successes':sum('/api-responses/' in s for s in matches),'preserved_complete_records':sum('/case-' in s for s in matches),'all_matched_byte_for_byte':True,'original_artifact_SHA256':hashlib.sha256((r/f'attempt-{attempt}/artifact.zip').read_bytes()).hexdigest()})
errors=[json.loads(p.read_text()) for p in (r/'live-output/api-errors').glob('*.json')]
(r/'cache-and-error-audit.json').write_text(json.dumps({'original_cache_audits':out,'full_metadata_error_records':len(errors),'error_categories':dict(collections.Counter('empty_response' if 'response' in e else str(e.get('status_code') or e.get('exception_type')) for e in errors)),'initial_attempt_empty_response_metadata_available':False,'initial_empty_evidence':'attempt-1/generation.log; original middleware failed before saving that response metadata','no_replacement_of_any_nonempty_answer':True},indent=2));print('All original successful responses and completed communications preserved byte-for-byte')
