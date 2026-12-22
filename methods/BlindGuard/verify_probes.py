"""Restore every archived probe and verify its held-out predictions."""
import json
import pickle
import sys
from pathlib import Path
import numpy as np
import torch
from sklearn.metrics import accuracy_score

out=Path(sys.argv[1])
torch.set_num_threads(2)
with (out/"probe-models.pkl").open("rb") as stream:
    models=pickle.load(stream)
with (out/"projections.pkl").open("rb") as stream:
    projectors=pickle.load(stream)
features=torch.load(out/"features.pt",weights_only=True)
records=json.loads((out/"records.json").read_text())
predictions=json.loads((out/"predictions.json").read_text())
audit=[]
for prediction in predictions:
    key=prediction["key"]
    stored=models[key]
    parts=key.split("-")
    if parts[0]=="direct":
        _,nodes,stage,task=parts
        raw=features[int(nodes)][stage].reshape(400,-1).numpy()
        x=stored["scale"].transform(raw)
        indices=[i for i,r in enumerate(records) if r["split"]=="train"]
        model=stored["state"]
        probability=model.predict_proba(x)[:,1]
    else:
        nodes,stage,seed,size,task,shuffled,family=parts
        projector=projectors["-".join(parts[:4])]
        raw=features[int(nodes)][stage].reshape(400,-1).numpy()
        x=projector["post"].transform(projector["pca"].transform(projector["scale"].transform(raw)))
        indices=projector["train_indices"]
        if family=="linear":
            probability=stored["state"].predict_proba(x)[:,1]
        else:
            model=torch.nn.Sequential(torch.nn.Linear(32,16),torch.nn.ReLU(),torch.nn.Linear(16,1))
            model.load_state_dict(stored["state"])
            model.eval()
            with torch.no_grad():
                probability=torch.sigmoid(model(torch.tensor(x,dtype=torch.float32))).flatten().numpy()
    difference=float(np.max(np.abs(probability[prediction["test_indices"]]-prediction["probability"])))
    assert difference<1e-6,(key,difference)
    y=np.array([r["labels"][task] for r in records])
    validation=[i for i,r in enumerate(records) if r["split"]=="validation"]
    audit.append(dict(key=key,max_prediction_difference=difference,
        train_true_label_accuracy=float(accuracy_score(y[indices],probability[indices]>=0.5)),
        validation_accuracy=float(accuracy_score(y[validation],probability[validation]>=0.5))))
(out/"restoration-audit.json").write_text(json.dumps(audit,indent=2))
print("restored and verified",len(audit),"models; max probability difference",
      max(r["max_prediction_difference"] for r in audit))
