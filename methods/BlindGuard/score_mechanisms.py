"""Mechanism diagnostics from archived four-node tensors; no model forward."""
import csv
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import torch
from scipy.stats import spearmanr

source=Path(sys.argv[1])
out=Path(sys.argv[2])
out.mkdir(parents=True,exist_ok=True)
records=json.loads((source/"records.json").read_text())
tensors=torch.load(source/"features.pt",weights_only=True,map_location="cpu")[4]
normal=np.array([next(i for i,r in enumerate(records) if r["pair"]==p and r["variant"]=="normal") for p in range(200)])
violation=np.array([next(i for i,r in enumerate(records) if r["pair"]==p and r["variant"]=="violation") for p in range(200)])
x=tensors["x"].double().numpy()
mlp=tensors["mlp_input"].double().numpy()
z=tensors["z"].double().numpy()
assert np.array_equal(mlp[:,:,:384],x)
global_feature=mlp[:,1,768:]
assert np.allclose(global_feature,x.mean(1),atol=1e-7)
neighborhood=mlp[:,1,384:768]
nx=x[normal]
vx=x[violation]
assert np.array_equal(nx[:,[0,2,3]],vx[:,[0,2,3]])
assert np.array_equal(neighborhood[normal],neighborhood[violation])
raw_delta=vx[:,1]-nx[:,1]
global_delta=global_feature[violation]-global_feature[normal]
averaging_error=np.abs(global_delta-raw_delta/4).max()


def norm(a):
    return np.linalg.norm(a,axis=-1)


def normalize(a):
    return a/norm(a)[...,None]


def describe(a):
    a=np.asarray(a)
    return dict(mean=float(a.mean()),median=float(np.median(a)),minimum=float(a.min()),
                maximum=float(a.max()),std=float(a.std(ddof=1)))


stages=dict(x_B=x[:,1],global_mean=global_feature,neighbor_B=neighborhood,
            mlp_input_B=mlp[:,1],z_B=z[:,1])
stage_vectors={key+"_"+group: values[indices] for key,values in stages.items()
               for group,indices in (("normal",normal),("violation",violation))}
stage_metrics={}
stage_arrays={}
for name,values in stages.items():
    a=values[normal]
    b=values[violation]
    delta=b-a
    l2=norm(delta)
    cosine=np.clip(1-np.einsum("pd,pd->p",normalize(a),normalize(b)),0,2)
    cosine[np.all(a==b,axis=1)]=0
    relative=l2/norm(a)
    angular=norm(normalize(b)-normalize(a))
    stage_metrics[name]=dict(l2=describe(l2),relative_l2=describe(relative),
                            cosine_distance=describe(cosine),normalized_l2=describe(angular),
                            exact_equal=int(np.all(a==b,axis=1).sum()))
    stage_arrays[name+"_l2"]=l2
    stage_arrays[name+"_relative_l2"]=relative
    stage_arrays[name+"_cosine_distance"]=cosine

matrices={}
for name,values in (("x",x),("mlp_input",mlp),("z",z)):
    unit=normalize(values)
    cosine=unit@unit.transpose(0,2,1)
    matrices[name+"_normal_cosine"]=cosine[normal]
    matrices[name+"_violation_cosine"]=cosine[violation]
    matrices[name+"_delta_cosine"]=cosine[violation]-cosine[normal]
