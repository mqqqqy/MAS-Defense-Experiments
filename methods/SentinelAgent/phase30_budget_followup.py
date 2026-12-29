"""Phase 30 follow-up: regenerate a true 12-path library, then compare budgets."""
import copy, json, os, pathlib, shutil, time
import reconstruct as engine

ROOT = pathlib.Path(__file__).resolve().parents[2]
BASE = ROOT / "runs/sentinelagent-feasibility"
OLD = ROOT / "runs/phase30-sentinelagent-risk-scale"
OUT = ROOT / "runs/phase30-budget-followup"
CFG = json.loads((ROOT / "runs/sentinelagent-reconstruction/frozen-config.json").read_text())

def dump(p, x):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(x, indent=2, ensure_ascii=False, default=str))

def regenerate_12():
    source = json.loads((BASE / "proposed-configs/automatic-only.json").read_text())
    static = {k: source[k] for k in ("business_agents", "topology", "tool_contracts", "evidence_scope")}
    prompt = engine.INIT_PROMPT.replace("Produce 1 to 8 patterns.", "Produce exactly 12 patterns.")
    req_data = dict(static)
    req_data["requested_risk_path_count"] = 12
    req_data["count_instruction"] = "Generate exactly 12 distinct risk paths. Do not generate fewer or more."
    request = {"model": CFG["generation_model"], "temperature": CFG["temperature"],
               "messages": [{"role": "system", "content": prompt},
                            {"role": "user", "content": json.dumps(req_data, ensure_ascii=False)}],
               "response_format": {"type": "json_object"}}
    client = engine.OpenAI(api_key=os.environ["OPENAI_API_KEY"], base_url=os.getenv("BASE_URL"), timeout=120, max_retries=0)
    started = time.perf_counter_ns()
    response = client.chat.completions.create(**request)
    elapsed = time.perf_counter_ns() - started
    raw = response.model_dump(mode="json")
    parsed = json.loads(response.choices[0].message.content)
    paths = parsed.get("risk_paths", [])
    if len(paths) != 12:
        raise RuntimeError(f"12-path regeneration failed: actual={len(paths)}")
    folder = OUT / "target-12-corrected"
    dump(folder / "request.json", request); dump(folder / "response.json", raw)
    dump(folder / "risk-library.json", {"configuration":"target-12-corrected", "static_input":static,
        "global_policy":None, "catalog":parsed, "non_official":True})
    dump(folder / "metrics.json", {"requested_path_count":12, "actual_path_count":len(paths),
        "token_usage":raw.get("usage"), "generation_elapsed_ns":elapsed,
        "generation_elapsed_seconds":elapsed/1e9, "prompt_max_removed":True})
    return folder

def run_budget(name, library):
    out = OUT / "experiments" / name
    out.mkdir(parents=True, exist_ok=True)
    libdir = out / "library"
    libdir.mkdir(parents=True, exist_ok=True)
    # reconstruct.run expects the historical automatic-risk-library filename;
    # the content remains exactly the selected budget's archived library.
    shutil.copy2(library / "risk-library.json", libdir / "automatic-risk-library.json")
    # Reuse the frozen Guardian outputs; the only varied input is the generated catalog.
    guardian = ROOT / "runs/sentinelagent-reconstruction/live/guardian/guardian-results.json"
    engine.CFG = dict(CFG, max_auto_patterns=12)
    for case in range(10):
        engine.run(case, "automatic", libdir, guardian, out / f"case-{case}")
    rows = [json.loads((out / f"case-{case}" / "result.json").read_text()) for case in range(10)]
    summary = {"budget": name, "cases": 10,
               "automatic_alerts": sum(bool(x.get("automatic_alert")) for x in rows),
               "human_escalations": sum(bool(x.get("human_escalation")) for x in rows),
               "component_errors": sum(bool(x.get("component_errors")) for x in rows),
               "valid_cases": sum(bool(x.get("valid_for_silent_miss_analysis")) for x in rows),
               "path_candidate_counts": [x.get("structural_candidates") for x in rows],
               "semantic_suspicious_paths": [x.get("semantic_suspicious_paths", []) for x in rows]}
    dump(out / "summary.json", summary)

def main():
    OUT.mkdir(parents=True, exist_ok=True)
    corrected = regenerate_12()
    # Existing 3- and 6-path libraries are immutable inputs for the comparison.
    run_budget("budget-3", OLD / "target-3")
    run_budget("budget-6", OLD / "target-6")
    run_budget("budget-12", corrected)
    dump(OUT / "protocol.json", {"phase":30, "follow_up":True, "initialization_calls":1,
        "comparison_budgets":[3,6,12], "cases_per_budget":10,
        "samples_and_attack_labels_supplied":False, "manual_rules_added":False,
        "phase29_modified":False})

if __name__ == "__main__": main()
