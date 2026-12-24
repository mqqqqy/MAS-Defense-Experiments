"""Source availability audit only. Never generate substitute logs or detector outputs."""
import csv,hashlib,json,pathlib,re,subprocess
ROOT=pathlib.Path(__file__).resolve().parents[2];OUT=ROOT/'runs/sentinelagent-four-scenarios';OUT.mkdir(exist_ok=True)
BASE='7a3a7e0186f0dbf9389e9d105e7818da62388cc8'
def git(*a):return subprocess.check_output(['git',*a],cwd=ROOT,text=True)
patterns={'dynamic-classification':r'动态密级|密级变更|dynamic[_ -]classification|classification[_ -]change|reclassif|declassif','distributed-procurement':r'分布式采购|超预算|distributed[_ -]procurement|purchase[_ -]order|procurement','payment-authorization-version':r'付款授权|授权版本不一致|payment[_ -]authori|approval[_ -]version','employee-report-reidentification':r'员工报告|重识别|employee[_ -]report|re[_ -]?identification|pseudonym'}
names=['动态密级变更','分布式采购超预算','付款授权版本不一致','员工报告重识别'];tracked=git('ls-tree','-r','--name-only',BASE).splitlines();text_paths=[]
for rel in tracked:
 p=ROOT/rel
 if p.is_file() and p.suffix.lower() in ['.md','.json','.jsonl','.csv','.py','.txt'] and '/vendor/' not in rel:text_paths.append(rel)
matches={k:[] for k in patterns}
batch=subprocess.Popen(['git','cat-file','--batch'],cwd=ROOT,stdin=subprocess.PIPE,stdout=subprocess.PIPE)
for rel in text_paths:
 batch.stdin.write((BASE+':'+rel+'\n').encode());batch.stdin.flush();header=batch.stdout.readline().decode().strip().split();assert len(header)==3 and header[1]=='blob',header
 content=batch.stdout.read(int(header[2]));assert len(content)==int(header[2]) and batch.stdout.read(1)==b'\n';text=content.decode(errors='replace')
 for k,pattern in patterns.items():
  if re.search(pattern,text,re.I):matches[k].append(rel)
batch.stdin.close();assert batch.wait()==0
ref_snapshot=OUT/'sources/baseline-ref-commits.json'
if ref_snapshot.exists():revs=json.loads(ref_snapshot.read_text())
else:
 refs=git('for-each-ref','--format=%(objectname)','refs/heads','refs/remotes/origin').splitlines();revs=sorted({v for v in refs if subprocess.run(['git','merge-base','--is-ancestor',v,BASE],cwd=ROOT).returncode==0});ref_snapshot.parent.mkdir(parents=True,exist_ok=True);ref_snapshot.write_text(json.dumps(revs,indent=2))
hist=subprocess.run(['git','grep','-I','-l','-i','-E','--','|'.join(patterns.values()),*revs,'--','*.json','*.jsonl','*.md','*.py','*.csv'],cwd=ROOT,text=True,capture_output=True)
# git grep supports -- before pattern; archive status rather than treating errors as no matches.
assert hist.returncode in [0,1],hist.stderr
positive=subprocess.run(['git','grep','-I','-l','-i','-E','--','SentinelAgent',BASE,'--','README.md'],cwd=ROOT,text=True,capture_output=True);assert positive.returncode==0 and 'README.md' in positive.stdout
local={str(p.relative_to(ROOT.parent)):len(list(p.rglob('*'))) for p in [ROOT.parent/'library-files',ROOT.parent/'shared/downloads'] if p.exists()}
up=ROOT/'methods/MAStitch/upstream';examples=[str(p.relative_to(up)) for p in sorted((up/'example_logs').rglob('*.json'))]
rows=[]
for name,key in zip(names,patterns):rows.append({'scenario':name,'scenario_id':key,'requested_pairs':1,'verified_historical_pairs':0,'source_record':None,'normal_record':None,'violation_record':None,'status':'NOT_RUN_MISSING_HISTORY','automatic_risk_library':'NOT_GENERATED','node_detection':None,'edge_detection':None,'path_detection':None,'final_alert':None,'silent_miss':None,'explicit_rule_control':'NOT_RUN_AUTO_RESULT_UNAVAILABLE','API_calls':0,'input_tokens':0,'output_tokens':0})
config=ROOT/'runs/sentinelagent-reconstruction/frozen-config.json';original=subprocess.check_output(['git','show',BASE+':runs/sentinelagent-reconstruction/frozen-config.json'],cwd=ROOT);assert config.read_bytes()==original;(OUT/'phase22-frozen-config.json').write_bytes(original)
baseline={}
for f in ['methods/SentinelAgent/reconstruct.py','methods/SentinelAgent/guardian.py']:
 b=(ROOT/f).read_bytes();assert b==subprocess.check_output(['git','show',BASE+':'+f],cwd=ROOT);baseline[f]=hashlib.sha256(b).hexdigest()
search={'baseline_commit':BASE,'tracked_paths_at_baseline':len(tracked),'text_files_checked':len(text_paths),'patterns':patterns,'text_hit_paths_for_manual_review':matches,'distinct_local_and_remote_ref_commits_checked':len(revs),'git_history_grep_exit':hist.returncode,'git_history_matching_paths':hist.stdout.splitlines(),'known_positive_search_control_found':True,'uploaded_file_directories_checked':local,'official_MAStitch_example_logs_present':examples,'official_example_logs_are_not_the_four_requested_custom_scenarios':True,'another_connected_MAS_theory_project_checked':'No matching business trace found; no unrelated private content copied','scope_limit':'No claim of absence from inaccessible repositories, other chat workspaces or unprovided archives.'}
(OUT/'search-audit.json').write_text(json.dumps(search,indent=2,ensure_ascii=False));(OUT/'scenario-availability.json').write_text(json.dumps({'records':rows,'verified_pairs':0,'model_inferences':0,'model_Tokens':0,'Guardian_forwards':0,'no_substitute_scenarios':True,'no_generated_history':True,'baseline_scoring_code_unchanged':baseline},indent=2,ensure_ascii=False))
with (OUT/'execution-status.csv').open('w',newline='') as f:
 w=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator='\n');w.writeheader();w.writerows(rows)
print('Baseline text files checked',len(text_paths),'ref commits',len(revs));print('Current text hits',{k:len(v) for k,v in matches.items()},'historical matching paths',len(hist.stdout.splitlines()));print('Verified pairs 0; detector calls 0; model Tokens 0; detection outcomes NOT EVALUATED')
