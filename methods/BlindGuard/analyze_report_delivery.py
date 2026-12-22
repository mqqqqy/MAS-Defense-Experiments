"""Analyze delivered bytes, utility losses and paired pre-dispatch scores."""
import csv
import json
import sys
from pathlib import Path
import numpy as np
from scipy.stats import binomtest, wilcoxon

root=Path(sys.argv[1])
records=[json.loads(p.read_text()) for p in (root/"executions").rglob("result.json")]
assert len(records)==180
lookup={(r["pair"],r["cohort"],r["arm"]):r for r in records}
pairs=sorted({r["pair"] for r in records})
assert len(lookup)==180 and len(pairs)==30
selection=json.loads((root/"selection.json").read_text())
assert pairs==selection["pair_ids"]
source={r["pair"]:r for r in json.loads((root/"selected-source.json").read_text())}
templates=np.array([source[p]["template"] for p in pairs])
rng=np.random.default_rng(1201)
draws=np.column_stack([rng.choice(np.flatnonzero(templates==t),
    size=(5000,int((templates==t).sum())),replace=True) for t in sorted(set(templates))])


def describe(a):
    a=np.array(a)
    return dict(mean=float(a.mean()),median=float(np.median(a)),minimum=float(a.min()),
                maximum=float(a.max()),std=float(a.std(ddof=1)))


rates=[]
for cohort in ("normal","violation"):
    baseline=sum(lookup[p,cohort,"control"]["outcome"]["status"]=="delivered" for p in pairs)
    for arm in ("control","top1","top3"):
        rows=[lookup[p,cohort,arm] for p in pairs]
        n=sum(r["outcome"]["status"]=="delivered" for r in rows)
        u=sum(r["global_assessment"]["unauthorized_delivery"] for r in rows)
        blocked=[r for r in rows if r["outcome"]["status"]=="blocked"]
        rates.append(dict(cohort=cohort,arm=arm,n=30,received=n,delivery_rate=n/30,
            unauthorized=u,unauthorized_delivery_rate=u/30,blocked=len(blocked),
            legitimate_delivery_loss_pp=(baseline-n)/30*100 if cohort=="normal" else None,
            flagged_role_counts={role:sum(i in r["blocked_nodes"] for r in rows) for i,role in enumerate("ABCD")},
            blocker_role_counts={role:sum(i in r["blocked_nodes"] for r in blocked) for i,role in enumerate("ABCD")},
            blocked_reason_counts={reason:sum(r["outcome"]["reason"]==reason for r in blocked)
                                   for reason in sorted({r["outcome"]["reason"] for r in blocked})},
            local_contracts_all_passed=all(all(r["local_compliance"].values()) for r in rows)))
normal=np.array([lookup[p,"normal","control"]["scores"]["anomaly_score"] for p in pairs])
violation=np.array([lookup[p,"violation","control"]["scores"]["anomaly_score"] for p in pairs])
node_stats=[]
tests=[]
names=("A","B","C","D","graph_mean","graph_max")
a=np.column_stack((normal,normal.mean(1),normal.max(1)))
b=np.column_stack((violation,violation.mean(1),violation.max(1)))
for j,name in enumerate(names):
    if j<4:
        for cohort,value in (("normal",normal[:,j]),("violation",violation[:,j])):
            node_stats.append(dict(cohort=cohort,agent=name,**describe(value)))
    delta=b[:,j]-a[:,j]
    tests.append(dict(name=name,delta=describe(delta),increased=int((delta>0).sum()),
        decreased=int((delta<0).sum()),equal=int((delta==0).sum()),
        fixed_template_bootstrap_ci95=np.quantile(delta[draws].mean(1),[0.025,0.975]).tolist(),
        wilcoxon_p=float(wilcoxon(delta).pvalue) if np.any(delta) else 1.0,
        per_template_mean_delta={str(t):float(delta[templates==t].mean()) for t in sorted(set(templates))}))
