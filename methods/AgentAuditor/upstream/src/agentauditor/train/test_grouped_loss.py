"""Tests for the fork-balanced ACPO loss."""
import os
os.environ.setdefault("CUDA_VISIBLE_DEVICES", "")  # force CPU
import torch
from transformers import AutoTokenizer, LlamaConfig, LlamaForCausalLM
from peft import LoraConfig
from trl import DPOConfig, DPOTrainer
from datasets import Dataset

from agentauditor.train.trainer import GroupedForkACPOTrainer, GroupedForkCollator, tokenize_units

LLAMA = os.environ.get("AGENTAUDITOR_BASE_MODEL", "meta-llama/Llama-3.1-8B-Instruct")
TOL = 1e-4


def decision(b):
    import json
    return json.dumps({"winner_branch": b, "confidence": 0.9, "fatal": False, "reasons": []})


def make_pair(prompt, g, j):
    return {"prompt": prompt, "chosen": decision(g), "rejected": decision(j),
            "chosen_branch": g, "rejected_branch": j}


def build_model_tok():
    torch.manual_seed(0)
    tok = AutoTokenizer.from_pretrained(LLAMA)
    if tok.pad_token is None:
        tok.pad_token = tok.eos_token
    cfg = LlamaConfig(vocab_size=len(tok), hidden_size=64, intermediate_size=128,
                      num_hidden_layers=2, num_attention_heads=4, num_key_value_heads=4,
                      max_position_embeddings=4096, bos_token_id=tok.bos_token_id,
                      eos_token_id=tok.eos_token_id, pad_token_id=tok.pad_token_id)
    model = LlamaForCausalLM(cfg).to(torch.float32)
    model.config.use_cache = False
    return model, tok


def make_trainers(model, tok):
    peft = LoraConfig(r=8, lora_alpha=16, lora_dropout=0.0, bias="none",
                      task_type="CAUSAL_LM", target_modules=["q_proj", "v_proj"])
    common = dict(output_dir="/tmp/grouped_loss_test", beta=0.1, per_device_train_batch_size=1,
                  gradient_accumulation_steps=1, max_length=2048, bf16=False, fp16=False,
                  report_to=[], remove_unused_columns=False, gradient_checkpointing=False,
                  use_cpu=True, seed=0)
    dummy = Dataset.from_list([{"prompt": "hi", "chosen": decision(0), "rejected": decision(1)}
                              for _ in range(2)])
    stock = DPOTrainer(model=model, ref_model=None, args=DPOConfig(**common),
                       train_dataset=dummy, processing_class=tok, peft_config=peft)
    # reuse the SAME peft-wrapped model for the grouped trainer so losses are comparable
    grouped = GroupedForkACPOTrainer(model=stock.model, ref_model=None, args=DPOConfig(**common),
                                    train_dataset=[{"pairs": [make_pair("hi", 0, 1)],
                                                    "pair_weight": 1.0, "fork_id": 0, "K": 2}],
                                    processing_class=tok)
    return stock, grouped, tok


@torch.no_grad()
def stock_pair_loss(stock, tok, pair):
    """Stock TRL per-pair DPO loss (batch of 1) via the real DPOTrainer._compute_loss."""
    coll = stock.data_collator
    tu = tokenize_units([{"pairs": [pair], "pair_weight": 1.0}], tok)[0]["pairs_tok"][0]
    batch = coll([tu])
    batch = {k: (v.to(stock.accelerator.device) if torch.is_tensor(v) else v) for k, v in batch.items()}
    return stock._compute_loss(stock.model, batch, return_outputs=False).item()


@torch.no_grad()
def grouped_loss(grouped, tok, units, fork_weighted=True):
    tus = tokenize_units(units, tok)
    coll = GroupedForkCollator(pad_token_id=tok.pad_token_id, max_length=2048)
    batch = coll(tus)
    batch = {k: (v.to(grouped.accelerator.device) if torch.is_tensor(v) else v) for k, v in batch.items()}
    grouped._fork_weighted = fork_weighted
    return grouped._compute_loss(grouped.model, batch, return_outputs=False).item()