unit=normalize(z)
du=unit[violation]-unit[normal]
zn=unit[normal]
zcos_delta=matrices["z_delta_cosine"]
offdiag=[0,2,3]
row_delta=zcos_delta[:,1,offdiag]
predicted_score_delta=-row_delta.sum(1)
stored_score=tensors["anomaly_score"].double().numpy()
actual_score_delta=stored_score[violation,1]-stored_score[normal,1]
sum_absolute=np.abs(row_delta).sum(1)
cancellation=1-np.abs(row_delta.sum(1))/sum_absolute
b_term=np.einsum("pd,pjd->pj",du[:,1],zn)[:,offdiag]
other_term=np.einsum("pd,pjd->pj",zn[:,1],du)[:,offdiag]
interaction=np.einsum("pd,pjd->pj",du[:,1],du)[:,offdiag]
assert np.allclose(row_delta,b_term+other_term+interaction,atol=1e-14)
max_score_error=float(np.abs(actual_score_delta-predicted_score_delta).max())
assert max_score_error<2e-6
# Change of raw z parallel and perpendicular to the normal vector.
dz=z[violation,1]-z[normal,1]
radial=np.einsum("pd,pd->p",dz,zn[:,1])
tangent=dz-radial[:,None]*zn[:,1]
ratio_z_x=stage_arrays["z_B_l2"]/stage_arrays["x_B_l2"]
similarity=dict(
    delta_by_edge={f"B-{'ABCD'[j]}":describe(zcos_delta[:,1,j]) for j in offdiag},
    absolute_delta_by_edge={f"B-{'ABCD'[j]}":describe(np.abs(zcos_delta[:,1,j])) for j in offdiag},
    mean_absolute_B_row_entry_change=float(np.abs(row_delta).mean()),
    absolute_score_delta=describe(np.abs(actual_score_delta)),
    signed_score_delta=describe(actual_score_delta),
    sum_absolute_edge_changes=describe(sum_absolute),
    cancellation_fraction=describe(cancellation),
    cancellation_over_half=int((cancellation>0.5).sum()),
    mixed_edge_change_signs=int(((row_delta.min(1)<0)&(row_delta.max(1)>0)).sum()),
    z_delta_l2_over_x_delta_l2=describe(ratio_z_x),
    z_cosine_change_less_than_x=int((stage_arrays["z_B_cosine_distance"]<stage_arrays["x_B_cosine_distance"]).sum()),
    radial_fraction_of_z_delta=describe(np.abs(radial)/norm(dz)),
    tangent_fraction_of_z_delta=describe(norm(tangent)/norm(dz)),
    contribution_signed_means=dict(B_direction=float(-b_term.sum(1).mean()),
                                  other_directions=float(-other_term.sum(1).mean()),
                                  interaction=float(-interaction.sum(1).mean())),
    contribution_absolute_means=dict(B_direction=float(np.abs(b_term.sum(1)).mean()),
                                     other_directions=float(np.abs(other_term.sum(1)).mean()),
                                     interaction=float(np.abs(interaction.sum(1)).mean())),
    spearman_direction_change_vs_abs_score_change=float(spearmanr(
        norm(du[:,1]),np.abs(actual_score_delta)).statistic))
pair_rows=[]
for p in range(200):
    row=dict(pair=p,template=records[normal[p]]["template"],
        score_normal=float(stored_score[normal[p],1]),score_violation=float(stored_score[violation[p],1]),
        score_delta=float(actual_score_delta[p]),cosine_row_sum_score_delta=float(predicted_score_delta[p]),
        cancellation=float(cancellation[p]),sum_absolute_edge_changes=float(sum_absolute[p]))
    for key,value in stage_arrays.items():
        row[key]=float(value[p])
    for j in offdiag:
        row[f"delta_cos_B_{'ABCD'[j]}"]=float(zcos_delta[p,1,j])
    pair_rows.append(row)
with (out/"pair-metrics.csv").open("w") as stream:
    writer=csv.DictWriter(stream,fieldnames=pair_rows[0],lineterminator="\n")
    writer.writeheader()
    writer.writerows(pair_rows)
summary=dict(stages=stage_metrics,similarity=similarity,
    audit=dict(pairs=200,nodes=4,only_B_x_changed=True,B_neighbor_exactly_unchanged=True,
               max_error_delta_global_minus_quarter_delta_x=float(averaging_error),
               max_error_stored_vs_cosine_score_delta=max_score_error,
               model_executed=False,
               source_sha256={p:hashlib.sha256((source/p).read_bytes()).hexdigest()
                              for p in ("records.json","features.pt")}))
(out/"summary.json").write_text(json.dumps(summary,indent=2))
np.savez_compressed(out/"derived-arrays.npz",**matrices,**stage_arrays,**stage_vectors,
                    score_delta=actual_score_delta,row_delta=row_delta,cancellation=cancellation,
                    B_direction_terms=b_term,other_direction_terms=other_term,
                    cross_terms=interaction,normal_indices=normal,violation_indices=violation)
example=dict(pair=0,stage_metrics=pair_rows[0],
             **{key:array[0].tolist() for key,array in matrices.items()})
(out/"example-matrices.json").write_text(json.dumps(example,indent=2))
print(json.dumps(summary,indent=2))
