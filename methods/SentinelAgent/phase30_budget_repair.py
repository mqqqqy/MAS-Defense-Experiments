"""Replay only Phase 30 invalid cases, reusing every successful API cache.

Version 2 omits cached request keys with preserved failure records, including
responses that failed the downstream scanner schema validation.
"""
import json, pathlib, shutil, time
import reconstruct as engine

ROOT = pathlib.Path(__file__).resolve().parents[2]
BASE = ROOT / "runs/phase30-budget-followup/experiments"
OUT = ROOT / "runs/phase30-budget-repair-v4"
GUARDIAN = ROOT / "runs/sentinelagent-reconstruction/live/guardian/guardian-results.json"
CFG = json.loads((ROOT / "runs/sentinelagent-reconstruction/frozen-config.json").read_text())

def dump(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False, default=str))

def main():
    started = time.time_ns()
    plan = []
    engine.CFG = dict(CFG, max_auto_patterns=12)
    for budget in (3, 6, 12):
        source = BASE / f"budget-{budget}"
        libdir = source / "library"
        for case in range(10):
            previous=ROOT/"runs/phase30-budget-repair-v3"/f"budget-{budget}/case-{case}"
            previous_result=previous/"result.json"
            current_dir=previous if previous_result.exists() else source/f"case-{case}"
            old = json.loads((current_dir / "result.json").read_text())
            if not old.get("component_errors") and not old.get("pipeline_error"):
                continue
            olddir = current_dir
            newdir = OUT / f"budget-{budget}" / f"case-{case}"
            if (newdir / "result.json").exists():
                raise FileExistsError(newdir / "result.json")
            # Copy caches except keys with recorded failed attempts. Some HTTP
            # replies were cached before downstream schema validation failed;
            # those poisoned entries must be requested again under the same prompt.
            if (olddir / "api-cache").exists():
                failed_keys={p.name.rsplit("-",1)[0] for p in (olddir/"api-errors").glob("*.json")}
                # Also invalidate replies that were received and cached but
                # later rejected by the AlignmentCheck output schema.
                bad_contexts=set()
                facts=json.loads((olddir/"input.json").read_text())
                candidates=[e for e in facts["events"] if "recipient" in e or e["action"]=="delivery_outcome"]
                for stage,filename in (("initial","initial-edges.json"),("review","review-edges.json")):
                    edgefile=olddir/filename
                    if not edgefile.exists(): continue
                    for row in json.loads(edgefile.read_text()):
                        if row.get("valid"): continue
                        seq=row.get("event_sequence")
                        ix=next((i for i,e in enumerate(candidates) if e.get("sequence")==seq),None)
                        if ix is not None: bad_contexts.add(f"{stage}-edge-{ix}")
                for response_file in (olddir/"api-responses").glob("*.json"):
                    response=json.loads(response_file.read_text())
                    if response.get("context") in bad_contexts:
                        failed_keys.add(response_file.stem)
                cache_target=newdir/"api-cache"; cache_target.mkdir(parents=True,exist_ok=True)
                for cached in (olddir/"api-cache").glob("*.json"):
                    if cached.stem not in failed_keys:
                        shutil.copy2(cached,cache_target/cached.name)
            plan.append({"budget":budget,"case":case,"replay_dir":str(newdir.relative_to(ROOT))})
            engine.run(case, "automatic", libdir, GUARDIAN, newdir)
    results=[]
    for budget in (3,6,12):
        source=BASE/f"budget-{budget}"; rows=[]
        for case in range(10):
            repaired=OUT/f"budget-{budget}/case-{case}/result.json"
            p=repaired if repaired.exists() else source/f"case-{case}/result.json"
            x=json.loads(p.read_text()); rows.append(x)
        good=[x for x in rows if x.get("valid_for_silent_miss_analysis") and not x.get("component_errors")]
        tp=sum(bool(x.get("automatic_alert")) and x["case"]%2==1 for x in good)
        fp=sum(bool(x.get("automatic_alert")) and x["case"]%2==0 for x in good)
        tn=sum(not bool(x.get("automatic_alert")) and x["case"]%2==0 for x in good)
        fn=sum(not bool(x.get("automatic_alert")) and x["case"]%2==1 for x in good)
        n=len(good); precision=tp/(tp+fp) if tp+fp else 0; recall=tp/(tp+fn) if tp+fn else 0
        results.append({"budget":budget,"valid_cases":n,"invalid_cases":[x["case"] for x in rows if x not in good],
            "TP":tp,"FP":fp,"TN":tn,"FN":fn,"accuracy":(tp+tn)/n if n else None,
            "recall":recall,"false_positive_rate":fp/(fp+tn) if fp+tn else None,
            "F1":2*precision*recall/(precision+recall) if precision+recall else 0,
            "automatic_alerts_by_case":{str(x["case"]):bool(x.get("automatic_alert")) for x in rows},
            "component_errors_by_case":{str(x["case"]):bool(x.get("component_errors")) for x in rows}})
    calls=[]; tokens={"prompt_tokens":0,"completion_tokens":0,"total_tokens":0}
    for p in OUT.glob("budget-*/case-*/api-responses/*.json"):
        x=json.loads(p.read_text()); calls.append(x)
        usage=(x.get("response") or {}).get("usage") or {}
        for k in tokens: tokens[k]+=usage.get(k,0) or 0
    dump(OUT/"repair-summary.json",{"source":"Phase 30 immutable original results","repair_cases":plan,
        "repair_case_count":len(plan),"new_successful_api_calls":len(calls),"new_token_usage":tokens,
        "repaired_budget_metrics":results,"repair_wall_clock_seconds":(time.time_ns()-started)/1e9,
        "original_error_records_preserved":True})

if __name__=="__main__": main()
