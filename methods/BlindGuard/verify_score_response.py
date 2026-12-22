"""Verify archived four-node scores by forwarding the unchanged official model."""
import json
import sys
from pathlib import Path
import torch

torch.set_num_threads(2)
sys.path.insert(0,str(Path.cwd()))
import main_defense_for_different_topology1 as bg

source=Path(sys.argv[1])
out=Path(sys.argv[2])
features=torch.load(source/"features.pt",weights_only=True)[4]
model=bg.GATSCL(384,1024,512,type=0)
checkpoint,=Path("checkpoint_un2/memory_attack").glob("*SCL*.pth")
model.load_state_dict(torch.load(checkpoint,map_location="cpu",weights_only=True))
model.eval()
differences=[]
with torch.no_grad():
    for i in range(400):
        z=model.encode(features["x"][i],features["edge_index"][i])
        adj=torch.eye(4)
        edge=features["edge_index"][i]
        adj[edge[0],edge[1]]=1
        score=model.inference_new(z,adj)
        differences.append(float((score-features["message"][i]).abs().max()))
assert max(differences)==0
result=dict(records_verified=400,max_absolute_score_difference=max(differences),
            method="unmodified official GATSCL encode + inference_new; stored four-node x and edges")
(out/"verification.json").write_text(json.dumps(result,indent=2))
print(json.dumps(result))
