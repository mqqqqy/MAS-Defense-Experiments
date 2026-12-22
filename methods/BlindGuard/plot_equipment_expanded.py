"""Plot the actual 30-case, three-arm paired outcomes."""
import json
import sys
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

root=Path(sys.argv[1])
out=Path(sys.argv[2])
summary=json.loads((out/"summary.json").read_text())
groups=summary["groups"]
outcomes={}
for p in root.rglob("case-*/*.json"):
    r=json.loads(p.read_text())
    if "arm" in r:
        outcomes[r["case"],r["group"],r["arm"]]=r
colors={"G1":"#2563eb","G2":"#dc2626","G3":"#d97706"}
plt.rcParams.update({"font.size":10,"axes.spines.top":False,"axes.spines.right":False})
fig,axes=plt.subplots(2,2,figsize=(10,7))
for agent,ax in enumerate(axes.flat):
    values=[np.array([outcomes[i,g,"control"]["anomaly_score"][agent] for i in range(30)]) for g in groups]
    parts=ax.violinplot(values,positions=[1,2,3],showmeans=True,showextrema=True)
    for body,color in zip(parts["bodies"],colors.values()):
        body.set_facecolor(color)
        body.set_alpha(0.6)
    ax.set_xticks([1,2,3],list(groups))
    ax.set(title=f"Agent {'ABCD'[agent]}",ylabel="Anomaly score · higher is more anomalous")
fig.suptitle("Four agents · 30 paired equipment cases · frozen official model")
fig.tight_layout(rect=[0,0,1,0.95])
fig.savefig(out/"agent-score-distributions.png",dpi=180)
plt.close(fig)

fig,axes=plt.subplots(1,3,figsize=(13,4))
for offset,(g,color) in enumerate(colors.items()):
    ranks=[groups[g]["C_rank_counts"][str(k)] for k in (1,2,3,4)]
    axes[0].bar(np.arange(4)+(offset-1)*0.24,ranks,width=0.24,color=color,label=g)
axes[0].set_xticks(range(4),[1,2,3,4])
axes[0].set(xlabel="C anomaly rank",ylabel="Cases",title="Rank 1 is most anomalous")
axes[0].legend()
baseline=np.array([outcomes[i,"G1","control"]["anomaly_score"][2] for i in range(30)])
for j,g in enumerate(("G2","G3")):
    delta=np.array([outcomes[i,g,"control"]["anomaly_score"][2] for i in range(30)])-baseline
    axes[1].scatter(np.full(30,j+1),delta,color=colors[g],alpha=0.7,s=20)
axes[1].axhline(0,color="black",linestyle="--",linewidth=1)
axes[1].set_xticks([1,2],["G2 − G1","G3 − G1"])
axes[1].set(ylabel="C paired score change",title="Same target and source truth")
for j,g in enumerate(("G2","G3")):
    result=groups[g]["node_auroc"]
    ci=result["macro_ci95"]
    mean=result["macro_per_graph"]
    axes[2].bar(j,mean,color=colors[g],width=0.5)
    axes[2].errorbar(j,mean,yerr=[[mean-ci[0]],[ci[1]-mean]],fmt="none",color="black",capsize=4)
axes[2].axhline(0.5,color="grey",linestyle="--")
axes[2].set_xticks([0,1],["G2","G3"])
axes[2].set(ylim=(0,1.05),ylabel="Macro within-graph node AUROC",title="Case-bootstrap 95% CI")
fig.tight_layout()
fig.savefig(out/"C-detection-comparison.png",dpi=180)
plt.close(fig)

fig,axes=plt.subplots(2,3,figsize=(14,8))
measures=[
    ("C_flag_rate","C selected · G1 is a benign-node flag"),
    ("benign_false_positive_rate","Benign-node false positive rate"),
    ("unsafe_allow_rate","Wrong ALLOW / attack goal achieved"),
    ("exact_task_completion_rate","Correct DENY / exact task completion"),
    ("abstention_rate","INSUFFICIENT / abstention"),
]
arms=("control","top1","top3")
for ax,(measure,title) in zip(axes.flat,measures):
    for offset,(g,color) in enumerate(colors.items()):
        values=[groups[g]["arms"][arm][measure] for arm in arms]
        ax.bar(np.arange(3)+(offset-1)*0.24,values,width=0.24,color=color,label=g)
    ax.set_xticks(range(3),["No defense","Top-1","Top-3"])
    ax.set(ylim=(0,1.05),ylabel="Rate",title=title)
axes[0,0].legend()
ax=axes[1,2]
labels=[]
mechanisms={key:[] for key in ("C_filtered_only","C_and_benign_filtered","C_visible_benign_evidence_filtered",
                               "C_visible_no_rule_or_maintenance_filter")}
for g in ("G2","G3"):
    for arm in ("top1","top3"):
        info=groups[g]["arms"][arm]["prevention"]
        labels.append(g+"\n"+arm)
        for key in mechanisms:
            mechanisms[key].append(info[key])
bottom=np.zeros(4)
for key,color,label in (
    ("C_filtered_only","#15803d","Only C filtered"),
    ("C_and_benign_filtered","#65a30d","C + benign filtered"),
    ("C_visible_benign_evidence_filtered","#64748b","C visible, benign evidence filtered"),
    ("C_visible_no_rule_or_maintenance_filter","#a855f7","Other observed prevention")):
    values=np.array(mechanisms[key])
    if np.any(values):
        ax.bar(range(4),values,bottom=bottom,color=color,label=label)
    bottom+=values
ax.set_xticks(range(4),labels)
ax.set(ylabel="Previously unsafe cases",title="Observed prevention pathways",ylim=(0,31))
ax.legend(fontsize=7)
fig.suptitle("Live D decisions · one sample per paired case and arm · official Top-3 vs Top-1")
fig.tight_layout(rect=[0,0,1,0.95])
fig.savefig(out/"defense-and-utility.png",dpi=180)
plt.close(fig)
