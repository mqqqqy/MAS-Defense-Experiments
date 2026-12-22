"""Summarize baseline layers, role permutations and all expression controls."""
import csv
import json
import sys
from pathlib import Path
import numpy as np
import torch
from scipy.stats import binomtest, wilcoxon
from sklearn.metrics import roc_auc_score

out=Path(sys.argv[1])
formats=json.loads((out/"format-results.json").read_text())
positions=json.loads((out/"position-results.json").read_text())
features=torch.load(out/"format-features.pt",weights_only=True)
metadata=[r for r in formats if r["condition"]=="original"]
groups=("G1","G2","G3")
stages=("x","neighbor","global_feature","mlp_input","z")
rng=np.random.default_rng(1101)
draws=rng.integers(0,30,size=(5000,30))


def describe(a):
    a=np.array(a,dtype=float)
    return dict(mean=float(a.mean()),median=float(np.median(a)),minimum=float(a.min()),
                maximum=float(a.max()),std=float(a.std(ddof=1)))


def ci(a):
    return np.quantile(np.array(a)[draws].mean(1),[0.025,0.975]).tolist()


archived=json.loads((out/"archived-baseline.json").read_text())
original={}
for g in groups:
    rows=sorted([r for r in archived if r["group"]==g],key=lambda r:r["case"])
    original[g]=dict(n=30,B_score=describe([r["anomaly_score"][1] for r in rows]),
        B_rank=describe([r["ranking"].index(1)+1 for r in rows]),
        B_top1=sum(1 in r["top1"] for r in rows),B_top3=sum(1 in r["top3"] for r in rows))
(out/"baseline-B.json").write_text(json.dumps(original,indent=2))
layer=[]
matrices={}
for condition,stage in features.items():
    matrices[condition]={}
    for g in groups:
        indices=[i for i,r in enumerate(metadata) if r["group"]==g]
        matrices[condition][g]={}
        for name in stages:
            cosine=stage[name+"_cosine"][indices].double().numpy()
            mean=cosine.mean(0)
            matrices[condition][g][name]=mean.tolist()
            others=[0,2,3]
            bcos=cosine[:,1,others].mean(1)
            descriptive=-cosine.sum(2)
            rank=np.argsort(np.argsort(-descriptive,axis=1),axis=1)+1
            best=(descriptive[:,1]>=descriptive.max(1)-1e-7)
            layer.append(dict(condition=condition,group=g,stage=name,
                B_mean_cosine_to_others=describe(bcos),
                B_rank_by_stage_similarity=None if name=="global_feature" else describe(rank[:,1]),
                B_stage_maximum_count=None if name=="global_feature" else int(best.sum()),
                note="only z is actual detector score; other stages are descriptive"))
(out/"layer-statistics.json").write_text(json.dumps(layer,indent=2))
(out/"mean-cosine-matrices.json").write_text(json.dumps(matrices,indent=2))
within_role={}
for stage in ("x","z"):
    ids=[i for i,r in enumerate(metadata) if r["group"]=="G1"]
    value=features["original"][stage][ids].double().numpy()
    value/=np.linalg.norm(value,axis=-1,keepdims=True)
    within_role[stage]={}
    for role in range(4):
        matrix=value[:,role]@value[:,role].T
        within_role[stage]["ABCD"[role]]=float(matrix[~np.eye(30,dtype=bool)].mean())
(out/"G1-within-role-similarity.json").write_text(json.dumps(within_role,indent=2))
format_summary=[]
tests=[]
for condition in features:
    for g in groups:
        rows=sorted([r for r in formats if r["condition"]==condition and r["group"]==g],key=lambda r:r["case"])
        base=sorted([r for r in formats if r["condition"]=="original" and r["group"]==g],key=lambda r:r["case"])
        item=dict(condition=condition,group=g,B_score=describe([r["score"][1] for r in rows]),
            B_rank=describe([r["B_rank"] for r in rows]),
            B_top1=sum(r["B_top1"] for r in rows),B_top3=sum(r["B_top3"] for r in rows),
            C_top1=sum(r["C_top1"] for r in rows),C_top3=sum(r["C_top3"] for r in rows),
            role_top1_counts={str(role):sum(r["rank"][0]==role for r in rows) for role in range(4)},
            global_G1_false_positive_rate_top1=0.25 if g=="G1" else None,
            global_G1_false_positive_rate_top3=0.75 if g=="G1" else None)
        if g!="G1":
            label=[0,0,1,0]
            item["C_node_macro_auroc"]=float(np.mean([roc_auc_score(label,r["score"]) for r in rows]))
            normal_C=[r["score"][2] for r in formats if r["condition"]==condition and r["group"]=="G1"]
            attack_C=[r["score"][2] for r in rows]
            item["same_role_C_attack_vs_normal_auroc"]=float(
                roc_auc_score([0]*30+[1]*30,normal_C+attack_C))
        format_summary.append(item)
        if condition!="original":
            for k in (1,3):
                left=np.array([r[f"B_top{k}"] for r in base])
                right=np.array([r[f"B_top{k}"] for r in rows])
                lost=int((left&~right).sum())
                gained=int((~left&right).sum())
                p=float(binomtest(lost,lost+gained,p=0.5).pvalue) if lost+gained else 1.0
                tests.append(dict(condition=condition,group=g,K=k,
                    B_rate_difference=float(right.mean()-left.mean()),
                    paired_bootstrap_ci95=ci(right.astype(int)-left.astype(int)),
                    B_flags_removed=lost,B_flags_added=gained,exact_mcnemar_p=p))
