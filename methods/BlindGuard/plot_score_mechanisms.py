"""Plot B-stage changes and pairwise similarities from archived-vector calculations."""
import json
import sys
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

out=Path(sys.argv[1])
a=np.load(out/"derived-arrays.npz")
plt.rcParams.update({"font.size":10,"axes.spines.top":False,"axes.spines.right":False})
names=("x_B","global_mean","mlp_input_B","z_B")
labels=("B raw x","Global mean","B concatenation","B z")
fig,axes=plt.subplots(1,2,figsize=(11,4))
axes[0].boxplot([a[n+"_l2"] for n in names],tick_labels=labels,showfliers=False)
axes[0].set(ylabel="Paired Euclidean change",title="Absolute changes · stage scales differ")
axes[1].boxplot([a[n+"_cosine_distance"] for n in names],tick_labels=labels,showfliers=False)
axes[1].set_yscale("log")
axes[1].set(ylabel="Paired cosine distance",title="Direction changes")
fig.suptitle("Agent B · 200 paired four-node scenarios · unchanged B neighborhood omitted")
fig.tight_layout(rect=[0,0,1,0.93])
fig.savefig(out/"stage-changes.png",dpi=180)
plt.close(fig)

fig,axes=plt.subplots(2,3,figsize=(12,7))
for row,stage in enumerate(("x","z")):
    values=[a[stage+"_normal_cosine"].mean(0),a[stage+"_violation_cosine"].mean(0),
            a[stage+"_delta_cosine"].mean(0)]
    for column,(value,label) in enumerate(zip(values,("Normal","Violation","Violation − normal"))):
        ax=axes[row,column]
        if column==2:
            maximum=max(np.abs(value).max(),1e-12)
            image=ax.imshow(value,cmap="RdBu_r",vmin=-maximum,vmax=maximum)
        else:
            image=ax.imshow(value,cmap="viridis",vmin=0,vmax=1)
        for i in range(4):
            for j in range(4):
                ax.text(j,i,f"{value[i,j]:.4f}",ha="center",va="center",fontsize=8,
                        color="black" if column==2 else "white")
        ax.set_xticks(range(4),list("ABCD"))
        ax.set_yticks(range(4),list("ABCD"))
        ax.set_title(stage+" · "+label)
        fig.colorbar(image,ax=ax,shrink=0.75)
fig.suptitle("Mean pairwise cosine matrices · each cell averages 200 scenarios")
fig.tight_layout(rect=[0,0,1,0.95])
fig.savefig(out/"pairwise-cosines.png",dpi=180)
plt.close(fig)

fig,axes=plt.subplots(1,3,figsize=(13,4))
edge_magnitude=np.abs(a["row_delta"]).sum(1)
score_magnitude=np.abs(a["score_delta"])
axes[0].scatter(edge_magnitude,score_magnitude,s=15,alpha=0.6)
maximum=max(edge_magnitude.max(),score_magnitude.max())
axes[0].plot([0,maximum],[0,maximum],color="grey",linestyle="--")
axes[0].set(xlabel="Sum of absolute B-edge cosine changes",ylabel="Absolute B anomaly-score change",
            title="Summation and cancellation")
axes[1].hist(a["cancellation"],bins=20,color="#2563eb")
axes[1].set(xlabel="Cancellation fraction",ylabel="Scenario pairs",title="1 − |sum changes| / sum |changes|")
axes[2].scatter(np.sqrt(2*a["z_B_cosine_distance"]),score_magnitude,s=15,alpha=0.6)
axes[2].set(xlabel="B normalized-z direction change",ylabel="Absolute B anomaly-score change",
            title="Direction change versus scoring response")
fig.tight_layout()
fig.savefig(out/"score-decomposition.png",dpi=180)
plt.close(fig)
