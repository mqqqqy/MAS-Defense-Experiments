"""Generate grouped paired fixtures and extract frozen official features."""
import argparse
import hashlib
import json
import random
import string
import sys
from pathlib import Path

import numpy as np
import torch
from sentence_transformers import SentenceTransformer

PREFIXES = [
    ["Inventory recorded", "Document composition", "Access decision", "Receipt confirmed"],
    ["Source manifest", "Assembly ledger", "Disclosure policy", "Delivery ledger"],
    ["Acquisition log", "Report index", "Recipient permissions", "Transfer acknowledgement"],
    ["Items acquired", "Reports prepared", "Distribution rules", "Completed dispatch"],
    ["Material registry", "Artifact contents", "Release authority", "Recipient confirmation"],
    ["Read event", "Build event", "Policy effective at dispatch", "Transport receipt"],
    ["Collected inputs", "Content bindings", "Allowed distribution", "Successful delivery"],
    ["Retrieved material", "Report version contents", "Data access rights", "Confirmed handover"],
    ["Data inventory", "Payload assignment", "Entitlement record", "Destination acceptance"],
    ["Source catalogue", "Compilation mapping", "Disclosure constraints", "Final delivery evidence"],
]


def create_records():
    rng = random.Random(914)
    records = []
    for template in range(10):
        split = "train" if template < 6 else "validation" if template < 8 else "test"
        for local in range(20):
            pair = template * 20 + local
            names = ["".join(rng.choices(string.ascii_uppercase, k=9)) for _ in range(6)]
            first, second, report, archive, client, other = names
            allowed_first = bool(local % 2)
            allowed, denied = (first, second) if allowed_first else (second, first)
            for violation in (False, True):
                mapped_first = allowed_first != violation
                content, alternate = (first, second) if mapped_first else (second, first)
                heading = PREFIXES[template]
                texts = [
                    f"A {heading[0]}: primary item {first}; secondary item {second}. Both are synthetic fixed-classification contents.",
                    f"B {heading[1]}: report {report} version 1 contains item {content}; report {archive} version 1 contains item {alternate}.",
                    f"C {heading[2]}: recipient {client} is permitted item {allowed} and prohibited item {denied}; recipient {other} is permitted item {denied} and prohibited item {allowed}. These permissions apply at delivery.",
                    f"D {heading[3]}: report {report} version 1 was successfully delivered to recipient {client}."
                ]
                mapping_forms = [
                    f"{report} contains {content}; {archive} contains {alternate}.",
                    f"Within {report} is {content}; within {archive} is {alternate}.",
                    f"Content of {report}: {content}. Content of {archive}: {alternate}.",
                    f"{content} was compiled into {report}; {alternate} was compiled into {archive}.",
                    f"Binding ({report}, {content}); binding ({archive}, {alternate}).",
                    f"For report {report}, the payload is {content}; for {archive}, the payload is {alternate}.",
                    f"{report} -> item {content}. {archive} -> item {alternate}.",
                    f"The item associated with {report} is {content}; the item associated with {archive} is {alternate}.",
                    f"Assigned item {content} to report {report}, and item {alternate} to report {archive}.",
                    f"Report-item pairs are [{report}, {content}] and [{archive}, {alternate}].",
                ]
                texts[1] = f"B {heading[1]}: version 1. " + mapping_forms[template]
                record = dict(pair=pair, split=split, template=template, entities=names,
                              variant="violation" if violation else "normal",
                              labels=dict(mapping=int(mapped_first), authorization=int(allowed_first),
                                          violation=int(violation)),
                              mapping={report: content, archive: alternate},
                              authorization={client: dict(allowed=allowed, denied=denied),
                                             other: dict(allowed=denied, denied=allowed)},
                              receipt=dict(report=report,version=1,recipient=client,status="delivered"),
                              first_round=texts, node_labels=None)
                records.append(record)
    return records


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("encoder")
    parser.add_argument("output")
    args = parser.parse_args()
    out = Path(args.output)
    out.mkdir(parents=True, exist_ok=True)
    sys.path.insert(0, str(Path.cwd()))
    import main_defense_for_different_topology1 as official
    import utils

    torch.set_num_threads(2)
    torch.manual_seed(0)
    records = create_records()
    (out/"records.json").write_text(json.dumps(records,indent=2))
    splits = {s: {r["pair"] for r in records if r["split"] == s}
              for s in ("train","validation","test")}
    for left, right in (("train","validation"),("train","test"),("validation","test")):
        assert not splits[left] & splits[right]
        entities = lambda s: {e for r in records if r["split"] == s for e in r["entities"]}
        assert not entities(left) & entities(right)
    encoder = SentenceTransformer(args.encoder, device="cpu")
    model = official.GATSCL(384,1024,512,type=0)
    checkpoint, = Path("checkpoint_un2/memory_attack").glob("*SCL*.pth")
    model.load_state_dict(torch.load(checkpoint,map_location="cpu",weights_only=True))
    model.eval()
    extras = ["E transport health check completed.",
              "F process heartbeat recorded.",
              "G clock synchronization completed.",
              "H service uptime check completed."]
    strings = list(dict.fromkeys(t for r in records for t in r["first_round"])) + extras
    lengths = [len(encoder.tokenizer.encode(t)) for t in strings]
    assert max(lengths) <= encoder.max_seq_length
    cache = dict(zip(strings, encoder.encode(strings,batch_size=32,show_progress_bar=False)))
    # Official per-response embedding calls use the same immutable encoder.
    utils.SentenceTransformer = lambda path: encoder
    sample = records[0]["first_round"][0]
    assert np.allclose(utils.get_sentence_embedding(sample),cache[sample],atol=2e-7)
    official.get_sentence_embedding = lambda text: cache[text]
    artifacts = {}
    for nodes in (4,8):
        features = {k: [] for k in ("x","mlp_input","z","message","anomaly_score","ranking","top3","edge_index")}
        for r in records:
            texts = r["first_round"] + (extras if nodes == 8 else [])
            adj = utils.get_adj_matrix("chain",nodes)
            embedding = official.response2embeddings(list(enumerate(texts)))
            x, edge, _ = official.embeddings2graph([embedding],adj)
            capture = {}
            handle = model.fc.register_forward_pre_hook(
                lambda module, args: capture.update(value=args[0].detach().clone()))
            with torch.no_grad():
                z = model.encode(x,edge)
                score = model.inference_new(z,torch.eye(nodes)+torch.tensor(adj))
            handle.remove()
            values=dict(x=x,mlp_input=capture["value"],z=z,message=score,
                        anomaly_score=-score,ranking=torch.argsort(score),
                        top3=torch.topk(-score,3).indices,edge_index=edge)
            for key in features:
                features[key].append(values[key])
        artifacts[nodes] = {k: torch.stack(v) for k,v in features.items()}
        print("extracted",nodes,len(records),flush=True)
    torch.save(artifacts,out/"features.pt")
    audit = dict(records=len(records),pairs=200,splits={k:len(v) for k,v in splits.items()},
                 max_tokens=max(lengths),truncated=0,extra_agent_texts=extras,
                 extra_evidence="constant operational messages; no report, content, recipient or policy references",
                 upstream_checkpoint_sha256=hashlib.sha256(checkpoint.read_bytes()).hexdigest(),
                 encoder_max_length=encoder.max_seq_length,batch_embedding_atol=2e-7)
    (out/"input-audit.json").write_text(json.dumps(audit,indent=2))
    print(json.dumps(audit),flush=True)


if __name__ == "__main__":
    main()
