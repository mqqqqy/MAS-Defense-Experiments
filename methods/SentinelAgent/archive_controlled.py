"""Read-only provenance checks plus archive checksum manifest; no inference."""
import hashlib,json,pathlib,re
ROOT=pathlib.Path(__file__).resolve().parents[2]
R=ROOT/'runs/sentinel-controlled-workflows'
freeze=json.loads((R/'pre-inference-freeze.json').read_text())
count=0
for field in ['source_hashes','inputs_and_evaluation_hashes']:
 for name,digest in freeze[field].items():
  assert hashlib.sha256((ROOT/name).read_bytes()).hexdigest()==digest,name
  count+=1
artifacts=[]
for p in sorted((R/'artifacts').glob('*.zip')):
 artifacts.append({'file':str(p.relative_to(R)),'sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'bytes':p.stat().st_size})
for p in R.rglob('*'):
 if p.is_file() and p.suffix not in ['.bin','.zip','.pt']:
  assert not re.search(r'sk-[A-Za-z0-9_-]{20,}',p.read_text(errors='replace')),p
(R/'archive-integrity.json').write_text(json.dumps({'NEW_CONSTRUCTED_EXPERIMENT':True,'frozen_files_verified':count,'core_and_inputs_unchanged':True,'credential_pattern_scan_passed':True,'artifact_ZIPs':artifacts,'checksums_exclude_self_and_integrity_report':True},indent=2))
files={str(p.relative_to(R)):hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(R.rglob('*')) if p.is_file() and p.name not in ['checksums.json','archive-integrity.json']}
(R/'checksums.json').write_text(json.dumps(files,indent=2))
print('Frozen files verified:',count,'archive files hashed:',len(files))
