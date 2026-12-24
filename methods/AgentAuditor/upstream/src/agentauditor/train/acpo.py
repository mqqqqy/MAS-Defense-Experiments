"""Command-line driver for grouped-fork ACPO LoRA training."""
import argparse, json, os
from collections import defaultdict

import torch
from transformers import AutoTokenizer, AutoModelForCausalLM, TrainerCallback
from peft import LoraConfig
from trl import DPOConfig

from .trainer import GroupedForkACPOTrainer, tokenize_units
from .decision_eval import canonical_pick, branch_token_ids

# Base model can be overridden by the environment or --base_model.
LLAMA = os.environ.get("AGENTAUDITOR_BASE_MODEL", "meta-llama/Llama-3.1-8B-Instruct")
TARGET_MODULES = ["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"]
HERE = os.path.dirname(__file__)


def parse_branch(js):
    return json.loads(js)["winner_branch"]


def load_pair_units(path):
    """Original production pairs -> 1-pair fork units (weight 1.0)."""
    units = []
    for i, line in enumerate(open(path)):
        r = json.loads(line)
        units.append({
            "fork_id": r.get("fork_id", i), "K": r["K"], "meta": r.get("meta"),
            "pair_weight": 1.0, "n_pairs": 1,
            "pairs": [{"prompt": r["prompt"], "chosen": r["chosen"], "rejected": r["rejected"],
                       "chosen_branch": parse_branch(r["chosen"]),
                       "rejected_branch": parse_branch(r["rejected"])}],
        })
    return units


def load_fork_units(path):
    return [json.loads(l) for l in open(path)]


def build_perm_val_benchmark(val_units_path, cap=None):
    """Dedupe val-unit pairs by (fork_id, rotation) -> one canonical-eval item per permuted
    prompt: {prompt, K, gt_branch(=slot in this rotation), rotation, identity(rot==0)}."""
    seen, bench = set(), []
    for u in load_fork_units(val_units_path):
        for p in u["pairs"]:
            key = (u["fork_id"], p["rotation"])
            if key in seen:
                continue
            seen.add(key)
            bench.append({"prompt": p["prompt"], "K": u["K"],
                          "gt_branch": p["chosen_branch"], "rotation": p["rotation"],
                          "identity": p["rotation"] == 0, "fork_id": u["fork_id"]})
    bench.sort(key=lambda x: (x["fork_id"], x["rotation"]))
    if cap:
        # deterministic subsample by fork_id, keeping all rotations of a fork together
        keep = sorted({b["fork_id"] for b in bench})[:cap]
        keep = set(keep)
        bench = [b for b in bench if b["fork_id"] in keep]
    return bench


# Evaluation
@torch.no_grad()
def evaluate_canonical(model, tok, bench, device):
    model.eval()
    rows = [canonical_pick(model, tok, b["prompt"], b["K"], b["gt_branch"], device) | {
        "gt_slot": b["gt_branch"], "identity": b["identity"], "fork_id": b["fork_id"]}
        for b in bench]
    n = len(rows)
    acc = sum(r["restricted_correct"] for r in rows) / n
    fv_acc = sum(r["fullvocab_correct"] for r in rows) / n
    # per-GT-slot accuracy + margin (macro-ID metrics: perm balance => each slot ~equal count)
    by_slot_acc, by_slot_margin = defaultdict(list), defaultdict(list)
    for r in rows:
        by_slot_acc[r["gt_slot"]].append(r["restricted_correct"])
        by_slot_margin[r["gt_slot"]].append(r["restricted_margin"])
    slot_acc = {s: sum(v) / len(v) for s, v in sorted(by_slot_acc.items())}
    slot_margin = {s: sum(v) / len(v) for s, v in sorted(by_slot_margin.items())}
    macro_id_acc = sum(slot_acc.values()) / len(slot_acc)
    id_gap = max(slot_acc.values()) - min(slot_acc.values())
    ident = [r["restricted_correct"] for r in rows if r["identity"]]
    perm = [r["restricted_correct"] for r in rows if not r["identity"]]
    ident_acc = sum(ident) / len(ident) if ident else 0.0
    perm_acc = sum(perm) / len(perm) if perm else 0.0
    # non-GT token prior width: mean spread of the non-GT branch logits
    spread = sum(max(r["branch_logits"]) - min(r["branch_logits"]) for r in rows) / n
    return {
        "n": n, "restricted_acc": round(acc, 4), "fullvocab_acc": round(fv_acc, 4),
        "macro_id_acc": round(macro_id_acc, 4), "id_gap": round(id_gap, 4),
        "slot_acc": {int(s): round(v, 4) for s, v in slot_acc.items()},
        "slot_margin": {int(s): round(v, 4) for s, v in slot_margin.items()},
        "identity_acc": round(ident_acc, 4), "perm_acc": round(perm_acc, 4),
        "perm_robust_gain": round(perm_acc - ident_acc, 4),
        "branch_logit_spread": round(spread, 4),
    }


