#!/usr/bin/env python3
"""Run the cached or live three-input AgentAuditor demo."""
import argparse
import glob
import json
import os
import subprocess
import sys
import tempfile

from ..data.adapters import get_dataset, normalize_crowd_row, resolve_adapter
from ..eval.scorers import make_scorer
from ..eval.metrics import mcnemar

# repo root = .../agentauditor  (demo.py -> eval -> agentauditor -> src -> ROOT)
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
SRC = os.path.join(ROOT, "src")
# Base model + interpreter are environment-provided (nothing repo-specific is hardcoded):
#   AGENTAUDITOR_BASE_MODEL  HF id or local path of Llama-3.1-8B-Instruct (default: HF id)
#   AGENTAUDITOR_PYTHON      vLLM-env python for the (live) core pass    (default: current)
DEFAULT_LLAMA = os.environ.get("AGENTAUDITOR_BASE_MODEL", "meta-llama/Llama-3.1-8B-Instruct")
DEFAULT_PY = os.environ.get("AGENTAUDITOR_PYTHON", sys.executable)


def load_jsonl(path):
    rows = []
    with open(path) as f:
        for l in f:
            l = l.strip()
            if l:
                rows.append(json.loads(l))
    return rows


def load_preds(path):
    return {str(r["sample_idx"]): r.get("pred_answer") for r in load_jsonl(path)}


def run_core(data_path, cfg, use_lora, llama, gpu, limit, workdir, py, adapter=None):
    """Run one core-auditor pass; return {sid: pred_answer}."""
    os.makedirs(workdir, exist_ok=True)
    in_path = os.path.join(workdir, "in.jsonl")
    rows = load_jsonl(data_path)
    if limit and limit > 0:
        rows = rows[:limit]
    with open(in_path, "w") as fo:
        for r in rows:
            fo.write(json.dumps(normalize_crowd_row(r, cfg), ensure_ascii=False) + "\n")
    out_path = os.path.join(workdir, "out.jsonl")
    v9 = cfg.v9
    cmd = [py, "-m", "agentauditor",
           "--in_jsonl", in_path, "--out_jsonl", out_path,
           "--limit", "0", "--embedder", v9["embedder"], "--splitter", v9["splitter"],
           "--llm_type", "vllm", "--llm_name", llama,
           "--audit_max_tokens", str(v9["audit_max_tokens"]),
           "--audit_temperature", str(v9["audit_temperature"]),
           "--batch_audit_size", str(v9["batch_audit_size"]),
           "--overturn_policy", v9["overturn_policy"], "--tau_merge", str(v9["tau_merge"]),
           "--beam_mode", v9["beam_mode"], "--beam_finalizer", v9["beam_finalizer"],
           "--prompt_style", v9["prompt_style"]]
    if "beam_finalizer_max_tokens" in v9:
        cmd += ["--beam_finalizer_max_tokens", str(v9["beam_finalizer_max_tokens"])]
    if use_lora:
        ad = adapter if os.path.isabs(adapter) else os.path.join(ROOT, adapter)
        cmd += ["--lora_mode", "single", "--lora_path", ad]
    else:
        cmd += ["--lora_mode", "none"]
    cache_root = os.environ.get("VLLM_CACHE_ROOT",
                                os.path.join(tempfile.gettempdir(), "agentauditor_vllm", f"gpu{gpu}"))
    env = dict(os.environ, PYTHONPATH=SRC, VLLM_ENFORCE_EAGER="1",
               CUDA_VISIBLE_DEVICES=str(gpu), VLLM_CACHE_ROOT=cache_root)
    os.makedirs(cache_root, exist_ok=True)
    tag = "trained" if use_lora else "prompt"
    print(f"  [live] running core ({tag}) on {len(rows)} samples, GPU {gpu} ...", flush=True)
    r = subprocess.run(cmd, env=env, cwd=ROOT, capture_output=True, text=True)
    if r.returncode != 0:
        sys.stderr.write(r.stdout[-2000:] + "\n" + r.stderr[-2000:] + "\n")
        raise SystemExit(f"core ({tag}) failed (rc={r.returncode})")
    if not os.path.exists(out_path):                       # core appends a protocol tag
        cands = glob.glob(out_path[:-6] + ".*.jsonl")
        if not cands:
            sys.stderr.write(r.stdout[-2000:] + "\n")
            raise SystemExit(f"core ({tag}) produced no output near {out_path}")
        out_path = max(cands, key=os.path.getmtime)
    return load_preds(out_path)


def _net(used, a_ok, b_ok):
    rec = sum(1 for s in used if a_ok[s] and not b_ok[s])
    dmg = sum(1 for s in used if b_ok[s] and not a_ok[s])
    return rec, dmg, rec - dmg, mcnemar(rec, dmg)


