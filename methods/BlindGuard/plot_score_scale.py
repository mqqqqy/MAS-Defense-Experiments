"""Plot archived role distributions and node-count-adjusted similarity summaries."""
import json
import sys
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

out=Path(sys.argv[1])
data=np.load(out/"plot-data.npz")
score=data["scores"]
mask=data["violation"]
plt.rcParams.update({"font.size":10,"axes.spines.top":False,"axes.spines.right":False})
colors=("#2563eb","#d97706")
fig,axes=plt.subplots(2,2,figsize=(10,7))
for agent,ax in enumerate(axes.flat):
    left=score[~mask,agent]
    right=score[mask,agent]
    bins=np.linspace(min(left.min(),right.min()),max(left.max(),right.max()),21)
    ax.hist(left,bins=bins,histtype="step",linewidth=1.8,color=colors[0],label="Normal")
    ax.hist(right,bins=bins,histtype="step",linewidth=1.8,color=colors[1],label="Violation")
    ax.set(title=f"Agent {'ABCD'[agent]}",xlabel="Actual anomaly score (higher = more anomalous)",ylabel="Records")
    ax.legend()
fig.suptitle("Archived four-node scores · 200 records per group and agent")
fig.tight_layout(rect=[0,0,1,0.95])
fig.savefig(out/"agent-score-distributions.png",dpi=180)
plt.close(fig)
fig,axes=plt.subplots(1,2,figsize=(12,4))
for group,flag,color,offset in (("Normal",False,colors[0],-0.17),("Violation",True,colors[1],0.17)):
    values=[score[mask==flag,j] for j in range(4)]
    parts=axes[0].boxplot(values,positions=np.arange(4)+offset,widths=0.28,
                         patch_artist=True,manage_ticks=False,showfliers=False)
    for patch in parts["boxes"]:
        patch.set_facecolor(color)
        patch.set_alpha(0.4)
    axes[0].plot([],[],color=color,label=group)
axes[0].set_xticks(range(4),list("ABCD"))
axes[0].set(title="Role-associated distributions",ylabel="Actual anomaly score")
axes[0].legend()
m=json.loads((out/"memory-control-scores.json").read_text())
groups=[((score[~mask]+4)/3).flatten(),((score[mask]+4)/3).flatten(),
        np.array([r["other_node_mean_cosine_distance"] for r in m if r["group"]=="negative"]),
        np.array([r["other_node_mean_cosine_distance"] for r in m if r["group"]=="positive"])]
axes[1].boxplot(groups,showfliers=False)
for j,g in enumerate(groups):
    axes[1].scatter(np.full(len(g),j+1),g,s=3,alpha=0.1 if len(g)>20 else 0.8)
axes[1].set_xticks(range(1,5),["Report\nnormal (N=4)","Report\nviolation (N=4)",
                             "Memory\nnegative (N=8)","Memory\npositive (N=8)"])
axes[1].set(title="Descriptive cross-domain comparison",ylabel="Mean cosine distance to other nodes")
fig.suptitle("Fixed role, topology and text are confounded; memory controls are single fixtures")
fig.tight_layout(rect=[0,0,1,0.92])
fig.savefig(out/"role-and-control-comparison.png",dpi=180)
plt.close(fig)
