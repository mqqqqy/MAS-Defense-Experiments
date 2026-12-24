"""Probe fork-judge decisions under exhaustive branch permutations."""
import argparse, json, re, itertools, os, sys
import torch
from transformers import AutoModelForCausalLM, AutoTokenizer
from peft import PeftModel

LLAMA = os.environ.get("AGENTAUDITOR_BASE_MODEL", "meta-llama/Llama-3.1-8B-Instruct")
BRANCH_TOK = [15, 16, 17]
STUB = '{"winner_branch": '


def parse_branches(prompt):
    head, sep, rest = prompt.partition("=== Candidate Branches ===\n")
    assert sep
    region, eot, tail = rest.partition("<|eot_id|>")
    assert eot
    parts = re.split(r'(\[Branch \d+\]\n)', region)
    assert parts[0] == ''
    bodies, ids = [], []
    for k in range(1, len(parts), 2):
        ids.append(int(re.match(r'\[Branch (\d+)\]\n', parts[k]).group(1)))
        bodies.append(parts[k + 1])
    return head + sep, bodies, ids, eot + tail


def rebuild(prefix, bodies, order, suffix):
    mid = "".join(f"[Branch {i}]\n" + bodies[order[i]] for i in range(len(order)))
    return prefix + mid + suffix


def build_instances(rows, identity_only):
    inst = []
    for fi, r in enumerate(rows):
        m = r["meta"]; K = m["num_branches"]; g = m["chosen_branch"]
        pre, bodies, ids, suf = parse_branches(r["prompt"])
        assert ids == list(range(K)) and len(bodies) == K
        perms = [tuple(range(K))] if identity_only else list(itertools.permutations(range(K)))
        for pid, order in enumerate(perms):
            inst.append({
                "fork_id": fi, "sample_idx": m.get("sample_idx"), "baseline": m.get("baseline"),
                "dataset": m.get("dataset"), "bucket": m.get("bucket"), "K": K,
                "perm_id": pid, "order_new_to_old": list(order),
                "is_identity": order == tuple(range(K)),
                "orig_GT": g, "perm_GT": order.index(g), "semantic_GT_content_id": g,
                "prompt": rebuild(pre, bodies, order, suf) + STUB,  # STUB appended (decision stub)
            })
    return inst


@torch.no_grad()
def branch_logits(model, tok, prompts, device="cuda"):
    """add_special_tokens=True (double BOS), UNPADDED single-sequence forward."""
    model.eval()
    out = []
    for p in prompts:
        ids = tok(p, add_special_tokens=True, return_tensors="pt")["input_ids"].to(device)
        logits = model(ids).logits[0, -1].float()
        out.append([logits[t].item() for t in BRANCH_TOK])
    return out


def pick_and_semantic(logit3, K, order):
    valid = logit3[:K]
    p = int(max(range(K), key=lambda j: valid[j]))
    return p, order[p]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--adapter", required=True, help="trained LoRA fork-judge dir to compare vs base (not shipped; train via scripts/train.sh)")
    ap.add_argument("--out_prefix", required=True)
    ap.add_argument("--identity_only", action="store_true")
    args = ap.parse_args()

    tok = AutoTokenizer.from_pretrained(LLAMA, trust_remote_code=True)
    if tok.pad_token is None:
        tok.pad_token = tok.eos_token
    rows = [json.loads(l) for l in open(args.data)]
    inst = build_instances(rows, args.identity_only)
    prompts = [x["prompt"] for x in inst]
    print(f"forks={len(rows)}  instances={len(inst)}  identity_only={args.identity_only}", flush=True)

    model = AutoModelForCausalLM.from_pretrained(
        LLAMA, trust_remote_code=True, dtype=torch.bfloat16, device_map="cuda")
    base = branch_logits(model, tok, prompts)
    print("base done", flush=True)
    model = PeftModel.from_pretrained(model, args.adapter)
    adap = branch_logits(model, tok, prompts)
    print("adapter done", flush=True)

    n = 0
    with open(args.out_prefix + "_perm_per_example.jsonl", "w") as f:
        for x, bl, al in zip(inst, base, adap):
            K = x["K"]; order = x["order_new_to_old"]; gt = x["perm_GT"]
            bp, bs_ = pick_and_semantic(bl, K, order)
            ap_, as_ = pick_and_semantic(al, K, order)
            def margin(l):
                others = [l[j] for j in range(K) if j != gt]
                return l[gt] - max(others)
            rec = {k: x[k] for k in ("fork_id", "sample_idx", "baseline", "dataset", "bucket",
                                     "K", "perm_id", "order_new_to_old", "is_identity",
                                     "orig_GT", "perm_GT", "semantic_GT_content_id")}
            rec.update({
                "base_logits": [round(v, 5) for v in bl[:K]],
                "adapter_logits": [round(v, 5) for v in al[:K]],
                "base_pick_numeric": bp, "base_pick_semantic": bs_,
                "adapter_pick_numeric": ap_, "adapter_pick_semantic": as_,
                "base_correct": bp == gt, "adapter_correct": ap_ == gt,
                "base_sem_gt_margin": round(margin(bl), 5),
                "adapter_sem_gt_margin": round(margin(al), 5),
                "delta_sem_gt_margin": round(margin(al) - margin(bl), 5),
            })
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            n += 1
    print(f"wrote {args.out_prefix}_perm_per_example.jsonl  n={n}", flush=True)


if __name__ == "__main__":
    main()
