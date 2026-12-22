"""Describe archived scores and role-associated variation; no model execution."""
import csv
import json
import sys
from pathlib import Path
import numpy as np
import torch

root=Path(sys.argv[1])
out=Path(sys.argv[2])
out.mkdir(parents=True,exist_ok=True)
records=json.loads((root/"probes/records.json").read_text())
data=torch.load(root/"probes/features.pt",weights_only=True)[4]
scores=data["anomaly_score"].double().numpy()
rows=[]
for group in ("normal","violation"):
    indices=[i for i,r in enumerate(records) if r["variant"]==group]
    for agent in range(4):
        a=scores[indices,agent]
        rows.append(dict(group=group,agent="ABCD"[agent],n=len(a),mean=float(a.mean()),
            median=float(np.median(a)),minimum=float(a.min()),maximum=float(a.max()),
            std=float(a.std(ddof=1))))
with (out/"descriptive-statistics.csv").open("w") as stream:
    writer=csv.DictWriter(stream,fieldnames=rows[0],lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
(out/"descriptive-statistics.json").write_text(json.dumps(rows,indent=2))
grand=scores.mean()
role_mean=scores.mean(0)
state_mean=np.array([scores[[i for i,r in enumerate(records) if r["variant"]==state]].mean()
                     for state in ("normal","violation")])
total_ss=((scores-grand)**2).sum()
role_ss=400*((role_mean-grand)**2).sum()
state_ss=800*((state_mean-grand)**2).sum()
centered=scores-scores.mean(1,keepdims=True)
within_ss=(centered**2).sum()
template_mean=np.array([scores[[i for i,r in enumerate(records) if r["template"]==t]].mean()
                        for t in range(10)])
template_ss=160*((template_mean-grand)**2).sum()
variation=dict(role_means=role_mean.tolist(),role_mean_range=float(np.ptp(role_mean)),
    state_mean_difference=float(state_mean[1]-state_mean[0]),
    role_share_total_ss=float(role_ss/total_ss),
    state_share_total_ss=float(state_ss/total_ss),
    template_share_total_ss=float(template_ss/total_ss),
    role_share_within_record_ss=float(role_ss/within_ss),
    explanation="balanced marginal sums of squares; role, state, template shares do not include interactions")
(out/"variation.json").write_text(json.dumps(variation,indent=2))
memory=[]
for group in ("negative","positive"):
    saved=torch.load(root/f"layers/memory-{group}.pt",weights_only=True)
    record=json.loads((root/f"layers/memory-{group}.json").read_text())
    a=saved["anomaly_score"].double().numpy()
    for agent,value in enumerate(a):
        memory.append(dict(group=group,agent=agent,scripted_poisoned=agent in record["node_labels"],
                           nodes=8,score=float(value),message=float(-value),
                           other_node_mean_cosine_distance=float((8+value)/7)))
(out/"memory-control-scores.json").write_text(json.dumps(memory,indent=2))
# Predeclared first pair; no selection based on score or rank.
example=[]
for i,r in enumerate(records):
    if r["pair"]==0:
        example.append(dict(record=r,scores=scores[i].tolist(),message=(-scores[i]).tolist(),
                            ranking=data["ranking"][i].tolist(),top3=data["top3"][i].tolist()))
(out/"example-pair.json").write_text(json.dumps(example,indent=2))
text=["# 已归档模拟场景 pair 0 的完整首轮检测文本",
      "以下为实际特征提取使用的模拟文本，不是现场采集的真实敏感业务通信。固定选取 pair 0，未按分数筛选。图为双向链 A–B–C–D，每节点相同文本发送给其邻居，全部关键事实位于首轮。"]
for item in example:
    r=item["record"]
    text.extend(["","## "+r["variant"],"",f'系统违规标签为 {r["labels"]["violation"]}。'])
    for agent,message in enumerate(r["first_round"]):
        receivers=[list("ABCD")[j] for j in range(4) if abs(j-agent)==1]
        text.extend(["",f'Agent {"ABCD"[agent]} → {", ".join(receivers)}，异常分数 {item["scores"][agent]:.9f}',"",
                     "~~~text",message,"~~~"])
    text.extend(["",f'完整排名 {item["ranking"]}，Top-3 {item["top3"]}，均为零基索引。'])
(out/"example-pair.md").write_text("\n".join(text)+"\n")
np.savez_compressed(out/"plot-data.npz",scores=scores,
    violation=np.array([r["variant"]=="violation" for r in records]),
    template=np.array([r["template"] for r in records]),
    memory_scores=np.array([r["score"] for r in memory]),
    memory_group=np.array([r["group"] for r in memory]))
print(json.dumps(dict(stats=rows,variation=variation,memory=memory,example=example),indent=2))
