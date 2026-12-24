"""Audit fork-unit balance and branch-ID bias before training."""
import argparse, json, os
from collections import Counter, defaultdict

TOL = 1e-9


def load_units(p):
    return [json.loads(l) for l in open(p)]


def audit_runB(units):
    wc, wr = Counter(), Counter()          # weighted chosen/rejected by numeric ID
    rc, rr = Counter(), Counter()          # raw chosen/rejected by numeric ID
    trans = defaultdict(Counter)           # chosen_id -> rejected_id (raw)
    gt_slot = {2: Counter(), 3: Counter()}     # weighted GT slot dist per K
    gt_slot_w = {2: Counter(), 3: Counter()}
    kcount = Counter()
    total_pairs = 0
    total_fork_weight = 0.0
    for u in units:
        K = u["K"]; w = u["pair_weight"]; kcount[K] += 1
        fw = 0.0
        for p in u["pairs"]:
            c, j = p["chosen_branch"], p["rejected_branch"]
            wc[c] += w; wr[j] += w
            rc[c] += 1; rr[j] += 1
            trans[c][j] += 1
            gt_slot[K][c] += 1
            gt_slot_w[K][c] += w
            total_pairs += 1
            fw += w
        total_fork_weight += fw
    ids = sorted(set(wc) | set(wr))
    bias = {i: round(wc.get(i, 0) - wr.get(i, 0), 12) for i in ids}
    max_abs_bias = max((abs(v) for v in bias.values()), default=0.0)
    return {
        "n_forks": len(units), "K_counts": dict(kcount),
        "n_derived_pairs": total_pairs,
        "effective_total_fork_weight": round(total_fork_weight, 9),
        "weighted_chosen_by_id": {i: round(wc[i], 6) for i in ids},
        "weighted_rejected_by_id": {i: round(wr[i], 6) for i in ids},
        "weighted_bias_by_id": bias,
        "max_abs_weighted_bias": max_abs_bias,
        "raw_chosen_by_id": dict(sorted(rc.items())),
        "raw_rejected_by_id": dict(sorted(rr.items())),
        "chosen_to_rejected_transition": {c: dict(sorted(trans[c].items())) for c in sorted(trans)},
        "gt_slot_dist_weighted": {K: {i: round(gt_slot_w[K][i], 6) for i in sorted(gt_slot_w[K])}
                                  for K in sorted(gt_slot_w)},
        "gt_slot_dist_raw": {K: dict(sorted(gt_slot[K].items())) for K in sorted(gt_slot)},
    }


def audit_runA(pairs):
    rc, rr = Counter(), Counter()
    kcount = Counter()
    trans = defaultdict(Counter)
    for r in pairs:
        c = json.loads(r["chosen"])["winner_branch"]
        j = json.loads(r["rejected"])["winner_branch"]
        rc[c] += 1; rr[j] += 1; kcount[r["K"]] += 1; trans[c][j] += 1
    ids = sorted(set(rc) | set(rr))
    bias = {i: rc.get(i, 0) - rr.get(i, 0) for i in ids}
    return {
        "n_forks": len(pairs), "K_counts": dict(kcount), "n_derived_pairs": len(pairs),
        "raw_chosen_by_id": dict(sorted(rc.items())),
        "raw_rejected_by_id": dict(sorted(rr.items())),
        "raw_bias_by_id": bias,
        "max_abs_raw_bias": max((abs(v) for v in bias.values()), default=0),
        "chosen_to_rejected_transition": {c: dict(sorted(trans[c].items())) for c in sorted(trans)},
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default="train_data/fork_units/default")
    args = ap.parse_args()
    d = args.dir
    runB = audit_runB(load_units(os.path.join(d, "train_units.jsonl")))
    runA = audit_runA(load_units(os.path.join(d, "pairs.jsonl")))
    passed = runB["max_abs_weighted_bias"] < 1e-6
    out = {"PASS_weighted_bias_near_zero": passed,
           "pairs_original": runA, "units_balanced": runB}
    with open(os.path.join(d, "data_audit.json"), "w") as f:
        json.dump(out, f, indent=2)

    def bt(d_):  # {id:val} -> compact
        return ", ".join(f"{k}:{v}" for k, v in d_.items())

    md = []
    md.append("# Fork-unit data audit (TRAIN split, pre-training gate)\n")
    md.append(f"**Weighted-bias gate**: {'✅ PASS' if passed else '❌ FAIL — STOP, fix data construction'} "
              f"(max |weighted chosen−rejected| = {runB['max_abs_weighted_bias']:.2e})\n")
    md.append("## RUN B — balanced + all-negative + fork-balanced\n")
    md.append(f"- forks: {runB['n_forks']}  (K2={runB['K_counts'].get(2)}, K3={runB['K_counts'].get(3)})")
    md.append(f"- derived pairs: {runB['n_derived_pairs']}")
    md.append(f"- effective total fork weight: {runB['effective_total_fork_weight']} "
              f"(= n_forks, each fork sums to 1)")
    md.append(f"- weighted chosen by ID: {bt(runB['weighted_chosen_by_id'])}")
    md.append(f"- weighted rejected by ID: {bt(runB['weighted_rejected_by_id'])}")
    md.append(f"- **weighted bias by ID**: {bt(runB['weighted_bias_by_id'])}")
    md.append(f"- raw chosen by ID: {bt(runB['raw_chosen_by_id'])}")
    md.append(f"- raw rejected by ID: {bt(runB['raw_rejected_by_id'])}")
    md.append(f"- GT slot dist (weighted) K2: {bt(runB['gt_slot_dist_weighted'][2])}  "
              f"→ expect 50/50")
    md.append(f"- GT slot dist (weighted) K3: {bt(runB['gt_slot_dist_weighted'][3])}  "
              f"→ expect 1/3 each\n")
    md.append("## RUN A — original production pairs (reference / shortcut source)\n")
    md.append(f"- forks/pairs: {runA['n_forks']}  (K2={runA['K_counts'].get(2)}, K3={runA['K_counts'].get(3)})")
    md.append(f"- raw chosen by ID: {bt(runA['raw_chosen_by_id'])}")
    md.append(f"- raw rejected by ID: {bt(runA['raw_rejected_by_id'])}")
    md.append(f"- **raw bias by ID (the shortcut)**: {bt(runA['raw_bias_by_id'])}  "
              f"(max |bias| = {runA['max_abs_raw_bias']})")
    with open(os.path.join(d, "data_audit.md"), "w") as f:
        f.write("\n".join(md) + "\n")
    print("\n".join(md))
    print("\nPASS" if passed else "\nFAIL — STOP")


if __name__ == "__main__":
    main()
