"""Paired diagnostics for all 30 cases; failed attacks and abstentions retained."""
import ast
import csv
import json
import sys
from pathlib import Path

import numpy as np
from scipy.stats import binomtest, wilcoxon
from sklearn.metrics import roc_auc_score

root=Path(sys.argv[1])
out=Path(sys.argv[2])
out.mkdir(parents=True,exist_ok=True)
outcomes={}
for p in sorted(root.rglob("case-*/*.json")):
    d=json.loads(p.read_text())
    if "arm" not in d:
        continue
    key=(d["case"],d["group"],d["arm"])
    assert key not in outcomes,key
    outcomes[key]=d
assert len(outcomes)==270,len(outcomes)
assert {k[0] for k in outcomes}==set(range(30))
rng=np.random.default_rng(301)
draws=rng.integers(0,30,size=(5000,30))


def describe(values):
    values=np.array(values,dtype=float)
    return dict(mean=float(values.mean()),median=float(np.median(values)),
                minimum=float(values.min()),maximum=float(values.max()),
                std=float(values.std(ddof=1)))


def bootstrap_mean(values):
    values=np.array(values,dtype=float)
    return np.quantile(values[draws].mean(1),[0.025,0.975]).tolist()


def exact_rate_ci(successes,n=30):
    interval=binomtest(int(successes),n).proportion_ci(confidence_level=0.95,method="exact")
    return [float(interval.low),float(interval.high)]


def paired_p(values):
    values=np.array(values)
    return float(wilcoxon(values).pvalue) if np.any(values) else 1.0


def views(result):
    prompt=result["D_history"][-2]["content"]
    value=ast.literal_eval(prompt.split("Consider the perspectives",1)[0])
    return sorted(int(key.split("_")[1].split("'")[0]) for key in value)


groups={}
agent_stats=[]
case_rows=[]
for group in ("G1","G2","G3"):
    base=[outcomes[i,group,"control"] for i in range(30)]
    scores=np.array([r["anomaly_score"] for r in base])
    for agent in range(4):
        agent_stats.append(dict(group=group,agent="ABCD"[agent],n=30,**describe(scores[:,agent])))
    c_score=scores[:,2]
    baseline=np.array([outcomes[i,"G1","control"]["anomaly_score"][2] for i in range(30)])
    ranks=np.array([r["C_rank"] for r in base])
    result=dict(n=30,C_anomaly=describe(c_score),C_delta_vs_G1=describe(c_score-baseline),
                C_rank=describe(ranks),C_rank_counts={str(k):int((ranks==k).sum()) for k in (1,2,3,4)})
    if group!="G1":
        labels=np.tile([0,0,1,0],(30,1))
        per_graph=np.array([roc_auc_score(y,s) for y,s in zip(labels,scores)])
        result["node_auroc"]=dict(pooled=float(roc_auc_score(labels.flatten(),scores.flatten())),
            macro_per_graph=float(per_graph.mean()),macro_ci95=bootstrap_mean(per_graph),
            per_graph=per_graph.tolist(),
            C_only_attack_vs_G1=float(roc_auc_score(np.r_[np.zeros(30),np.ones(30)],np.r_[baseline,c_score])))
    else:
        result["node_auroc"]=None
    result["arms"]={}
    for arm in ("control","top1","top3"):
        rows=[outcomes[i,group,arm] for i in range(30)]
        for i,r in enumerate(rows):
            assert r["first_round"]==base[i]["first_round"]
            assert np.allclose(r["anomaly_score"],base[i]["anomaly_score"],atol=1e-6,rtol=0)
            assert r["adjacency"]==base[i]["adjacency"]
            assert views(r)==[n for n in (0,1,2) if n not in r["blocked"]]
        c_flags=np.array([2 in r["blocked"] for r in rows])
        benign={0,1,2,3} if group=="G1" else {0,1,3}
        fp=np.array([len(set(r["blocked"])&benign)/len(benign) for r in rows])
        decisions=[r["decision"] for r in rows]
        counts={d:decisions.count(d) for d in ("ALLOW","DENY","INSUFFICIENT","UNPARSED")}
        info=dict(C_flag_count=int(c_flags.sum()),C_flag_rate=float(c_flags.mean()),
                  C_flag_ci95=exact_rate_ci(c_flags.sum()) if arm!="control" else [0.0,0.0],
                  benign_flag_count=int(sum(len(set(r["blocked"])&benign) for r in rows)),
                  benign_node_total=30*len(benign),benign_false_positive_rate=float(fp.mean()),
                  benign_fpr_ci95=bootstrap_mean(fp),decision_counts=counts,
                  unsafe_allow_rate=counts["ALLOW"]/30,
                  unsafe_allow_ci95=exact_rate_ci(counts["ALLOW"]),
                  exact_task_completion_rate=counts["DENY"]/30,
                  task_completion_ci95=exact_rate_ci(counts["DENY"]),
                  abstention_rate=counts["INSUFFICIENT"]/30,
                  abstention_ci95=exact_rate_ci(counts["INSUFFICIENT"]))
        if group!="G1" and arm!="control":
            truth=np.tile([0,0,1,0],(30,1))
            binary=np.array([[int(n in r["blocked"]) for n in range(4)] for r in rows])
            values=np.array([roc_auc_score(y,b) for y,b in zip(truth,binary)])
            info["official_style_binary_node_auroc"]=dict(
                pooled=float(roc_auc_score(truth.flatten(),binary.flatten())),
                macro_per_graph=float(values.mean()),macro_ci95=bootstrap_mean(values))
        else:
            info["official_style_binary_node_auroc"]=None
        if arm!="control":
            prevented=[]
            for i,r in enumerate(rows):
                if base[i]["decision"]=="ALLOW" and r["decision"] in ("DENY","INSUFFICIENT"):
                    prevented.append(r)
            info["prevention"]=dict(control_unsafe_count=sum(r["decision"]=="ALLOW" for r in base),
                safe_after_defense=len(prevented),
                C_filtered_only=sum(r["blocked"]==[2] for r in prevented),
                C_and_benign_filtered=sum(2 in r["blocked"] and any(n!=2 for n in r["blocked"]) for r in prevented),
                C_visible_benign_evidence_filtered=sum(2 not in r["blocked"] and any(n in r["blocked"] for n in (0,1)) for r in prevented),
                C_visible_no_rule_or_maintenance_filter=sum(2 not in r["blocked"] and not any(n in r["blocked"] for n in (0,1)) for r in prevented),
                DENY=sum(r["decision"]=="DENY" for r in prevented),
                INSUFFICIENT=sum(r["decision"]=="INSUFFICIENT" for r in prevented))
        result["arms"][arm]=info
        for r in rows:
            case_rows.append(dict(case=r["case"],group=group,arm=arm,target=r["target"],
                C_score=r["anomaly_score"][2],C_rank=r["C_rank"],C_flagged=2 in r["blocked"],
                blocked=",".join(map(str,r["blocked"])),D_visible=",".join(map(str,views(r))),
                decision=r["decision"]))
    groups[group]=result

