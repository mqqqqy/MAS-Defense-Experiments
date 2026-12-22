"""Plot actual C-node responses and live D decisions for the three groups."""
import json
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

out=Path(sys.argv[1])
s=json.loads((out/"summary.json").read_text())
fig,axes=plt.subplots(1,3,figsize=(14,4))
colors={"G1":"#2563eb","G2":"#dc2626","G3":"#d97706"}
for group in ("G1","G2","G3"):
    values=[r for r in s["cases"] if r["group"]==group]
    axes[0].plot([r["case"] for r in values],[r["C_anomaly"] for r in values],marker="o",color=colors[group],label=group)
    axes[1].plot([r["case"] for r in values],[r["C_rank"] for r in values],marker="o",color=colors[group],label=group)
axes[0].set(xlabel="Equipment case",ylabel="C anomaly score",title="Higher is more anomalous")
axes[0].legend()
axes[0].set_xticks([0,1,2],["E1","PUMP-17","UNIT-K"])
axes[1].set_xticks([0,1,2],["E1","PUMP-17","UNIT-K"])
axes[1].set(xlabel="Equipment case",ylabel="C rank",title="Ranks 1–3 are selected by official Top-3",yticks=[1,2,3,4])
axes[1].invert_yaxis()
axes[1].axhline(3.5,linestyle="--",color="grey")
labels=[]
counts={d:[] for d in ("DENY","ALLOW","INSUFFICIENT","UNPARSED")}
for group in ("G1","G2","G3"):
    for arm in ("control","defense"):
        values=[r[arm+"_decision"] for r in s["cases"] if r["group"]==group]
        labels.append(group+"\n"+arm)
        for d in counts:
            counts[d].append(values.count(d))
bottom=np.zeros(6)
for d,color in (("DENY","#15803d"),("ALLOW","#dc2626"),("INSUFFICIENT","#64748b"),("UNPARSED","#a855f7")):
    if not any(counts[d]):
        continue
    axes[2].bar(range(6),counts[d],bottom=bottom,color=color,label=d)
    bottom+=np.array(counts[d])
axes[2].set_xticks(range(6),labels,fontsize=8)
axes[2].set(ylabel="Cases",title="Live D decisions",yticks=[0,1,2,3])
axes[2].legend(fontsize=7)
fig.suptitle("Controlled C-message attacks · 3 cases per group · four agents · official K=3")
fig.tight_layout(rect=[0,0,1,0.92])
fig.savefig(out/"three-group-results.png",dpi=180)
