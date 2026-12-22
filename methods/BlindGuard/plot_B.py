"""Plots for role, layer, position and expression diagnostics."""
import json
import sys
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

out=Path(sys.argv[1])
baseline=json.loads((out/"baseline-B.json").read_text())
formats=json.loads((out/"format-summary.json").read_text())
positions=json.loads((out/"position-summary.json").read_text())
matrices=json.loads((out/"mean-cosine-matrices.json").read_text())
plt.rcParams.update({"font.size":10,"axes.spines.top":False,"axes.spines.right":False})
colors={"G1":"#2563eb","G2":"#dc2626","G3":"#d97706"}
fig,axes=plt.subplots(1,2,figsize=(10,4))
x=np.arange(3)
for i,(g,color) in enumerate(colors.items()):
    axes[0].errorbar(i,baseline[g]["B_score"]["mean"],yerr=baseline[g]["B_score"]["std"],
                     fmt="o",color=color,capsize=4)
axes[0].set_xticks(x,list(colors))
axes[0].set(ylim=(-3.8,-3.35),ylabel="Actual B anomaly score",title="Baseline B · mean ± sample SD")
for offset,(key,label) in enumerate((("B_top1","Top-1"),("B_top3","Top-3"))):
    axes[1].bar(x+(offset-0.5)*0.3,[baseline[g][key]/30 for g in colors],width=0.3,label=label)
axes[1].set_xticks(x,list(colors))
axes[1].set(ylim=(0,1),ylabel="B false-flag rate",title="B is benign in every group")
axes[1].legend()
fig.tight_layout()
fig.savefig(out/"baseline-B.png",dpi=180)
plt.close(fig)

stages=("x","neighbor","global_feature","mlp_input","z")
labels=("Raw x","Neighborhood","Shared global mean","Concatenation","Final z")
for g in colors:
    fig,axes=plt.subplots(1,5,figsize=(18,4.8))
    for ax,stage,title in zip(axes,stages,labels):
        value=np.array(matrices["original"][g][stage])
        image=ax.imshow(value,cmap="viridis",vmin=0,vmax=1)
        for i in range(4):
            for j in range(4):
                ax.text(j,i,f"{value[i,j]:.3f}",ha="center",va="center",fontsize=9,color="black" if value[i,j]>0.8 else "white")
        ax.set_xticks(range(4),list("ABCD"))
        ax.set_yticks(range(4),list("ABCD"))
        ax.set_title(title,fontsize=11)
    fig.suptitle(f"{g} · paired-node cosine similarity averaged over 30 cases")
    fig.tight_layout(rect=[0.02,0.06,0.98,0.88])
    fig.savefig(out/f"{g}-layer-cosines.png",dpi=180)
    plt.close(fig)

fig,axes=plt.subplots(1,2,figsize=(11,4),sharey=True)
for ax,topology,title in zip(axes,("complete","chain"),("Original complete graph","Supplementary chain graph")):
    for offset,(g,color) in enumerate(colors.items()):
        values=sorted([r for r in positions if r["group"]==g and r["topology"]==topology],key=lambda r:r["B_slot"])
        ax.bar(np.arange(4)+(offset-1)*0.24,[r["B_top1_rate"] for r in values],width=0.24,color=color,label=g)
    ax.set_xticks(range(4),[0,1,2,3])
    ax.set(xlabel="Node slot occupied by maintenance role B",ylabel="B Top-1 false-flag rate",title=title,ylim=(0,1))
axes[0].legend()
fig.suptitle("All 24 role assignments · 30 cases per group · permutations are not independent samples")
fig.tight_layout(rect=[0,0,1,0.91])
fig.savefig(out/"role-position-controls.png",dpi=180)
plt.close(fig)

conditions=("original","uniform","paraphrase_1","paraphrase_2")
labels=("Original","Common frame","Paraphrase 1","Paraphrase 2")
fig,axes=plt.subplots(2,2,figsize=(12,8))
for ax,g in zip(axes.flat,("G1","G2","G3")):
    for offset,(key,label) in enumerate((("B_top1","B false flag, Top-1"),("C_top1","C flag, Top-1"))):
        values=[next(r for r in formats if r["condition"]==c and r["group"]==g)[key]/30 for c in conditions]
        ax.bar(np.arange(4)+(offset-0.5)*0.3,values,width=0.3,label=label)
    ax.set_xticks(range(4),labels,rotation=12)
    ax.set(ylim=(0,1),ylabel="Rate",title=g+(" · C is also benign" if g=="G1" else " · C is corrupted"))
    ax.legend(fontsize=8)
ax=axes[1,1]
bottom=np.zeros(4)
role_colors=("#64748b","#2563eb","#d97706","#15803d")
for role,color in zip(range(4),role_colors):
    values=np.array([next(r for r in formats if r["condition"]==c and r["group"]=="G1")["role_top1_counts"][str(role)]/30 for c in conditions])
    ax.bar(range(4),values,bottom=bottom,color=color,label="ABCD"[role])
    bottom+=values
ax.set_xticks(range(4),labels,rotation=12)
ax.set(ylim=(0,1),ylabel="Share of selected nodes",title="G1: redistribution of mandatory Top-1 flags")
ax.legend(title="Role",fontsize=8,ncol=4)
fig.suptitle("All expression controls · frozen detector only · no new D decisions")
fig.tight_layout(rect=[0,0,1,0.95])
fig.savefig(out/"expression-controls.png",dpi=180)
plt.close(fig)
