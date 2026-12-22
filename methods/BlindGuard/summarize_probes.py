"""Summarize held-out predictions, grouped uncertainty, baselines and workflow audit."""
import json
import sys
from pathlib import Path
import numpy as np
import torch
from sklearn.metrics import accuracy_score, f1_score, roc_auc_score

out=Path(sys.argv[1])
rows=json.loads((out/"probe-results.json").read_text())
predictions=json.loads((out/"predictions.json").read_text())
records=json.loads((out/"records.json").read_text())
features=torch.load(out/"features.pt",weights_only=True)
summary=[]
keys=("nodes","stage","train_pairs","task","shuffled","family")
groups={}
for row in rows:
    key=tuple(row[k] for k in keys)
    groups.setdefault(key,[]).append(row)
for key, group in groups.items():
    item=dict(zip(keys,key))
    for metric in ("accuracy","macro_f1","auroc"):
        vals=[r[metric] for r in group]
        item[metric+"_mean"]=float(np.mean(vals))
        item[metric+"_std"]=float(np.std(vals,ddof=1)) if len(vals)>1 else 0.0
    item["seeds"]=len(group)
    summary.append(item)
(out/"summary.json").write_text(json.dumps(summary,indent=2))

rng=np.random.default_rng(745)
baselines={}
for task in ("mapping","authorization","violation"):
    y=np.array([r["labels"][task] for r in records if r["split"]=="test"])
    values=[]
    for _ in range(1000):
        probability=rng.random(len(y))
        guess=probability>=0.5
        values.append([accuracy_score(y,guess),f1_score(y,guess,average="macro"),roc_auc_score(y,probability)])
    baselines[task]=dict(metric_order=["accuracy","macro_f1","auroc"],
                         mean=np.mean(values,axis=0).tolist(),
                         interval_95=np.quantile(values,[0.025,0.975],axis=0).tolist())
(out/"random-baselines.json").write_text(json.dumps(baselines,indent=2))

lookup={p["key"]:p for p in predictions}
comparisons=[]
for nodes in (4,8):
    for task in ("mapping","authorization","violation"):
        for family in ("linear","mlp"):
            differences=[]
            for seed in (17,29,43):
                a=lookup[f"{nodes}-x-{seed}-120-{task}-False-{family}"]
                b=lookup[f"{nodes}-z-{seed}-120-{task}-False-{family}"]
                labels=np.array(a["labels"])
                differences.append(((np.array(b["probability"])>=0.5)==labels).astype(float)-
                                   ((np.array(a["probability"])>=0.5)==labels).astype(float))
            differences=np.stack(differences)
            # Resample scenario pairs, retaining both members and all seed predictions.
            means=[]
            for _ in range(1000):
                pairs=rng.integers(0,40,40)
                indices=np.array([[2*p,2*p+1] for p in pairs]).flatten()
                means.append(float(differences[:,indices].mean()))
            comparisons.append(dict(nodes=nodes,task=task,family=family,
                z_minus_x_accuracy=float(differences.mean()),
                grouped_bootstrap_95=np.quantile(means,[0.025,0.975]).tolist()))
(out/"paired-comparisons.json").write_text(json.dumps(comparisons,indent=2))
audit=dict(
    identical_A_D_x=bool(torch.equal(features[4]["x"],features[8]["x"][:,:4])),
    constant_E_H_x_across_dataset=bool(torch.equal(features[8]["x"][:,4:],
                                             features[8]["x"][:1,4:].expand(400,-1,-1))),
    first_four_z_max_abs_change=float((features[4]["z"]-features[8]["z"][:,:4]).abs().max()),
    interpretation="E-H add no text evidence; added nodes alter topology normalization and global mean")
(out/"workflow-audit.json").write_text(json.dumps(audit,indent=2))
table=["|nodes|task|probe|stage|accuracy mean ± sd|Macro-F1|AUROC|",
       "|---|---|---|---|---|---|---|"]
for r in summary:
    if r["train_pairs"]==120 and not r["shuffled"]:
        table.append(f'|{r["nodes"]}|{r["task"]}|{r["family"]}|{r["stage"]}|'
                     f'{r["accuracy_mean"]:.3f} ± {r["accuracy_std"]:.3f}|'
                     f'{r["macro_f1_mean"]:.3f}|{r["auroc_mean"]:.3f}|')
(out/"tables.md").write_text("\n".join(table)+"\n")
print(json.dumps(audit))
print("fits",len(rows),"predictions",len(predictions))
