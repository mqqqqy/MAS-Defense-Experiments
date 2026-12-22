"""Leakage-controlled probes with train-only preprocessing and held-out templates."""
import copy
import json
import pickle
import sys
from pathlib import Path

import numpy as np
import torch
from sklearn.decomposition import PCA
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, f1_score, roc_auc_score
from sklearn.preprocessing import StandardScaler

SEEDS = (17,29,43)
SIZES = (30,60,120)
TASKS = ("mapping","authorization","violation")


def metrics(y, probability):
    return dict(accuracy=float(accuracy_score(y,probability>=0.5)),
                macro_f1=float(f1_score(y,probability>=0.5,average="macro")),
                auroc=float(roc_auc_score(y,probability)))


def fit_linear(x, y, valid, valid_y):
    best = None
    for c in (0.1,1.0,10.0):
        model = LogisticRegression(C=c,solver="liblinear",max_iter=1000)
        model.fit(x,y)
        value = metrics(valid_y,model.predict_proba(valid)[:,1])["macro_f1"]
        if best is None or value > best[0]:
            best = value,model,c
    return best[1], dict(C=best[2],validation_macro_f1=best[0])


def fit_mlp(x,y,valid,valid_y,seed):
    torch.manual_seed(seed)
    model = torch.nn.Sequential(torch.nn.Linear(32,16),torch.nn.ReLU(),torch.nn.Linear(16,1))
    optimizer = torch.optim.Adam(model.parameters(),lr=0.01,weight_decay=0.001)
    tx = torch.tensor(x,dtype=torch.float32)
    ty = torch.tensor(y,dtype=torch.float32)
    vx = torch.tensor(valid,dtype=torch.float32)
    best_value = -1
    best_state = None
    best_epoch = None
    for epoch in range(1,201):
        model.train()
        optimizer.zero_grad()
        loss = torch.nn.functional.binary_cross_entropy_with_logits(model(tx).flatten(),ty)
        loss.backward()
        optimizer.step()
        if epoch % 10 == 0:
            model.eval()
            with torch.no_grad():
                probability = torch.sigmoid(model(vx)).flatten().numpy()
            value = metrics(valid_y,probability)["macro_f1"]
            if value > best_value:
                best_value = value
                best_state = copy.deepcopy(model.state_dict())
                best_epoch = epoch
    model.load_state_dict(best_state)
    model.eval()
    return model,dict(epoch=best_epoch,validation_macro_f1=best_value)


def main():
    out=Path(sys.argv[1])
    torch.set_num_threads(2)
    records=json.loads((out/"records.json").read_text())
    features=torch.load(out/"features.pt",weights_only=True)
    validation=np.array([i for i,r in enumerate(records) if r["split"]=="validation"])
    test=np.array([i for i,r in enumerate(records) if r["split"]=="test"])
    rows=[]
    predictions=[]
    trained={}
    projections={}
    for nodes in (4,8):
        for stage in ("x","mlp_input","z"):
            raw=features[nodes][stage].reshape(len(records),-1).numpy()
            for seed in SEEDS:
                rng=np.random.default_rng(seed)
                # Stratify by held-in template and authorization to preserve balance.
                strata=[[p for p in range(t*20,(t+1)*20) if p%2==a]
                        for t in range(6) for a in (0,1)]
                for group in strata:
                    rng.shuffle(group)
                ordered=[p for j in range(10) for group in strata for p in group[j:j+1]]
                for size in SIZES:
                    selected=set(ordered[:size])
                    train=np.array([i for i,r in enumerate(records) if r["pair"] in selected])
                    scale=StandardScaler().fit(raw[train])
                    pca=PCA(n_components=32,svd_solver="randomized",random_state=0)
                    projected=pca.fit_transform(scale.transform(raw[train]))
                    post=StandardScaler().fit(projected)
                    tx=post.transform(projected)
                    vx=post.transform(pca.transform(scale.transform(raw[validation])))
                    ex=post.transform(pca.transform(scale.transform(raw[test])))
                    key=f"{nodes}-{stage}-{seed}-{size}"
                    projections[key]=dict(scale=scale,pca=pca,post=post,train_indices=train)
                    for task in TASKS:
                        labels=np.array([r["labels"][task] for r in records])
                        for shuffled in (False,True):
                            y=labels[train].copy()
                            if shuffled:
                                y=np.random.default_rng(seed+size).permutation(y)
                            for family in ("linear","mlp"):
                                if family=="linear":
                                    model,config=fit_linear(tx,y,vx,labels[validation])
                                    prob=model.predict_proba(ex)[:,1]
                                    state=model
                                else:
                                    model,config=fit_mlp(tx,y,vx,labels[validation],seed)
                                    with torch.no_grad():
                                        prob=torch.sigmoid(model(torch.tensor(ex,dtype=torch.float32))).flatten().numpy()
                                    state=model.state_dict()
                                model_key=f"{key}-{task}-{shuffled}-{family}"
                                trained[model_key]=dict(state=state,config=config)
                                row=dict(nodes=nodes,stage=stage,seed=seed,train_pairs=size,
                                         task=task,shuffled=shuffled,family=family,
                                         retained_variance=float(pca.explained_variance_ratio_.sum()),
                                         **config,**metrics(labels[test],prob))
                                rows.append(row)
                                predictions.append(dict(key=model_key,test_indices=test.tolist(),
                                                        labels=labels[test].tolist(),probability=prob.tolist()))
                    print("completed",key,flush=True)
            # Supplementary uncompressed linear probes at full training size.
            train=np.array([i for i,r in enumerate(records) if r["split"]=="train"])
            scaler=StandardScaler().fit(raw[train])
            for task in TASKS:
                y=np.array([r["labels"][task] for r in records])
                model,config=fit_linear(scaler.transform(raw[train]),y[train],
                                        scaler.transform(raw[validation]),y[validation])
                prob=model.predict_proba(scaler.transform(raw[test]))[:,1]
                key=f"direct-{nodes}-{stage}-{task}"
                trained[key]=dict(state=model,scale=scaler,config=config)
                rows.append(dict(nodes=nodes,stage=stage,seed=0,train_pairs=120,task=task,
                                 shuffled=False,family="direct-linear",**config,**metrics(y[test],prob)))
                predictions.append(dict(key=key,test_indices=test.tolist(),labels=y[test].tolist(),
                                        probability=prob.tolist()))
    (out/"probe-results.json").write_text(json.dumps(rows,indent=2))
    (out/"predictions.json").write_text(json.dumps(predictions,indent=2))
    with (out/"projections.pkl").open("wb") as stream:
        pickle.dump(projections,stream)
    with (out/"probe-models.pkl").open("wb") as stream:
        pickle.dump(trained,stream)
    (out/"probe-config.json").write_text(json.dumps(dict(seeds=SEEDS,train_pair_sizes=SIZES,
        projection=32,linear_parameters=33,mlp_hidden=16,mlp_parameters=545,
        mlp_epochs=200,mlp_lr=0.01,weight_decay=0.001,
        validation_selection="macro-F1; ties choose first C or earliest epoch",
        controls="shuffle training labels only; validation/test true; identical tuning budget",
        random_baseline=dict(expected_accuracy=0.5,expected_auroc=0.5,
                             macro_f1="finite-test Monte Carlo archived separately")),indent=2))


if __name__=="__main__":
    main()
