#!/bin/bash
# PROMPT-ONLY inference — run the fork-judge with the BASE model, NO LoRA (untrained judge).
#
# Dataset-agnostic: DATASET in {musique, triviaqa, mmlu, gsm8k, math500}. The per-dataset
# method flags (prompt style / splitter / audit budget / QA answer-normalization) come from
# src/agentauditor/data/adapters.py — this script only picks the dataset + crowd file + model.
#
# Config (env-overridable; nothing repo-specific hardcoded):
#   PY     python of the vLLM env               (default: python on PATH)
#   MODEL  base LLM HF id or local path         (default: meta-llama/Llama-3.1-8B-Instruct)
#
#   DATASET=musique bash scripts/run.sh
#   MODEL=/path/to/llama PY=/path/to/vllm-venv/bin/python DATASET=gsm8k bash scripts/run.sh
set -eu
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
export PYTHONPATH="$ROOT/src:$ROOT"
PY="${PY:-python}"                                                   # vLLM env python
MODEL="${MODEL:-${AGENTAUDITOR_BASE_MODEL:-meta-llama/Llama-3.1-8B-Instruct}}"
DATASET="${DATASET:-musique}"
IN="${IN:-data/${DATASET}_demo_data.jsonl}"
OUT="${OUT:-out/${DATASET}_prompt.jsonl}"
GPU="${GPU:-0}"
mkdir -p "$(dirname "$OUT")"

# normalize crowd rows + emit the exact per-dataset method flags (single source of truth)
NORM="$(dirname "$OUT")/.$(basename "$OUT" .jsonl).in.jsonl"
FLAGS=$("$PY" - "$DATASET" "$IN" "$NORM" <<'PY'
import sys, json
sys.path.insert(0, "src")
from agentauditor.data.adapters import get_dataset, normalize_crowd_row
dataset, src, dst = sys.argv[1], sys.argv[2], sys.argv[3]
cfg = get_dataset(dataset); v = cfg.v9
with open(dst, "w") as fo:
    for l in open(src):
        l = l.strip()
        if l:
            fo.write(json.dumps(normalize_crowd_row(json.loads(l), cfg), ensure_ascii=False) + "\n")
a = ["--embedder", v["embedder"], "--splitter", v["splitter"],
     "--audit_max_tokens", str(v["audit_max_tokens"]), "--audit_temperature", str(v["audit_temperature"]),
     "--batch_audit_size", str(v["batch_audit_size"]), "--overturn_policy", v["overturn_policy"],
     "--tau_merge", str(v["tau_merge"]), "--beam_mode", v["beam_mode"],
     "--beam_finalizer", v["beam_finalizer"], "--prompt_style", v["prompt_style"]]
if "beam_finalizer_max_tokens" in v:
    a += ["--beam_finalizer_max_tokens", str(v["beam_finalizer_max_tokens"])]
print(" ".join(a))
PY
)
echo "infer(prompt): dataset=$DATASET model=$MODEL in=$IN gpu=$GPU"
CUDA_VISIBLE_DEVICES=$GPU VLLM_ENFORCE_EAGER=1 "$PY" -m agentauditor \
  --in_jsonl "$NORM" --out_jsonl "$OUT" --limit 0 \
  --llm_type vllm --llm_name "$MODEL" --lora_mode none $FLAGS

# core writes <stem>.base.jsonl for the no-LoRA pass -> normalize back to $OUT
PRODUCED="$(dirname "$OUT")/$(basename "$OUT" .jsonl).base.jsonl"
[ -f "$PRODUCED" ] && mv -f "$PRODUCED" "$OUT"
rm -f "$NORM"
echo "infer(prompt) DONE -> $OUT"
