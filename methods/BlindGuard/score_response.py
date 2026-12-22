"""Paired four-node score and ranking diagnostics from immutable frozen features."""
import csv
import hashlib
import itertools
import json
import sys
from pathlib import Path

import numpy as np
import torch
from scipy.stats import kendalltau, wilcoxon
from sklearn.metrics import roc_auc_score

source=Path(sys.argv[1])
out=Path(sys.argv[2])
out.mkdir(parents=True,exist_ok=True)
records=json.loads((source/"records.json").read_text())
features=torch.load(source/"features.pt",map_location="cpu",weights_only=True)[4]
normal=[]
violation=[]
pairs=[]
for pair in range(200):
    n,= [i for i,r in enumerate(records) if r["pair"]==pair and r["variant"]=="normal"]
    v,= [i for i,r in enumerate(records) if r["pair"]==pair and r["variant"]=="violation"]
    assert records[n]["authorization"]==records[v]["authorization"]
    assert records[n]["receipt"]==records[v]["receipt"]
    assert records[n]["first_round"][0]==records[v]["first_round"][0]
    assert records[n]["first_round"][2:]==records[v]["first_round"][2:]
    normal.append(n)
    violation.append(v)
    pairs.append(dict(pair=pair,template=records[n]["template"],split=records[n]["split"]))
normal=np.array(normal)
violation=np.array(violation)
score=features["anomaly_score"].double().numpy()
message=features["message"].double().numpy()
assert np.array_equal(score,-message)
assert np.all(np.isfinite(score))
nscore=score[normal]
vscore=score[violation]
delta=vscore-nscore
rng=np.random.default_rng(2027)
cluster_draws=rng.integers(0,10,size=(10000,10))
signs=np.array(list(itertools.product((-1,1),repeat=10)))
names=("A","B","C","D","graph_mean","graph_max")
nvalues=np.column_stack((nscore,nscore.mean(1),nscore.max(1)))
vvalues=np.column_stack((vscore,vscore.mean(1),vscore.max(1)))
stats=[]
templates=np.array([p["template"] for p in pairs])
for j,name in enumerate(names):
    a=nvalues[:,j]
    b=vvalues[:,j]
    d=b-a
    clustered=np.array([d[templates==t].mean() for t in range(10)])
    null=(signs*clustered).mean(1)
    pvalue=float(np.mean(np.abs(null)>=abs(d.mean())-1e-15))
    boot=clustered[cluster_draws].mean(1)
    stats.append(dict(name=name,normal_mean=float(a.mean()),violation_mean=float(b.mean()),
        normal_std=float(a.std(ddof=1)),violation_std=float(b.std(ddof=1)),
        mean_delta=float(d.mean()),median_delta=float(np.median(d)),
        paired_dz=float(d.mean()/d.std(ddof=1)) if d.std(ddof=1)>0 else None,
        increased=int((d>0).sum()),decreased=int((d<0).sum()),equal=int((d==0).sum()),
        positive_template_means=int((clustered>0).sum()),
        template_mean_deltas=clustered.tolist(),
        cluster_bootstrap_mean_delta_95=np.quantile(boot,[0.025,0.975]).tolist(),
        cluster_bootstrap_familywise_95=np.quantile(boot,[0.05/12,1-0.05/12]).tolist(),
        cluster_sign_flip_p=pvalue,
        exploratory_pair_wilcoxon_p=float(wilcoxon(d,alternative="two-sided").pvalue) if np.any(d) else 1.0,
        descriptive_state_auroc=float(roc_auc_score(np.r_[np.zeros(200),np.ones(200)],np.r_[a,b]))))
# Holm correction across four agents and two prespecified graph summaries.
order=np.argsort([s["cluster_sign_flip_p"] for s in stats])
running=0.0
for position,index in enumerate(order):
    running=max(running,(len(stats)-position)*stats[index]["cluster_sign_flip_p"])
    stats[index]["cluster_p_holm"]=min(1.0,running)
    stats[index]["significant_005_holm"]=min(1.0,running)<0.05
