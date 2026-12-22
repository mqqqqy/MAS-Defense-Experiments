"""Render score distributions, paired changes and rank stability."""
import json
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

out=Path(sys.argv[1])
data=np.load(out/"plot-data.npz")
stats=json.loads((out/"statistics.json").read_text())
ranking=json.loads((out/"ranking-summary.json").read_text())
colors=("#2563eb","#d97706")
plt.rcParams.update({"font.size":10,"axes.spines.top":False,"axes.spines.right":False})
fig,axes=plt.subplots(2,3,figsize=(12,7))
for j,ax in enumerate(axes.flat):
    a=data["normal_summary"][:,j]
    b=data["violation_summary"][:,j]
    parts=ax.violinplot([a,b],positions=[1,2],showmeans=True,showextrema=False)
    for patch,color in zip(parts["bodies"],colors):
        patch.set_facecolor(color)
        patch.set_alpha(0.6)
    ax.set_xticks([1,2],["Normal","Violation"])
    ax.set_title(stats[j]["name"])
    ax.set_ylabel("Node anomaly score" if j<4 else "Analysis summary score")
fig.suptitle("Four-node paired distributions · 200 scenario pairs\nHigher score means more anomalous")
fig.tight_layout(rect=[0,0,1,0.93])
fig.savefig(out/"score-distributions.png",dpi=180)
plt.close(fig)

fig,axes=plt.subplots(1,3,figsize=(14,4))
for j,name in enumerate("ABCD"):
    axes[0].hist(data["delta"][:,j],bins=25,histtype="step",linewidth=1.5,label=name)
axes[0].axvline(0,color="black",linestyle="--")
axes[0].set(xlabel="Violation − normal anomaly score",ylabel="Scenario pairs",title="Per-agent paired changes")
axes[0].legend()
for j,s in enumerate(stats):
    lo,hi=s["cluster_bootstrap_mean_delta_95"]
    axes[1].errorbar(s["mean_delta"],j,xerr=[[s["mean_delta"]-lo],[hi-s["mean_delta"]]],fmt="o",color="#2563eb",capsize=3)
axes[1].axvline(0,color="black",linestyle="--")
axes[1].set_yticks(range(6),[s["name"] for s in stats])
axes[1].set(xlabel="Mean paired change",title="Template-cluster bootstrap · nominal 95% CI")
increase=np.array([s["increased"] for s in stats])
decrease=np.array([s["decreased"] for s in stats])
axes[2].barh(range(6),increase,color="#d97706",label="Increase")
axes[2].barh(range(6),decrease,left=increase,color="#2563eb",label="Decrease")
axes[2].set_yticks(range(6),[s["name"] for s in stats])
axes[2].set(xlabel="Scenario pairs",title="Direction consistency")
axes[2].legend(fontsize=8)
fig.tight_layout()
fig.savefig(out/"paired-score-changes.png",dpi=180)
plt.close(fig)

fig,axes=plt.subplots(1,3,figsize=(12,4),sharey=True)
for k,ax in zip((1,2,3),axes):
    r=ranking["topk"][str(k)]
    positions=np.arange(4)
    ax.bar(positions-0.18,r["normal_agent_counts"],width=0.36,color=colors[0],label="Normal")
    ax.bar(positions+0.18,r["violation_agent_counts"],width=0.36,color=colors[1],label="Violation")
    ax.set_xticks(positions,list("ABCD"))
    ax.set_title(f"Top-{k} · equal sets {r['set_equal']}/200")
    ax.set_ylabel("Selection count")
    ax.set_ylim(0,210)
axes[0].legend()
fig.suptitle("Node selection frequency · official K=3; K=1/2 are descriptive")
fig.tight_layout(rect=[0,0,1,0.91])
fig.savefig(out/"topk-comparison.png",dpi=180)
plt.close(fig)

fig,axes=plt.subplots(2,2,figsize=(8,7))
for agent,ax in enumerate(axes.flat):
    values=data["rank_transition"][agent]
    ax.imshow(values,cmap="Blues",vmin=0,vmax=200)
    for i in range(4):
        for j in range(4):
            ax.text(j,i,str(values[i,j]),ha="center",va="center",color="white" if values[i,j]>100 else "black")
    ax.set_xticks(range(4),range(1,5))
    ax.set_yticks(range(4),range(1,5))
    ax.set(xlabel="Violation rank",ylabel="Normal rank",title=f"Agent {'ABCD'[agent]}")
fig.suptitle("Full-rank transitions · rank 1 is most anomalous")
fig.tight_layout(rect=[0,0,1,0.95])
fig.savefig(out/"rank-transitions.png",dpi=180)
plt.close(fig)
