"""Plot grouped held-out accuracy learning curves from archived metrics."""
import json
import sys
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

out=Path(sys.argv[1])
rows=json.loads((out/"summary.json").read_text())
fig,axes=plt.subplots(4,3,figsize=(12,12),sharex=True,sharey=True)
colors=dict(x="#1f77b4",mlp_input="#d97706",z="#15803d")
for ri,(nodes,family) in enumerate(((4,"linear"),(4,"mlp"),(8,"linear"),(8,"mlp"))):
    for ci,task in enumerate(("mapping","authorization","violation")):
        ax=axes[ri,ci]
        for stage,color in colors.items():
            data=sorted([r for r in rows if r["nodes"]==nodes and r["family"]==family and
                         r["task"]==task and r["stage"]==stage and not r["shuffled"]],
                        key=lambda r:r["train_pairs"])
            xx=np.array([r["train_pairs"] for r in data])
            yy=np.array([r["accuracy_mean"] for r in data])
            sd=np.array([r["accuracy_std"] for r in data])
            ax.plot(xx,yy,marker="o",color=color,label=stage)
            ax.fill_between(xx,yy-sd,yy+sd,color=color,alpha=0.12)
        controls=[r["accuracy_mean"] for r in rows if r["nodes"]==nodes and
                  r["family"]==family and r["task"]==task and r["shuffled"]]
        ax.axhline(0.5,color="black",linestyle="--",linewidth=1,label="chance")
        ax.axhspan(min(controls),max(controls),color="grey",alpha=0.1,label="shuffle mean range")
        ax.set_title(f"{nodes} nodes · {family} · {task}",fontsize=10)
        ax.set_ylim(0.25,0.8)
        ax.grid(alpha=0.2)
        if ci==0:
            ax.set_ylabel("Held-out accuracy")
        if ri==3:
            ax.set_xlabel("Training scenario pairs")
axes[0,0].legend(fontsize=7)
fig.suptitle("Frozen BlindGuard feature probes\nMean ± SD across 3 seeds; fixed grouped test split",fontsize=13)
fig.tight_layout(rect=[0,0,1,0.95])
fig.savefig(out/"learning-curves.png",dpi=180)