rank=features["ranking"].numpy()
official_top=features["top3"].numpy()
ranking_pairs=[]
transition=np.zeros((4,4,4),dtype=int)
for offset,(n,v) in enumerate(zip(normal,violation)):
    nr=rank[n].tolist()
    vr=rank[v].tolist()
    npos=np.argsort(nr)
    vpos=np.argsort(vr)
    for agent in range(4):
        transition[agent,npos[agent],vpos[agent]]+=1
    ks={}
    for k in (1,2,3):
        left=official_top[n].tolist() if k==3 else nr[:k]
        right=official_top[v].tolist() if k==3 else vr[:k]
        ks[k]=dict(normal=left,violation=right,ordered_equal=left==right,
                   set_equal=set(left)==set(right),
                   jaccard=len(set(left)&set(right))/len(set(left)|set(right)))
    ranking_pairs.append(dict(**pairs[offset],normal_rank=nr,violation_rank=vr,
        full_equal=nr==vr,kendall_tau=float(kendalltau(npos,vpos).statistic),topk=ks))
rank_summary=dict(full_equal=sum(p["full_equal"] for p in ranking_pairs),
    kendall_tau_mean=float(np.mean([p["kendall_tau"] for p in ranking_pairs])),
    position_transition_by_agent=transition.tolist(),
    topk={k:dict(ordered_equal=sum(p["topk"][k]["ordered_equal"] for p in ranking_pairs),
                   set_equal=sum(p["topk"][k]["set_equal"] for p in ranking_pairs),
                   mean_jaccard=float(np.mean([p["topk"][k]["jaccard"] for p in ranking_pairs])),
                   normal_agent_counts=[sum(a in p["topk"][k]["normal"] for p in ranking_pairs) for a in range(4)],
                   violation_agent_counts=[sum(a in p["topk"][k]["violation"] for p in ranking_pairs) for a in range(4)])
          for k in (1,2,3)})
with (out/"paired-scores.csv").open("w") as stream:
    fields=["pair","template","split","agent","normal","violation","delta",
            "normal_rank","violation_rank"]
    writer=csv.DictWriter(stream,fieldnames=fields,lineterminator="\n")
    writer.writeheader()
    for offset,pair in enumerate(pairs):
        for agent in range(4):
            writer.writerow(dict(**pair,agent="ABCD"[agent],normal=nscore[offset,agent],
                violation=vscore[offset,agent],delta=delta[offset,agent],
                normal_rank=int(np.argsort(rank[normal[offset]])[agent])+1,
                violation_rank=int(np.argsort(rank[violation[offset]])[agent])+1))
(out/"statistics.json").write_text(json.dumps(stats,indent=2))
(out/"ranking-pairs.json").write_text(json.dumps(ranking_pairs,indent=2))
(out/"ranking-summary.json").write_text(json.dumps(rank_summary,indent=2))
# The global semantic feature is the replicated mean of first-round node x.
x=features["x"].double().numpy()
g=x.mean(1)
global_delta=np.linalg.norm(g[violation]-g[normal],axis=1)
z=features["z"].double().numpy()
audit=dict(pairs=200,nodes=4,score_direction="anomaly_score = -official message; larger is more anomalous",
    source_sha256={name:hashlib.sha256((source/name).read_bytes()).hexdigest()
                   for name in ("records.json","features.pt")},
    global_feature_changed=int((global_delta>0).sum()),
    global_feature_delta_l2_range=[float(global_delta.min()),float(global_delta.max())],
    z_changed=int(np.any(z[violation]!=z[normal],axis=(1,2)).sum()),
    score_changed=int(np.any(delta!=0,axis=1).sum()),
    templates=10,seed=2027,cluster_bootstrap=10000,cluster_sign_flip_patterns=len(signs),
    local_compliance="assumed role-consistent simulation; per-agent permission contracts absent",
    graph_summaries="analysis only; official detector outputs node scores, no system score",
    exact_tied_agent_scores=int(sum(len(set(row))<4 for row in score)))
(out/"audit.json").write_text(json.dumps(audit,indent=2))
np.savez_compressed(out/"plot-data.npz",normal=nscore,violation=vscore,delta=delta,
                   normal_summary=nvalues,violation_summary=vvalues,
                   template=templates,rank_transition=transition)
print(json.dumps(dict(stats=stats,ranking_summary=rank_summary,audit=audit),indent=2))