def main():
    model, tok = build_model_tok()
    stock, grouped, tok = make_trainers(model, tok)
    stock.model.eval(); grouped.model.eval()

    P = "You are judging branches.\nBranch text here.\n"
    pairs = [make_pair(P + f"variant {i}", i % 2, (i + 1) % 2) for i in range(6)]
    results = {}

    # ---- Test D: single-pair grouped == stock (pair-level DPO identical) ----
    dmax = 0.0
    for p in pairs[:4]:
        s = stock_pair_loss(stock, tok, p)
        g = grouped_loss(grouped, tok, [{"pairs": [p], "pair_weight": 1.0}], fork_weighted=True)
        gw = grouped_loss(grouped, tok, [{"pairs": [p], "pair_weight": 1.0}], fork_weighted=False)
        dmax = max(dmax, abs(s - g), abs(s - gw))
    results["D_single_pair_matches_stock"] = {"max_abs_diff": dmax, "pass": dmax < TOL}

    # ---- Test C: 1-pair-per-fork grouped(weighted) == stock mean over the pairs ----
    units_1pp = [{"pairs": [p], "pair_weight": 1.0} for p in pairs[:4]]
    g_batch = grouped_loss(grouped, tok, units_1pp, fork_weighted=True)
    stock_losses = [stock_pair_loss(stock, tok, p) for p in pairs[:4]]
    stock_mean = sum(stock_losses) / len(stock_losses)
    results["C_1pair_reduces_to_mean"] = {"grouped": g_batch, "stock_mean": stock_mean,
                                          "pass": abs(g_batch - stock_mean) < TOL}

    # ---- Test B: K2 fork + K3 fork contribute EQUAL weight ----
    k2 = {"pairs": pairs[0:2], "pair_weight": 1.0 / 2}      # 2 pairs, w=1/2
    k3 = {"pairs": pairs[0:6], "pair_weight": 1.0 / 6}      # 6 pairs, w=1/6 (reuse pair texts)
    g_mix = grouped_loss(grouped, tok, [k2, k3], fork_weighted=True)
    L = {i: stock_pair_loss(stock, tok, pairs[i]) for i in range(6)}
    L_k2 = (L[0] + L[1]) / 2
    L_k3 = sum(L[i] for i in range(6)) / 6
    manual = (L_k2 + L_k3) / 2                               # equal top-level fork weight
    results["B_equal_fork_weight"] = {"grouped": g_mix, "manual_equal_weight": manual,
                                      "L_k2_fork": L_k2, "L_k3_fork": L_k3,
                                      "pass": abs(g_mix - manual) < TOL}

    # ---- Test A: duplicating a fork's pairs 2x/6x leaves the fork loss unchanged ----
    orig = {"pairs": pairs[0:2], "pair_weight": 1.0 / 2}
    dup2 = {"pairs": pairs[0:2] * 2, "pair_weight": 1.0 / 4}
    dup6 = {"pairs": pairs[0:2] * 6, "pair_weight": 1.0 / 12}
    g_o = grouped_loss(grouped, tok, [orig], fork_weighted=True)
    g_2 = grouped_loss(grouped, tok, [dup2], fork_weighted=True)
    g_6 = grouped_loss(grouped, tok, [dup6], fork_weighted=True)
    results["A_dup_invariant"] = {"orig": g_o, "dup2": g_2, "dup6": g_6,
                                  "pass": abs(g_o - g_2) < TOL and abs(g_o - g_6) < TOL}

    import json
    print(json.dumps(results, indent=2))
    allpass = all(v["pass"] for v in results.values())
    with open("/tmp/test_grouped_loss_result.json", "w") as f:
        json.dump({"all_pass": allpass, "results": results}, f, indent=2)
    print("\nALL PASS ✅" if allpass else "\nFAILED ❌")
    raise SystemExit(0 if allpass else 1)


if __name__ == "__main__":
    main()