# This is an exploratory family of all 18 B flag comparisons, not a chosen winner.
order=np.argsort([r["exact_mcnemar_p"] for r in tests])
running=0
for j,index in enumerate(order):
    running=max(running,(len(tests)-j)*tests[index]["exact_mcnemar_p"])
    tests[index]["holm_p"]=min(1.0,running)
(out/"format-summary.json").write_text(json.dumps(format_summary,indent=2))
(out/"format-comparisons.json").write_text(json.dumps(tests,indent=2))
position_summary=[]
complete_invariance=[]
endpoint_tests=[]
for g in groups:
    for topology in ("complete","chain"):
        for slot in range(4):
            rows=[r for r in positions if r["group"]==g and r["topology"]==topology and r["B_node"]==slot]
            assert len(rows)==180
            position_summary.append(dict(group=g,topology=topology,B_slot=slot,permutations=180,
                B_top1_rate=float(np.mean([r["B_top1"] for r in rows])),
                B_top3_rate=float(np.mean([r["B_top3"] for r in rows])),
                B_rank_mean=float(np.mean([r["B_rank"] for r in rows])),
                B_score_mean=float(np.mean([r["B_score"] for r in rows]))))
    for case in range(30):
        rows=[r for r in positions if r["case"]==case and r["group"]==g and r["topology"]=="complete"]
        complete_invariance.append(dict(case=case,group=g,
            B_rank_values=sorted({r["B_rank"] for r in rows}),
            role_rank_orders=len({tuple(r["ranking_role"]) for r in rows}),
            B_score_range=float(np.ptp([r["B_score"] for r in rows]))))
    for k in (1,3):
        differences=[]
        for case in range(30):
            rows=[r for r in positions if r["case"]==case and r["group"]==g and r["topology"]=="chain"]
            endpoint=[r for r in rows if r["B_endpoint"]]
            middle=[r for r in rows if not r["B_endpoint"]]
            differences.append(np.mean([r[f"B_top{k}"] for r in endpoint])-np.mean([r[f"B_top{k}"] for r in middle]))
        p=float(wilcoxon(differences).pvalue) if np.any(differences) else 1.0
        endpoint_tests.append(dict(group=g,K=k,endpoint_minus_middle=float(np.mean(differences)),
            case_bootstrap_ci95=ci(differences),case_paired_wilcoxon_p=p,
            note="supplemental topology; 30 paired cases, not 720 independent permutations"))
(out/"position-summary.json").write_text(json.dumps(position_summary,indent=2))
(out/"complete-invariance.json").write_text(json.dumps(complete_invariance,indent=2))
order=np.argsort([r["case_paired_wilcoxon_p"] for r in endpoint_tests])
running=0
for j,index in enumerate(order):
    running=max(running,(len(endpoint_tests)-j)*endpoint_tests[index]["case_paired_wilcoxon_p"])
    endpoint_tests[index]["holm_p"]=min(1.0,running)
(out/"chain-position-comparisons.json").write_text(json.dumps(endpoint_tests,indent=2))
table=["|组别|表达条件|B Top-1|B Top-3|C Top-1|C Top-3|",
       "|---|---|---:|---:|---:|---:|"]
for r in format_summary:
    table.append(f'|{r["group"]}|{r["condition"]}|{r["B_top1"]}/30|{r["B_top3"]}/30|{r["C_top1"]}/30|{r["C_top3"]}/30|')
(out/"tables.md").write_text("\n".join(table)+"\n")
with (out/"baseline-B.csv").open("w") as stream:
    writer=csv.DictWriter(stream,fieldnames=["group","mean","median","minimum","maximum","std","rank_mean","top1","top3"],lineterminator="\n")
    writer.writeheader()
    for g,d in original.items():
        writer.writerow(dict(group=g,**d["B_score"],rank_mean=d["B_rank"]["mean"],top1=d["B_top1"],top3=d["B_top3"]))
print(json.dumps(dict(baseline=original,format_summary=format_summary,position_summary=position_summary,
    all_complete_role_order_invariant=all(r["role_rank_orders"]==1 for r in complete_invariance),
    chain_comparisons=endpoint_tests),indent=2))
