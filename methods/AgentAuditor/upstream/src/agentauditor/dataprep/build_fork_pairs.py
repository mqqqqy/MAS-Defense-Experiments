"""Extract chosen/rejected preferences from divergent reasoning-tree forks."""
import argparse, json, re, random, hashlib, os, sys
import numpy as np

import agentauditor.api as v9
from agentauditor.data.normalize import normalize_answer as qa_norm, em as qa_em


def norm(s):
    if s is None:
        return None
    s = str(s).strip().replace(",", "").replace("$", "").replace(" ", "")
    m = re.findall(r"-?\d+\.?\d*", s)
    if not m:
        return s.lower()
    v = m[-1]
    try:
        f = float(v)
        return str(int(f)) if f == int(f) else str(f)
    except Exception:
        return v


def build_trie(sample, splitter, embedder, tau_merge, lookahead):
    """Mirror of the api tree build (TreeAuditRunner.run_one)."""
    responses = sample["responses"]

    def ans_of(r):
        a = r.get("parsed") or r.get("ans")
        if a is None:
            return None
        s = str(a).strip()
        return s if s else None

    responses = [r for r in responses if ans_of(r) is not None]
    if not responses:
        return None, {}

    agent_answers, agent_reasonings, agent_ids = {}, {}, []
    for r in responses:
        a = int(r["agent_idx"])
        agent_ids.append(a)
        agent_answers[a] = str(r.get("parsed") or r.get("ans")).strip()
        agent_reasonings[a] = r.get("reasoning", "") or ""

    all_steps, all_embed, all_vecs = {}, {}, {}
    for a in agent_ids:
        steps = splitter.split(agent_reasonings[a])
        if a in agent_answers:
            steps = steps + [v9.make_final_step(
                agent_answers[a], structured=v9.uses_structured_steps(splitter))]
        all_steps[a] = steps
        all_embed[a] = [v9.step_embed_text(s) for s in steps]

    dim = None
    for a in agent_ids:
        vecs = embedder.embed(all_embed[a])
        all_vecs[a] = vecs
        if dim is None:
            dim = vecs.shape[1] if vecs.ndim == 2 else 0

    trie = v9.ReasoningTrie(dim=int(dim or 0), tau_merge=tau_merge, lookahead=lookahead)
    for a in agent_ids:
        steps = [v9.step_display_text(s) for s in all_steps[a]]
        if steps:
            trie.insert_trace(a, steps, all_vecs[a])
    return trie, agent_answers


FINAL_PREFIX = "[FINAL_ANSWER]"


def subtree_answers(node):
    """support-weighted FINAL_ANSWER distribution in the subtree rooted at node."""
    counts = {}
    stack = [node]
    while stack:
        cur = stack.pop()
        if cur.rep_text.startswith(FINAL_PREFIX):
            ans = cur.rep_text[len(FINAL_PREFIX):].strip()
            if ans:
                counts[ans] = counts.get(ans, 0) + len(cur.support_agents)
        stack.extend(cur.children)
    return counts