def run(dataset, k, data, mode="cache", limit=0, gpu=0, llama=DEFAULT_LLAMA, python=DEFAULT_PY,
        adapter=None):
    cfg = get_dataset(dataset)
    gt_path = data[:-6] + ".gt.json" if data.endswith(".jsonl") else data + ".gt.json"
    if not os.path.exists(gt_path):
        raise SystemExit(f"missing gold sidecar: {gt_path}")
    meta = json.load(open(gt_path))
    crowd = {str(r["sample_idx"]): r for r in load_jsonl(data)}
    scorer = make_scorer(cfg.kind)

    ks = sorted({len(r["responses"]) for r in crowd.values()})
    print(f"dataset={dataset}  kind={cfg.kind}  N={len(crowd)}  K(observed)={ks}  K(requested)={k}")
    if ks != [k]:
        print(f"  [warn] observed K {ks} != requested --k {k} (continuing; --k is informational)")

    ids = [sid for sid in meta if sid in crowd]
    mv_ok = {sid: bool(meta[sid]["mv_correct"]) for sid in ids}

    if mode == "cache":
        if not all("prompt_correct" in meta[sid] and "trained_correct" in meta[sid] for sid in ids):
            raise SystemExit("cache mode needs prompt_correct/trained_correct in .gt.json "
                             "(build with agentauditor.eval.build_demo) — or use --mode live")
        prompt_ok = {sid: bool(meta[sid]["prompt_correct"]) for sid in ids}
        trained_ok = {sid: bool(meta[sid]["trained_correct"]) for sid in ids}
        used = ids
    else:
        adapter = adapter or resolve_adapter(dataset)
        if not adapter:
            raise SystemExit(
                "live mode needs a TRAINED adapter for the 'trained (ours)' pass, but none was "
                "given (adapters are not shipped in this release). Train one with scripts/train.sh, "
                "then pass --adapter <dir> (or set AGENTAUDITOR_ADAPTER_%s). Use --mode cache to see "
                "the reported ladder without a GPU." % dataset.upper())
        wd = os.path.join(ROOT, "out", "demo", dataset)   # scratch dir for live method outputs
        base_pred = run_core(data, cfg, False, llama, gpu, limit, os.path.join(wd, "prompt"), python)
        tr_pred = run_core(data, cfg, True, llama, gpu, limit, os.path.join(wd, "trained"), python,
                           adapter=adapter)
        used = [sid for sid in ids if sid in base_pred and sid in tr_pred]
        prompt_ok = {sid: scorer(base_pred[sid], meta[sid]) for sid in used}
        trained_ok = {sid: scorer(tr_pred[sid], meta[sid]) for sid in used}

    n = len(used)
    mv = sum(mv_ok[s] for s in used)
    pr = sum(prompt_ok[s] for s in used)
    tr = sum(trained_ok[s] for s in used)
    print(f"\n=== {dataset} — method ladder (n={n}, mode={mode}) ===")
    print(f"  {'MV (bar)':<17}: {mv/n:.4f}  ({mv}/{n})")
    print(f"  {'prompt (ours)':<17}: {pr/n:.4f}  ({pr}/{n})")
    print(f"  {'trained (ours)':<17}: {tr/n:.4f}  ({tr}/{n})   <-- the method")
    for lab, ok in [("prompt vs MV", prompt_ok), ("trained vs MV", trained_ok)]:
        rec, dmg, d, p = _net(used, ok, mv_ok)
        print(f"  {lab:<17}: rec={rec} dmg={dmg} net={d:+d}  McNemar p={p:.3g}")
    rec, dmg, d, p = _net(used, trained_ok, prompt_ok)
    print(f"  {'trained vs prompt':<17}: rec={rec} dmg={dmg} net={d:+d}  McNemar p={p:.3g}")
    print(f"\n  ladder: {'trained > prompt > MV' if (tr >= pr >= mv) else '(not monotone on this slice)'}")
    return dict(n=n, mv=mv / n, prompt=pr / n, trained=tr / n)


def main():
    ap = argparse.ArgumentParser(description="AgentAuditor 3-input demo runner")
    ap.add_argument("--dataset", required=True)
    ap.add_argument("--k", type=int, required=True, help="reasoning traces per sample")
    ap.add_argument("--data", required=True, help="crowd jsonl (sibling <stem>.gt.json required)")
    ap.add_argument("--mode", choices=["cache", "live"], default="cache")
    ap.add_argument("--limit", type=int, default=0, help="(live) cap #samples for a quick run")
    ap.add_argument("--gpu", type=int, default=0, help="(live) GPU id")
    ap.add_argument("--llama", default=DEFAULT_LLAMA,
                    help="(live) base model HF id or path (env AGENTAUDITOR_BASE_MODEL)")
    ap.add_argument("--python", default=DEFAULT_PY, help="(live) vLLM-env python interpreter")
    ap.add_argument("--adapter", default=None,
                    help="(live) trained LoRA fork-judge dir for the 'trained' pass "
                         "(not shipped; train via scripts/train.sh). Env: AGENTAUDITOR_ADAPTER_<DATASET>")
    a = ap.parse_args()
    run(a.dataset, a.k, a.data, a.mode, a.limit, a.gpu, a.llama, a.python, a.adapter)


if __name__ == "__main__":
    main()
