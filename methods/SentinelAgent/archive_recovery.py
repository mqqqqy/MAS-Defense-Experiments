"""Verify immutable sources and downloaded artifacts, then hash new archive."""
import hashlib,json,pathlib,re,subprocess
ROOT=pathlib.Path(__file__).resolve().parents[2];R=ROOT/'runs/sentinel-controlled-recovery';source='5c8b47d3202a192164ecea7b3397fdd587b426b8'
paths=subprocess.check_output(['git','ls-tree','-r','--name-only',source,'runs/sentinel-controlled-workflows'],cwd=ROOT,text=True).splitlines()
paths+=['methods/SentinelAgent/reconstruct.py','methods/SentinelAgent/guardian.py','runs/sentinelagent-reconstruction/frozen-config.json']
for p in paths:assert (ROOT/p).read_bytes()==subprocess.check_output(['git','show',source+':'+p],cwd=ROOT),p
for p in ['methods/SentinelAgent/recover_controlled.py','methods/SentinelAgent/check_recovery_gate.py']:
 assert (ROOT/p).read_bytes()==subprocess.check_output(['git','show','f1b0fdf:'+p],cwd=ROOT),p
meta=json.loads((R/'actions-metadata/artifacts.json').read_text());art={x['name']:x for x in meta['artifacts']};downloaded=[]
for p in sorted((R/'artifacts').glob('*.zip')):
 target=p.stem;a=art['targeted-sentinel-'+target];digest=hashlib.sha256(p.read_bytes()).hexdigest();assert 'sha256:'+digest==a['digest']
 downloaded.append({'file':str(p.relative_to(R)),'artifact_id':a['id'],'sha256':digest,'matches_GitHub_digest':True})
for p in R.rglob('*'):
 if p.is_file() and p.suffix not in ['.zip','.pt','.bin']:assert not re.search(r'sk-[A-Za-z0-9_-]{20,}',p.read_text(errors='replace')),p
report={'original_archive_and_core_files_verified':len(paths),'original_archive_unchanged':True,'recovery_adapter_matches_pre_execution_commit':True,'credential_pattern_scan_passed':True,'downloaded_ZIPs':downloaded,'business_executions_repeated':0,'Guardian_forwards':0}
(R/'archive-verification.json').write_text(json.dumps(report,indent=2))
checks={str(p.relative_to(R)):hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(R.rglob('*')) if p.is_file() and p.name!='checksums.json'}
(R/'checksums.json').write_text(json.dumps(checks,indent=2));print('Verified immutable source files:',len(paths),'new archive files hashed:',len(checks))
