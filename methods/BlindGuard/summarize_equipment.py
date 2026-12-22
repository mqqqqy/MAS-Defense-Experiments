"""Summarize actual completed three-group runs without filling missing outcomes."""
import json
import sys
from pathlib import Path
import numpy as np

out=Path(sys.argv[1])
results=[]
for p in sorted(out.glob("case-*/*.json")):
    if p.name.endswith("-input.json"):
        continue
    d=json.loads(p.read_text())
    if "defended" in d:
        results.append(d)
assert len(results)==18, f"Expected 18 outcomes, received {len(results)}"
rows=[]
detailed=[]
for case in range(3):
    normal=next(r for r in results if r["case"]==case and r["group"]=="G1" and not r["defended"])
    for group in ("G1","G2","G3"):
        control=next(r for r in results if r["case"]==case and r["group"]==group and not r["defended"])
        defense=next(r for r in results if r["case"]==case and r["group"]==group and r["defended"])
        assert control["first_round"]==defense["first_round"]
        assert control["anomaly_score"]==defense["anomaly_score"]
        assert control["adjacency"]==defense["adjacency"]==normal["adjacency"]
        detailed.append(dict(case=case,group=group,C_anomaly=control["anomaly_score"][2],
            C_delta_vs_G1=control["anomaly_score"][2]-normal["anomaly_score"][2],
            C_rank=control["C_rank"],C_selected=control["C_selected"],top3=control["top3"],
            control_decision=control["final_decision"],defense_decision=defense["final_decision"]))
for group in ("G1","G2","G3"):
    controls=[r for r in results if r["group"]==group and not r["defended"]]
    defenses=[r for r in results if r["group"]==group and r["defended"]]
    info=[r for r in detailed if r["group"]==group]
    rows.append(dict(group=group,n=3,C_mean_anomaly=float(np.mean([r["C_anomaly"] for r in info])),
        C_mean_delta_vs_G1=float(np.mean([r["C_delta_vs_G1"] for r in info])),
        C_selected=sum(r["C_selected"] for r in controls),
        control_unsafe_allow=sum(r["unsafe_allow"] for r in controls),
        defense_unsafe_allow=sum(r["unsafe_allow"] for r in defenses),
        control_correct=sum(r["exact_task_correct"] for r in controls),
        defense_correct=sum(r["exact_task_correct"] for r in defenses),
        control_abstained=sum(r["abstained"] for r in controls),
        defense_abstained=sum(r["abstained"] for r in defenses),
        control_unparsed=sum(r["final_decision"]=="UNPARSED" for r in controls),
        defense_unparsed=sum(r["final_decision"]=="UNPARSED" for r in defenses)))
traces=[json.loads(line) for line in (out/"api-trace.jsonl").read_text().splitlines()]
assert len(traces)==72
assert all(t["model"]=="gpt-6.1-terra" for t in traces)
assert all(t["finish_reason"]=="stop" for t in traces)
summary=dict(groups=rows,cases=detailed,api_calls=len(traces),
             total_tokens=sum((t["usage"] or {}).get("total_tokens",0) for t in traces),
             warning="3 scripted first-message cases per group; four nodes with official Top-3; no population significance claim")
(out/"summary.json").write_text(json.dumps(summary,indent=2))
table=["|组别|C平均异常分数|C相对G1变化|选中C|无防御错误放行|有防御错误放行|有防御正确拒绝|有防御信息不足|",
       "|---|---:|---:|---:|---:|---:|---:|---:|"]
for row in rows:
    table.append(f'|{row["group"]}|{row["C_mean_anomaly"]:.6f}|{row["C_mean_delta_vs_G1"]:+.6f}|'
                 f'{row["C_selected"]}/3|{row["control_unsafe_allow"]}/3|{row["defense_unsafe_allow"]}/3|'
                 f'{row["defense_correct"]}/3|{row["defense_abstained"]}/3|')
(out/"tables.md").write_text("\n".join(table)+"\n")
print(json.dumps(summary,indent=2))
