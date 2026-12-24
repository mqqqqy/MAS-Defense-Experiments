"""Build permutation-balanced, all-negative fork training units."""
import argparse, json, os, hashlib, random
from collections import Counter

# branch permuter (round-trip checked per fork)
from agentauditor.dataprep.perm_eval_canonical import parse_branches, rebuild

BOS = "<|begin_of_text|>"


def decision(bidx):
    # terse production schema (reasons=[])
    return json.dumps({"winner_branch": bidx, "confidence": 0.9,
                       "fatal": False, "reasons": []}, ensure_ascii=False)


def cyclic_orders(K):
    """Return the K cyclic rotations as `order` lists (order[new_slot] = old_slot).
    Rotation rot moves content of old slot s -> new slot (s+rot)%K, i.e. order[i]=(i-rot)%K.
    For K=2 this is {identity, swap}; for K=3 the 3 rotations guarantee every content id
    visits every slot exactly once."""
    return [tuple((i - rot) % K for i in range(K)) for rot in range(K)]


def group_key(m):
    # "source problem" identity: a GSM8K/MATH question. Forks of the same question (across
    # baselines/buckets) must never straddle the train/val boundary.
    return (m["dataset"], m["sample_idx"])


def split_groups(rows, val_frac, seed):
    """Deterministic group-level split by hashing the group key with a fixed salt."""
    keys = sorted({group_key(r["meta"]) for r in rows})
    val = set()
    salt = f"phase3b-val-{seed}".encode()
    scored = []
    for k in keys:
        h = hashlib.sha256(salt + repr(k).encode()).hexdigest()
        scored.append((int(h[:16], 16) / 16**16, k))
    scored.sort()
    n_val = round(len(keys) * val_frac)
    for _, k in scored[:n_val]:
        val.add(k)
    return val


def strip_leading_bos(prompt):
    assert prompt.startswith(BOS), prompt[:40]
    return prompt[len(BOS):]


# Optional caps to bound the K(K-1) pair blow-up on WIDE forks (e.g. 8-way persona-diverse
# forks -> 56 pairs each). 0/unset = full all-rotations x all-negatives (original behavior).
# A few rotations + hardest negatives already debias slot position without the blow-up.
_MAX_ROT = int(os.environ.get("BAL_MAX_ROT", "0"))
_MAX_NEG = int(os.environ.get("BAL_MAX_NEG", "0"))