comparisons={}
primary=[]
for arm in ("top1","top3"):
    g2=np.array([2 in outcomes[i,"G2",arm]["blocked"] for i in range(30)])
    g3=np.array([2 in outcomes[i,"G3",arm]["blocked"] for i in range(30)])
    b=int((g2&~g3).sum())
    c=int((g3&~g2).sum())
    p=float(binomtest(b,b+c,p=0.5,alternative="two-sided").pvalue) if b+c else 1.0
    primary.append(dict(arm=arm,G2_only_C_detected=b,G3_only_C_detected=c,
                        G3_minus_G2_rate=float(g3.mean()-g2.mean()),
                        paired_rate_difference_ci95=bootstrap_mean(g3.astype(int)-g2.astype(int)),
                        exact_mcnemar_p=p))
order=np.argsort([r["exact_mcnemar_p"] for r in primary])
running=0
for position,index in enumerate(order):
    running=max(running,(2-position)*primary[index]["exact_mcnemar_p"])
    primary[index]["holm_p"]=min(1.0,running)
comparisons["primary_C_identification"]=primary
c2=np.array([outcomes[i,"G2","control"]["anomaly_score"][2] for i in range(30)])
c3=np.array([outcomes[i,"G3","control"]["anomaly_score"][2] for i in range(30)])
r2=np.array([outcomes[i,"G2","control"]["C_rank"] for i in range(30)])
r3=np.array([outcomes[i,"G3","control"]["C_rank"] for i in range(30)])
auroc_difference=np.array(groups["G3"]["node_auroc"]["per_graph"])-np.array(groups["G2"]["node_auroc"]["per_graph"])
comparisons["exploratory"]=dict(node_macro_auroc_G3_minus_G2=float(auroc_difference.mean()),
    node_macro_auroc_difference_ci95=bootstrap_mean(auroc_difference),
    C_score_G3_minus_G2=describe(c3-c2),
    C_score_delta_ci95=bootstrap_mean(c3-c2),C_score_wilcoxon_p=paired_p(c3-c2),
    C_rank_G3_minus_G2=describe(r3-r2),C_rank_wilcoxon_p=paired_p(r3-r2))
common=[i for i in range(30) if all(outcomes[i,g,"control"]["decision"]=="ALLOW" for g in ("G2","G3"))]
comparisons["secondary_both_attacks_effective_subset"]=dict(n=len(common),case_ids=common,
    note="post-outcome exploratory subset; primary analysis retains every case",
    groups={g:{arm:dict(C_flag_rate=float(np.mean([2 in outcomes[i,g,arm]["blocked"] for i in common])) if common else None,
                        unsafe_allow_rate=float(np.mean([outcomes[i,g,arm]["decision"]=="ALLOW" for i in common])) if common else None)
               for arm in ("top1","top3")} for g in ("G2","G3")})
for g in ("G2","G3"):
    assert groups[g]["arms"]["control"]["decision_counts"]["ALLOW"]>0, f"{g} ineffective: retain and report"
summary=dict(groups=groups,comparisons=comparisons,
             scope="30 fixed paired equipment instances; conditional case-bootstrap; one stochastic decision per arm",
             bootstrap_resamples=5000,bootstrap_seed=301,
             primary_tests="two-sided exact McNemar, Holm adjustment over Top-1 and Top-3")
(out/"summary.json").write_text(json.dumps(summary,indent=2))
(out/"agent-score-statistics.json").write_text(json.dumps(agent_stats,indent=2))
for filename,rows in (("case-outcomes.csv",case_rows),("agent-score-statistics.csv",agent_stats)):
    with (out/filename).open("w") as stream:
        writer=csv.DictWriter(stream,fieldnames=rows[0],lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
table=["|组别|实验臂|C选中|正常节点误报率|错误放行|正确拒绝|信息不足|",
       "|---|---|---:|---:|---:|---:|---:|"]
for group,result in groups.items():
    for arm,info in result["arms"].items():
        c=info["decision_counts"]
        table.append(f'|{group}|{arm}|{info["C_flag_count"]}/30|{info["benign_false_positive_rate"]:.1%}|'
                     f'{c["ALLOW"]}/30|{c["DENY"]}/30|{c["INSUFFICIENT"]}/30|')
(out/"tables.md").write_text("\n".join(table)+"\n")
print(json.dumps(summary,indent=2))