def enumerate_forks(trie):
    """Yield every node with >1 children (BFS over whole tree)."""
    root = trie.get_node_by_id(0)
    stack = [root]
    while stack:
        n = stack.pop()
        if len(n.children) > 1:
            yield n
        stack.extend(n.children)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--in_jsonl", required=True)
    ap.add_argument("--out_jsonl", default=None)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--tau_merge", type=float, default=0.90)
    ap.add_argument("--lookahead", type=int, default=2)
    ap.add_argument("--count_only", action="store_true")
    ap.add_argument("--shuffle_branches", action="store_true",
                    help="deterministically permute branch order (seed=sample_idx+node) to kill positional bias")
    ap.add_argument("--allow_multi_gt", action="store_true",
                    help="accept forks with >1 GT-bearing branch (chosen=highest-support GT branch). "
                         "Needed for wide diverse forks where GT is reached by several personas; still "
                         "the exact deploy task (pick a GT branch over a wrong one).")
    ap.add_argument("--exclude_questions", default=None,
                    help="jsonl whose 'question' field lists items to drop (contamination filter)")
    ap.add_argument("--tokenizer", default=None,
                    help="model/tokenizer path to chat-wrap the prompt EXACTLY like v9 inference "
                         "(build_chat_prompt). Required for train/inference format match.")
    ap.add_argument("--qa", action="store_true",
                    help="free-form QA mode: alias-aware SQuAD-EM for GT-bearing branches and "
                         "qa_normalize keys for branch distinctness (instead of the numeric norm). "
                         "GT + aliases + mv_correct are read from --gt_json keyed by sample_idx.")
    ap.add_argument("--gt_json", default=None,
                    help="(qa) gt.json emitted by qa_gen_diverse: {sample_idx: {gt, aliases, mv_correct, ...}}")
    args = ap.parse_args()

    gt_meta = {}
    if args.qa:
        if not args.gt_json:
            ap.error("--qa requires --gt_json")
        gt_meta = json.load(open(args.gt_json))

    splitter = v9.StepSplitterV1()
    embedder = v9.HashingEmbedder(n_features=256)
    pe = v9.PacketExtractor()

    tok = None
    if args.tokenizer:
        from transformers import AutoTokenizer
        tok = AutoTokenizer.from_pretrained(args.tokenizer, trust_remote_code=True)

    def make_prompt(q, packets):
        # must match v9 Auditor.build_chat_prompt at inference
        if args.qa:
            content = v9.Auditor._build_prompt_qa(q, packets)  # matches --prompt_style qa
        else:
            content = v9.Auditor._build_prompt(q, packets)
        if tok is None:
            return content  # raw (WARNING: mismatches v9 inference chat template)
        return tok.apply_chat_template(
            [{"role": "user", "content": content}],
            tokenize=False, add_generation_prompt=True,
        )

    excl = set()
    if args.exclude_questions:
        for line in open(args.exclude_questions):
            excl.add(json.loads(line)["question"].strip())

    rows = [json.loads(l) for l in open(args.in_jsonl)]
    if args.limit:
        rows = rows[: args.limit]

    n_samples = 0
    n_with_fork = 0        # samples with >=1 real answer-divergent fork
    n_forks = 0            # total answer-divergent forks
    n_distinguishable = 0  # forks with exactly-one GT branch + a wrong branch
    n_mv_correct = 0       # of distinguishable: sample's majority is already correct (damage-guard training)
    n_mv_wrong = 0         # of distinguishable: majority wrong (recover training)
    out_f = open(args.out_jsonl, "w") if args.out_jsonl else None

    for r in rows:
        q = r.get("question", "").strip()
        if q in excl:
            continue
        n_samples += 1
        if args.qa:
            m = gt_meta.get(str(r.get("sample_idx")))
            if m is None:
                continue
            gt_raw = m["gt"]; aliases = m.get("aliases") or []
            g = qa_norm(gt_raw)  # for reporting only; branch match uses alias-aware em below
            mv_correct = bool(m.get("mv_correct"))
        else:
            gt_raw = r.get("gt"); aliases = None
            g = norm(gt_raw)
            mv_correct = bool(r.get("majority_is_correct"))
        trie, agent_answers = build_trie(r, splitter, embedder, args.tau_merge, args.lookahead)
        if trie is None:
            continue
        had = False
        for node in enumerate_forks(trie):
            children = list(node.children)
            if args.shuffle_branches:
                # hash the key: MT seeded with near-sequential ints yields correlated shuffles
                key = f"{r.get('sample_idx', 0)}_{node.node_id}".encode()
                seed = int(hashlib.md5(key).hexdigest()[:12], 16)
                perm = list(range(len(children)))
                random.Random(seed).shuffle(perm)
                children = [children[i] for i in perm]
            br_ans = [subtree_answers(ch) for ch in children]
            if args.qa:
                # qa_normalize keys for distinctness; alias-aware SQuAD-EM for GT membership
                norm_sets = [set(qa_norm(a) for a in d.keys() if qa_norm(a)) for d in br_ans]
                gt_bearing = [any(qa_em(a, gt_raw, aliases) == 1.0 for a in d.keys()) for d in br_ans]
            else:
                norm_sets = [set(norm(a) for a in d.keys()) for d in br_ans]
                gt_bearing = [(g in s) for s in norm_sets]
            distinct = {frozenset(s) for s in norm_sets}
            if len(distinct) <= 1:
                continue  # branches agree on answer -> not a real divergence
            n_forks += 1
            had = True
            gt_branches = [i for i, hit in enumerate(gt_bearing) if hit]
            wrong_branches = [i for i, (s, hit) in enumerate(zip(norm_sets, gt_bearing)) if s and not hit]
            ok = (len(gt_branches) >= 1) if args.allow_multi_gt else (len(gt_branches) == 1)
            if not ok or not wrong_branches:
                continue
            n_distinguishable += 1
            if mv_correct:
                n_mv_correct += 1
            else:
                n_mv_wrong += 1
            if out_f:
                packets = pe.build_packets(q, node, children, trie, agent_answers)
                prompt = make_prompt(q, packets)
                # positive = highest-support GT branch (deploy target); shuffled tie-break
                gb = list(gt_branches)
                if args.shuffle_branches:
                    random.Random(seed ^ 0x27d4eb2f).shuffle(gb)
                chosen_b = max(gb, key=lambda i: len(children[i].support_agents))
                # negative = highest-support wrong branch; break ties randomly
                wb = list(wrong_branches)
                if args.shuffle_branches:
                    random.Random(seed ^ 0x5bd1e995).shuffle(wb)
                rej_b = max(wb, key=lambda i: len(children[i].support_agents))

                def decision(bidx):
                    return json.dumps({
                        "winner_branch": bidx,
                        "confidence": 0.9,
                        "fatal": False,
                        "reasons": [],
                    }, ensure_ascii=False)
                out_f.write(json.dumps({
                    "prompt": prompt,
                    "chosen": decision(chosen_b),
                    "rejected": decision(rej_b),
                    "meta": {
                        "sample_idx": r.get("sample_idx"),
                        "gt": g, "mv_correct": mv_correct,
                        "num_branches": len(children),
                        "chosen_branch": chosen_b, "rejected_branch": rej_b,
                    },
                }, ensure_ascii=False) + "\n")
        if had:
            n_with_fork += 1

    if out_f:
        out_f.close()
    print(json.dumps({
        "in": args.in_jsonl,
        "tau": args.tau_merge,
        "n_samples": n_samples,
        "n_with_fork": n_with_fork,
        "n_forks": n_forks,
        "n_distinguishable_pairs": n_distinguishable,
        "of_which_mv_correct(damage)": n_mv_correct,
        "of_which_mv_wrong(recover)": n_mv_wrong,
    }, indent=2))


if __name__ == "__main__":
    main()
