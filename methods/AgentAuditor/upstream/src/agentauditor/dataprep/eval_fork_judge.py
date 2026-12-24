"""Evaluate a base or LoRA fork judge on held-out natural and permuted forks."""
import argparse, json, os
from collections import defaultdict

import torch
from transformers import AutoTokenizer, AutoModelForCausalLM

from agentauditor.dataprep.perm_eval_canonical import parse_branches, rebuild
from agentauditor.train.decision_eval import canonical_pick, branch_token_ids

LLAMA = os.environ.get("AGENTAUDITOR_BASE_MODEL", "meta-llama/Llama-3.1-8B-Instruct")
TEST = "train_data/fork_units/test_pool_tagged.jsonl"


def cyclic_orders(K):
    return [tuple((i - rot) % K for i in range(K)) for rot in range(K)]


def build_test_items(path):
    """Return two lists of eval items {prompt,K,gt_branch,rotation,identity,fork_id}:
    natural (identity only) and perm (all K rotations)."""
    natural, perm = [], []
    for fid, line in enumerate(open(path)):
        r = json.loads(line)
        m = r["meta"]; K = m["num_branches"]; g = m["chosen_branch"]
        pre, bodies, ids, suf = parse_branches(r["prompt"])
        assert ids == list(range(K)) and rebuild(pre, bodies, tuple(range(K)), suf) == r["prompt"]
        for rot, order in enumerate(cyclic_orders(K)):
            item = {"prompt": rebuild(pre, bodies, order, suf), "K": K,
                    "gt_branch": (g + rot) % K, "rotation": rot,
                    "identity": rot == 0, "fork_id": fid}
            perm.append(item)
            if rot == 0:
                natural.append(item)
    return natural, perm


@torch.no_grad()
def eval_items(model, tok, items, device):
    rows = []
    for b in items:
        pk = canonical_pick(model, tok, b["prompt"], b["K"], b["gt_branch"], device)
        pk.update(gt_slot=b["gt_branch"], identity=b["identity"], fork_id=b["fork_id"], K=b["K"])
        rows.append(pk)
    return rows


def summarize(rows):
    n = len(rows)
    acc = sum(r["restricted_correct"] for r in rows) / n
    fv = sum(r["fullvocab_correct"] for r in rows) / n
    by_acc, by_m = defaultdict(list), defaultdict(list)
    for r in rows:
        by_acc[r["gt_slot"]].append(r["restricted_correct"])
        by_m[r["gt_slot"]].append(r["restricted_margin"])
    slot_acc = {int(s): round(sum(v) / len(v), 4) for s, v in sorted(by_acc.items())}
    slot_m = {int(s): round(sum(v) / len(v), 4) for s, v in sorted(by_m.items())}
    macro = sum(slot_acc.values()) / len(slot_acc)
    idgap = max(slot_acc.values()) - min(slot_acc.values())
    ident = [r["restricted_correct"] for r in rows if r["identity"]]
    nonid = [r["restricted_correct"] for r in rows if not r["identity"]]
    ia = sum(ident) / len(ident) if ident else None
    pa = sum(nonid) / len(nonid) if nonid else None
    spread = sum(max(r["branch_logits"]) - min(r["branch_logits"]) for r in rows) / n
    # K=3 all-negative diagnosis
    k3 = [r for r in rows if r["K"] == 3]
    win_one_lose_other = lose_any = 0
    for r in k3:
        bl = r["branch_logits"]; g = r["gt_slot"]
        others = [bl[b] for b in range(3) if b != g]
        beats = sum(bl[g] > o for o in others)
        if beats >= 1 and beats < len(others):
            win_one_lose_other += 1
        if beats < len(others):
            lose_any += 1
    return {
        "n": n, "restricted_acc": round(acc, 4), "fullvocab_acc": round(fv, 4),
        "macro_id_acc": round(macro, 4), "id_gap": round(idgap, 4),
        "slot_acc": slot_acc, "slot_margin": slot_m,
        "identity_acc": round(ia, 4) if ia is not None else None,
        "perm_acc": round(pa, 4) if pa is not None else None,
        "perm_robust_gain": round(pa - ia, 4) if (ia is not None and pa is not None) else None,
        "branch_logit_spread": round(spread, 4),
        "k3_n": len(k3),
        "k3_win_one_lose_other_rate": round(win_one_lose_other / len(k3), 4) if k3 else None,
        "k3_lose_to_any_wrong_rate": round(lose_any / len(k3), 4) if k3 else None,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--adapter", default="none", help="'none' for base, else path (rel to  ok)")
    ap.add_argument("--tag", required=True, help="label for the output file, e.g. base / trained")
    ap.add_argument("--test", default=TEST)
    ap.add_argument("--out_dir", default="out/fork_judge_eval")
    args = ap.parse_args()
    os.makedirs(args.out_dir, exist_ok=True)

    tok = AutoTokenizer.from_pretrained(LLAMA)
    if tok.pad_token is None:
        tok.pad_token = tok.eos_token
    branch_token_ids(tok, 3)

    model = AutoModelForCausalLM.from_pretrained(LLAMA, dtype=torch.bfloat16,
                                                 attn_implementation="eager").cuda()
    adapter = args.adapter          # relative paths resolve against cwd (repo root), e.g. runs/fork_judge_*
    if adapter != "none":
        from peft import PeftModel
        model = PeftModel.from_pretrained(model, adapter)
        model = model.merge_and_unload()   # fold adapter for clean deterministic inference
    model.eval()
    dev = model.device

    natural, perm = build_test_items(args.test)
    print(f"[{args.tag}] TEST natural={len(natural)} perm={len(perm)} items", flush=True)
    nat_rows = eval_items(model, tok, natural, dev)
    perm_rows = eval_items(model, tok, perm, dev)

    out = {"tag": args.tag, "adapter": adapter,
           "natural": summarize(nat_rows), "perm": summarize(perm_rows)}
    path = os.path.join(args.out_dir, f"{args.tag}_test.json")
    with open(path, "w") as f:
        json.dump(out, f, indent=2)
    print(json.dumps(out, indent=2))
    print(f"WROTE {path}", flush=True)


if __name__ == "__main__":
    main()