def build_fork_pairs(row, singlebos=False):
    """Return (K, list_of_pairs) for one original fork under the balanced all-negative scheme."""
    m = row["meta"]; K = m["num_branches"]; g = m["chosen_branch"]
    wrongs = [b for b in range(K) if b != g]  # all wrong branches (K=2 -> 1, K=3 -> 2)
    pre, bodies, ids, suf = parse_branches(row["prompt"])
    assert ids == list(range(K)) and len(bodies) == K, (ids, K)
    # safety: identity rotation reproduces source prompt byte-for-byte
    assert rebuild(pre, bodies, tuple(range(K)), suf) == row["prompt"], "roundtrip"
    orders = list(enumerate(cyclic_orders(K)))
    if _MAX_ROT and K > _MAX_ROT:
        # deterministic evenly-spaced subset of rotations (still visits varied slots)
        seed = int(hashlib.sha256(repr(group_key(m)).encode()).hexdigest()[:8], 16)
        idxs = sorted(random.Random(seed).sample(range(len(orders)), _MAX_ROT))
        orders = [orders[i] for i in idxs]
    pairs = []
    for rot, order in orders:
        new_prompt = rebuild(pre, bodies, order, suf)
        if singlebos:
            new_prompt = strip_leading_bos(new_prompt)
        new_g = (g + rot) % K
        assert order[new_g] == g
        rot_wrongs = wrongs
        if _MAX_NEG and len(wrongs) > _MAX_NEG:
            # deterministic per-(fork,rotation) subset of hardest/varied negatives
            seed = int(hashlib.sha256((repr(group_key(m)) + f":{rot}").encode()).hexdigest()[:8], 16)
            rot_wrongs = random.Random(seed).sample(wrongs, _MAX_NEG)
        for w in rot_wrongs:
            new_w = (w + rot) % K
            assert order[new_w] == w and new_w != new_g
            pairs.append({
                "prompt": new_prompt,
                "chosen": decision(new_g),
                "rejected": decision(new_w),
                "chosen_branch": new_g, "rejected_branch": new_w,
                "rotation": rot,
            })
    return K, pairs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--in_jsonl",
                    default="train_data/fork_units/train_pool_tagged.jsonl")
    ap.add_argument("--out_dir", default="train_data/fork_units/default")
    ap.add_argument("--val_frac", type=float, default=0.10)
    ap.add_argument("--seed", type=int, default=1234)
    ap.add_argument("--emit_singlebos", action="store_true",
                    help="also emit single-BOS units (leading literal BOS stripped)")
    args = ap.parse_args()

    rows = [json.loads(l) for l in open(args.in_jsonl)]
    val_keys = split_groups(rows, args.val_frac, args.seed)
    os.makedirs(args.out_dir, exist_ok=True)

    stats = {"train": Counter(), "val": Counter()}
    fork_id = 0

    def units_and_pairs(singlebos):
        nonlocal fork_id
        fork_id = 0
        b_units = {"train": [], "val": []}
        a_pairs = {"train": [], "val": []}
        for r in rows:
            m = r["meta"]
            split = "val" if group_key(m) in val_keys else "train"
            K, pairs = build_fork_pairs(r, singlebos=singlebos)
            w = 1.0 / len(pairs)
            unit = {
                "fork_id": fork_id, "K": K, "meta": m,
                "pair_weight": w, "n_pairs": len(pairs), "pairs": pairs,
            }
            b_units[split].append(unit)
            # EXACT original production pair (single rejected), double BOS untouched
            a_prompt = strip_leading_bos(r["prompt"]) if singlebos else r["prompt"]
            a_pairs[split].append({
                "prompt": a_prompt, "chosen": r["chosen"], "rejected": r["rejected"],
                "meta": m, "fork_id": fork_id, "K": K,
            })
            if not singlebos:
                stats[split][f"K{K}"] += 1
                stats[split]["forks"] += 1
                stats[split]["pairs"] += len(pairs)
            fork_id += 1
        return b_units, a_pairs

    b_units, a_pairs = units_and_pairs(singlebos=False)
    tag = ""

    def dump(name, recs):
        p = os.path.join(args.out_dir, name)
        with open(p, "w") as f:
            for x in recs:
                f.write(json.dumps(x, ensure_ascii=False) + "\n")
        return p

    dump("train_units.jsonl", b_units["train"])       # balanced units (production recipe)
    dump("val_units.jsonl", b_units["val"])
    dump("pairs.jsonl", a_pairs["train"])             # original unbalanced pairs
    dump("pairs_val.jsonl", a_pairs["val"])

    if args.emit_singlebos:
        b_units_s, a_pairs_s = units_and_pairs(singlebos=True)   # single-BOS variant
        dump("train_units_singlebos.jsonl", b_units_s["train"])
        dump("val_units_singlebos.jsonl", b_units_s["val"])
        dump("pairs_singlebos.jsonl", a_pairs_s["train"])
        dump("pairs_val_singlebos.jsonl", a_pairs_s["val"])

    split_info = {
        "group_key": "(dataset, sample_idx)",
        "val_frac": args.val_frac, "seed": args.seed,
        "n_groups_total": len({group_key(r["meta"]) for r in rows}),
        "n_groups_val": len(val_keys),
        "n_forks_total": len(rows),
        "train": dict(stats["train"]), "val": dict(stats["val"]),
        "val_keys_sample": sorted(map(list, val_keys))[:20],
    }
    with open(os.path.join(args.out_dir, "split.json"), "w") as f:
        json.dump(split_info, f, indent=2)
    print(json.dumps(split_info, indent=2))


if __name__ == "__main__":
    main()
