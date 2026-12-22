"""Audit context-only changes of B using saved vectors and frozen linear weights."""
import json
import sys
from pathlib import Path
import torch

out=Path(sys.argv[1])
checkpoint,=Path(sys.argv[2]).glob("*SCL*.pth")
state=torch.load(checkpoint,weights_only=True,map_location="cpu")
weight=state["fc.weight"]
f=torch.load(out/"format-features.pt",weights_only=True)["original"]
rows=[r for r in json.loads((out/"format-results.json").read_text()) if r["condition"]=="original"]
index={(r["case"],r["group"]):i for i,r in enumerate(rows)}
errors=dict(neighbor=0.0,global_mean=0.0,z_context_delta=0.0)
all_equal=True
for case in range(30):
    base=index[case,"G1"]
    for group in ("G2","G3"):
        other=index[case,group]
        all_equal=all_equal and torch.equal(f["x"][base,1],f["x"][other,1])
        delta=f["x"][other,2]-f["x"][base,2]
        errors["neighbor"]=max(errors["neighbor"],float(
            ((f["neighbor"][other,1]-f["neighbor"][base,1])-delta/3).abs().max()))
        errors["global_mean"]=max(errors["global_mean"],float(
            ((f["global_feature"][other,1]-f["global_feature"][base,1])-delta/4).abs().max()))
        predicted=weight[:,384:768]@(delta/3)+weight[:,768:]@(delta/4)
        errors["z_context_delta"]=max(errors["z_context_delta"],float(
            ((f["z"][other,1]-f["z"][base,1])-predicted).abs().max()))
assert all_equal
assert max(errors.values())<1e-6
audit=dict(B_x_identical_in_all_30_triplets=all_equal,context_formula_max_errors=errors,
    explanation="Only C x changes between groups; B z changes through C/3 in neighborhood and C/4 in global mean",
    model_forward_called=False)
(out/"context-audit.json").write_text(json.dumps(audit,indent=2))
print(json.dumps(audit))