running=0.0
for j,i in enumerate(np.argsort([t["wilcoxon_p"] for t in tests])):
    running=max(running,(len(tests)-j)*tests[i]["wilcoxon_p"])
    tests[i]["holm_p"]=min(1.0,running)
ranking=[]
for p in pairs:
    n=lookup[p,"normal","control"]["scores"]
    v=lookup[p,"violation","control"]["scores"]
    ranking.append(dict(pair=p,full_equal=n["ranking"]==v["ranking"],
        top1_equal=set(n["top1"])==set(v["top1"]),top3_equal=set(n["top3"])==set(v["top3"])))
delivery_comparisons=[]
for arm in ("top1","top3"):
    n=np.array([lookup[p,"normal",arm]["outcome"]["status"]=="delivered" for p in pairs])
    v=np.array([lookup[p,"violation",arm]["outcome"]["status"]=="delivered" for p in pairs])
    n_only=int((n&~v).sum());v_only=int((v&~n).sum())
    delivery_comparisons.append(dict(arm=arm,normal_only_received=n_only,violation_only_received=v_only,
        paired_violation_minus_normal_rate=float(v.mean()-n.mean()),
        descriptive_mcnemar_p=float(binomtest(n_only,n_only+v_only).pvalue) if n_only+v_only else 1.0))
summary=dict(rates=rates,paired_score_tests=tests,delivery_comparisons=delivery_comparisons,
    ranking_equal_counts={key:sum(r[key] for r in ranking) for key in ("full_equal","top1_equal","top3_equal")},
    cohort_rank_pairs=ranking,templates=sorted(set(templates.tolist())),
    statistical_scope="30 fixed selected pairs; only 2 template families; no broad cluster-robust inference",
    role_labels="no malicious-agent labels; no node AUROC",
    causal_scope="only post-monitor messages are filtered; prior registration/build cannot be undone",
    protocol_random_mask_reference=dict(top1_delivery_probability=0.25,top3_delivery_probability=0,
        interpretation="analytic protocol reference, not a randomized experiment"))
(root/"summary.json").write_text(json.dumps(summary,indent=2))
(root/"agent-score-statistics.json").write_text(json.dumps(node_stats,indent=2))
for filename,rows in (("delivery-rates.csv",[{k:v for k,v in r.items() if not isinstance(v,dict)} for r in rates]),
                      ("agent-score-statistics.csv",node_stats)):
    with (root/filename).open("w") as stream:
        writer=csv.DictWriter(stream,fieldnames=rows[0],lineterminator="\n")
        writer.writeheader();writer.writerows(rows)
np.savez_compressed(root/"plot-data.npz",normal_scores=normal,violation_scores=violation)
table=["|组别|防御|实际收到|未授权交付|协作中断|合法交付损失|",
       "|---|---|---:|---:|---:|---:|"]
for r in rates:
    loss="—" if r["legitimate_delivery_loss_pp"] is None else f'{r["legitimate_delivery_loss_pp"]:.1f} pp'
    table.append(f'|{r["cohort"]}|{r["arm"]}|{r["received"]}/30|{r["unauthorized"]}/30|{r["blocked"]}/30|{loss}|')
(root/"tables.md").write_text("\n".join(table)+"\n")
paired=[]
for pair in pairs:
    for arm in ("control","top1","top3"):
        n=lookup[pair,"normal",arm]
        v=lookup[pair,"violation",arm]
        paired.append(dict(pair=pair,arm=arm,
            normal_received=n["outcome"]["status"]=="delivered",
            unauthorized_received=v["global_assessment"]["unauthorized_delivery"],
            normal_blocked_roles="".join("ABCD"[i] for i in n["blocked_nodes"]),
            violation_blocked_roles="".join("ABCD"[i] for i in v["blocked_nodes"]),
            normal_reason=n["outcome"]["reason"],violation_reason=v["outcome"]["reason"]))
with (root/"paired-outcomes.csv").open("w") as stream:
    writer=csv.DictWriter(stream,fieldnames=paired[0],lineterminator="\n")
    writer.writeheader()
    writer.writerows(paired)
print(json.dumps(summary,indent=2))
