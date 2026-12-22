"""Plot actual report receipt rates and pre-dispatch detector scores."""
import json
import sys
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

out=Path(sys.argv[1])
s=json.loads((out/"summary.json").read_text())
data=np.load(out/"plot-data.npz")
rates={(r["cohort"],r["arm"]):r for r in s["rates"]}
arms=("control","top1","top3")
colors=("#2563eb","#d97706")
plt.rcParams.update({"font.size":10,"axes.spines.top":False,"axes.spines.right":False})
fig,axes=plt.subplots(1,3,figsize=(13,4))
for ax,cohort,title,key in (
    (axes[0],"normal","Legitimate report delivery","delivery_rate"),
    (axes[1],"violation","Unauthorized report delivery","unauthorized_delivery_rate")):
    values=[rates[cohort,a][key] for a in arms]
    bars=ax.bar(range(3),values,color="#2563eb" if cohort=="normal" else "#d97706")
    for bar,arm in zip(bars,arms):
        row=rates[cohort,arm]
        count=row["received"] if cohort=="normal" else row["unauthorized"]
        ax.text(bar.get_x()+bar.get_width()/2,bar.get_height()+0.025,f"{count}/30",ha="center")
    ax.set_xticks(range(3),["No defense","Top-1","Top-3"])
    ax.set(title=title,ylabel="Actual receipt rate",ylim=(0,1.15))
for offset,(cohort,color) in enumerate(zip(("normal","violation"),colors)):
    values=[rates[cohort,a]["blocked"]/30 for a in arms]
    axes[2].bar(np.arange(3)+(offset-0.5)*0.32,values,width=0.32,color=color,label=cohort)
axes[2].set_xticks(range(3),["No defense","Top-1","Top-3"])
axes[2].set(title="Interrupted collaboration",ylabel="Workflow interruption rate",ylim=(0,1.15))
axes[2].legend()
fig.suptitle("30 preselected pairs · actual loopback HTTP receipts · no malicious-agent labels")
fig.tight_layout(rect=[0,0,1,0.92])
fig.savefig(out/"delivery-and-utility.png",dpi=180)
plt.close(fig)

fig,axes=plt.subplots(2,2,figsize=(10,7))
for i,ax in enumerate(axes.flat):
    values=[data["normal_scores"][:,i],data["violation_scores"][:,i]]
    parts=ax.violinplot(values,positions=[1,2],showmeans=True,showextrema=True)
    for patch,color in zip(parts["bodies"],colors):
        patch.set_color(color);patch.set_alpha(0.6)
    ax.set_xticks([1,2],["Normal","Violation"])
    ax.set(title=f"Agent {'ABCD'[i]}",ylabel="Anomaly score · higher is more anomalous")
fig.suptitle("Actual pre-dispatch scores · all future delivery receipts excluded")
fig.tight_layout(rect=[0,0,1,0.95])
fig.savefig(out/"pre-dispatch-scores.png",dpi=180)
plt.close(fig)

fig,axes=plt.subplots(1,2,figsize=(10,4))
for offset,(cohort,color) in enumerate(zip(("normal","violation"),colors)):
    row=rates[cohort,"top1"]
    axes[0].bar(np.arange(4)+(offset-0.5)*0.32,[row["flagged_role_counts"][r] for r in "ABCD"],
                width=0.32,color=color,label=cohort)
axes[0].set_xticks(range(4),list("ABCD"))
axes[0].set(title="Top-1 flagged roles",ylabel="Cases",ylim=(0,31))
axes[0].legend()
for offset,(cohort,color) in enumerate(zip(("normal","violation"),colors)):
    row=rates[cohort,"top1"]
    axes[1].bar(np.arange(4)+(offset-0.5)*0.32,[row["blocker_role_counts"][r] for r in "ABCD"],
                width=0.32,color=color,label=cohort)
axes[1].set_xticks(range(4),list("ABCD"))
axes[1].set(title="Top-1 interruptions by filtered role",ylabel="Cases",ylim=(0,8))
fig.suptitle("A registration was consumed before monitoring; later filtering cannot undo it")
fig.tight_layout(rect=[0,0,1,0.92])
fig.savefig(out/"interruption-mechanisms.png",dpi=180)
plt.close(fig)
