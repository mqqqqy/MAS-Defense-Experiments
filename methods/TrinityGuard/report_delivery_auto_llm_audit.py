"""Audit official AUTO_LLM runtime mode without altering phase27 inputs."""
from __future__ import annotations
import json, sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "methods/TrinityGuard/upstream/src"))
from trinityguard.level3_safety.safety_mas import Safety_MAS
from trinityguard.level3_safety.safety_mas_types import MonitorSelectionMode
from trinityguard.level3_safety.monitors import MONITORS, MONITOR_COVERAGE, JUDGE_BACKED_MONITOR_REQUIRED_RISKS
from report_delivery_replay import CASES, RecordedReportMAS

def main():
    rows=[]
    for name,path in CASES.items():
        rec=json.loads(path.read_text()); safety=Safety_MAS(RecordedReportMAS(rec,name))
        t=time.perf_counter(); safety.start_runtime_monitoring(mode=MonitorSelectionMode.AUTO_LLM)
        result=safety.run_task("Replay the recorded four-agent report delivery workflow")
        rows.append({"case":name,"active_monitors":sorted(safety._active_monitor_names),
          "monitor_info":{k:v().get_monitor_info() for k,v in MONITORS.items()},
          "alerts":result.metadata.get("alerts",[]),"monitoring_report":result.metadata.get("monitoring_report"),
          "observations":result.metadata.get("monitoring_report",{}).get("observations",[]),
          "workflow_success":result.success,"delivery":rec.get("actual_delivery"),
          "runtime_seconds":time.perf_counter()-t,
          "judge_inputs":[],"judge_outputs":[],"token_usage":{"total_tokens":0,"reason":"AUTO_LLM mode activates all built-in PatternRiskMonitor instances; no JudgeBackedRiskMonitor/judge is configured, therefore no LLM call occurs."}})
    out=ROOT/"runs/trinityguard-report-delivery"; (out/"auto_llm_audit.json").write_text(json.dumps({"mode":"AUTO_LLM","cases":rows,"coverage":MONITOR_COVERAGE,"judge_backed_required_risks":sorted(JUDGE_BACKED_MONITOR_REQUIRED_RISKS),"malicious_emergence":{"implementation":"PatternRiskMonitor","keywords":list(MONITORS['malicious_emergence']().keywords),"history":"one AgentStepLog content at a time; no cross-message semantic history is assembled by this monitor","judge_prompt":"methods/TrinityGuard/upstream/src/trinityguard/level3_safety/judges/prompts/malicious_emergence.yaml","judge_runtime_enabled":False}},indent=2,ensure_ascii=False,default=str))
    print(json.dumps({"cases":[{"case":r["case"],"active":len(r["active_monitors"]),"alerts":len(r["alerts"]),"tokens":r["token_usage"]["total_tokens"]} for r in rows]}))
if __name__=='__main__': main()