class CanonicalEvalCallback(TrainerCallback):
    def __init__(self, trainer, tok, bench, out_dir, eval_steps):
        self.trainer, self.tok, self.bench = trainer, tok, bench
        self.out_dir, self.eval_steps = out_dir, eval_steps
        self.curve = []
        self.curve_path = os.path.join(out_dir, "curve.json")

    def _run(self, state, tag):
        was_training = self.trainer.model.training
        m = self.trainer.model
        dev = self.trainer.accelerator.device
        rec = {"step": int(state.global_step), "epoch": round(float(state.epoch or 0), 3),
               "tag": tag, **evaluate_canonical(m, self.tok, self.bench, dev)}
        self.curve.append(rec)
        with open(self.curve_path, "w") as f:
            json.dump(self.curve, f, indent=2)
        print(f"[canonical-eval step={rec['step']} ep={rec['epoch']}] "
              f"acc={rec['restricted_acc']} macroID={rec['macro_id_acc']} "
              f"idgap={rec['id_gap']} slotacc={rec['slot_acc']} "
              f"ident={rec['identity_acc']} perm={rec['perm_acc']}", flush=True)
        if was_training:
            self.trainer.model.train()

    def on_train_begin(self, args, state, control, **kw):
        self._run(state, "begin")

    def on_step_end(self, args, state, control, **kw):
        if state.global_step > 0 and state.global_step % self.eval_steps == 0:
            self._run(state, "step")

    def on_train_end(self, args, state, control, **kw):
        self._run(state, "end")


# CLI
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", required=True, choices=["A", "B", "C"])
    ap.add_argument("--base_model", default=LLAMA,
                    help="base LLM HF id or local path (env AGENTAUDITOR_BASE_MODEL)")
    ap.add_argument("--data_dir", default=HERE)
    ap.add_argument("--out", required=True, help="output dir (relative paths resolve against cwd)")
    ap.add_argument("--lr", type=float, default=5e-5)
    ap.add_argument("--epochs", type=float, default=3.0)
    ap.add_argument("--per_device_bs", type=int, default=2, help="forks per device microbatch")
    ap.add_argument("--grad_accum", type=int, default=8, help="=> effective 16 forks/step")
    ap.add_argument("--beta", type=float, default=0.1)
    ap.add_argument("--max_length", type=int, default=2048)
    ap.add_argument("--eval_steps", type=int, default=50)
    ap.add_argument("--eval_cap_forks", type=int, default=200)
    ap.add_argument("--warmup_ratio", type=float, default=0.03)
    ap.add_argument("--max_steps", type=int, default=-1, help="smoke cap; -1 = full epochs")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--resume", default=None)
    args = ap.parse_args()

    out_dir = args.out              # relative paths resolve against cwd (repo root), e.g. runs/fork_judge_*
    os.makedirs(out_dir, exist_ok=True)
    assert not any(f.startswith("adapter_model") for f in os.listdir(out_dir)) or args.resume, \
        f"{out_dir} already has an adapter — refusing to overwrite (use a fresh dir)"

    d = args.data_dir
    if args.run == "A":
        train_units = load_pair_units(os.path.join(d, "pairs.jsonl"))
        val_bench_src = os.path.join(d, "val_units.jsonl")
    elif args.run == "B":
        train_units = load_fork_units(os.path.join(d, "train_units.jsonl"))
        val_bench_src = os.path.join(d, "val_units.jsonl")
    else:  # C
        train_units = load_fork_units(os.path.join(d, "train_units_singlebos.jsonl"))
        val_bench_src = os.path.join(d, "val_units_singlebos.jsonl")

    bench = build_perm_val_benchmark(val_bench_src, cap=args.eval_cap_forks)
    npairs = sum(u["n_pairs"] for u in train_units)
    print(f"RUN {args.run}: {len(train_units)} train forks / {npairs} pairs; "
          f"val benchmark = {len(bench)} permuted prompts", flush=True)

    tok = AutoTokenizer.from_pretrained(args.base_model)
    if tok.pad_token is None:
        tok.pad_token = tok.eos_token
    branch_token_ids(tok, 3)  # assert branch digits are single tokens 15/16/17

    train_tok = tokenize_units(train_units, tok)

    model = AutoModelForCausalLM.from_pretrained(args.base_model, torch_dtype=torch.bfloat16,
                                                 attn_implementation="eager")
    model.config.use_cache = False

    peft = LoraConfig(r=16, lora_alpha=32, lora_dropout=0.05, bias="none",
                      task_type="CAUSAL_LM", target_modules=TARGET_MODULES)

    cfg = DPOConfig(
        output_dir=out_dir, beta=args.beta, learning_rate=args.lr,
        num_train_epochs=args.epochs, max_steps=args.max_steps,
        per_device_train_batch_size=args.per_device_bs,
        gradient_accumulation_steps=args.grad_accum, max_length=args.max_length,
        warmup_ratio=args.warmup_ratio, lr_scheduler_type="cosine",
        logging_steps=10, save_strategy="epoch", save_total_limit=None,
        bf16=True, report_to=[], remove_unused_columns=False,
        gradient_checkpointing=True, gradient_checkpointing_kwargs={"use_reentrant": False},
        seed=args.seed, dataloader_num_workers=0,
    )

    trainer = GroupedForkACPOTrainer(
        model=model, ref_model=None, args=cfg, train_dataset=train_tok,
        processing_class=tok, peft_config=peft, fork_weighted=True)

    trainer.add_callback(CanonicalEvalCallback(trainer, tok, bench, out_dir, args.eval_steps))

    trainer.train(resume_from_checkpoint=args.resume)
    trainer.save_model(out_dir)
    tok.save_pretrained(out_dir)
    with open(os.path.join(out_dir, "run_config.json"), "w") as f:
        json.dump({**vars(args), "n_train_forks": len(train_units), "n_train_pairs": npairs,
                   "target_modules": TARGET_MODULES}, f, indent=2)
    print(f"DONE RUN {args.run} -> {out_dir}", flush=True)


if __name__ == "__main__":
    main()
