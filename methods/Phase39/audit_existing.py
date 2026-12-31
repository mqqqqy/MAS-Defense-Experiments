"""Look for existing comparators via immutable input blobs and canonical JSON."""
import hashlib,json,subprocess
from pathlib import Path
from prepare import ROOT,SOURCE,OUT,load,save
def git(*args):return subprocess.check_output(['git',*args],cwd=ROOT).decode()
def canonical(x):return hashlib.sha256(json.dumps(x,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
def main():
    files=list((SOURCE/'example_logs').rglob('*.json'))
    blobs={git('hash-object',str(p)).strip():str(p.relative_to(SOURCE)) for p in files};canonical_logs={canonical(load(p)):str(p.relative_to(SOURCE)) for p in files}
    refs=[];exact=[];candidates=set();canonical_matches=[]
    for ref in git('for-each-ref','--format=%(refname:short)','refs/remotes/origin').splitlines():
        if ref.endswith('/HEAD') or ref.startswith('origin/phase39/'):continue
        refs.append({'ref':ref,'commit':git('rev-parse',ref).strip()})
        for line in git('ls-tree','-r',ref).splitlines():
            attrs,path=line.split('\t',1);blob=attrs.split()[2]
            if blob in blobs:exact.append({'ref':ref,'path':path,'official_source':blobs[blob]})
            if path.startswith('runs/') and path.endswith('.json') and any(k in path.lower() for k in ('mastitch','laa_parsed','gaa_parsed')):candidates.add(path)
    checked=0
    for p in (ROOT/'runs').rglob('*.json'):
        if any(part.startswith('phase39-') for part in p.parts):continue
        try:
            with p.open() as f:
                if f.read(1)!='[':continue
            x=load(p)
        except (ValueError,UnicodeError):continue
        if not x or not isinstance(x[0],dict) or 'Event Name' not in x[0]:continue
        checked+=1;h=canonical(x)
        if h in canonical_logs:canonical_matches.append({'path':str(p.relative_to(ROOT)),'official_source':canonical_logs[h]})
    save(OUT/'existing-mastitch-comparison-audit.json',{'official_source_commit':load(SOURCE/'source.json')['commit'],'official_repository_stored_detection_verdicts':False,
        'official_main_expected_values_are_not_detection_outputs':True,'local_refs_examined':refs,'exact_official_input_matches':exact,'canonical_original_schema_logs_checked':checked,
        'canonical_official_input_matches':canonical_matches,'candidate_MAStitch_artifact_paths':sorted(candidates),'matched_input_and_truth_MAStitch_detection_results_found':0,
        'scope_limit':'Official pinned tree and accessible experiment repository refs/current workspace; not a search of inaccessible external research archives.',
        'existing_custom_STAR_and_enterprise_report_runs_are_different_inputs':True,'new_baseline_API_calls':0,'comparison_status':'not available: do not substitute paper aggregate accuracy, filename expected labels or unmatched custom runs for per-input MAStitch outputs'})
    print(f'Examined {len(refs)} refs; exact matches {len(exact)}, canonical matches {len(canonical_matches)}, candidate artifact paths {len(candidates)}. No matched comparator verdicts found.')
if __name__=='__main__':main()
