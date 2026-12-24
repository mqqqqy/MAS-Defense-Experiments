#!/bin/bash
# Representative TRAINING — grouped-fork ACPO LoRA fork-judge (RUN B: balanced + all-negative)
# for any dataset. Needs prebuilt ACPO units (run scripts/build_traindata.sh first).
#
# Uses the training venv (TRL 1.9.2) via accelerate on NPROC GPUs. LoRA r16/alpha32,
# beta 0.1, lr 5e-5, 3 epochs, effective batch 16 logical forks (== the reported recipe).
#
#   DATASET=musique USECTX=1 bash scripts/train.sh
#   DATASET=triviaqa USECTX=0 NPROC=8 bash scripts/train.sh
#   DATA=train_data/fork_units/mmlu OUT=runs/fork_judge_mmlu bash scripts/train.sh
set -eu
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
PYTRAIN="${PYTRAIN:-python}"        # TRL 1.9.2 env python (override: PYTRAIN=/path/to/.venv_train/bin/python)
# base model comes from env AGENTAUDITOR_BASE_MODEL (default meta-llama/Llama-3.1-8B-Instruct),
# inherited by the training subprocess; or pass --base_model through EXTRA below.

DATASET="${DATASET:-musique}"
USECTX="${USECTX:-1}"; CTAG=""; [ "$USECTX" = "1" ] && CTAG="_ctx"
DATA="${DATA:-train_data/fork_units/${DATASET}${CTAG}}"
OUT="${OUT:-runs/fork_judge_${DATASET}${CTAG}}"
NPROC="${NPROC:-8}"; MAXLEN="${MAXLEN:-3072}"; LR="${LR:-5e-5}"; EP="${EP:-3}"; GA="${GA:-3}"
LOG="runs/logs/$(basename "$OUT").log"; mkdir -p runs/logs

[ -f "$DATA/train_units.jsonl" ] || { echo "MISSING $DATA/train_units.jsonl (run scripts/build_traindata.sh first)"; exit 1; }
echo "train: dataset=$DATASET data=$DATA nproc=$NPROC lr=$LR ep=$EP -> $OUT"

export PYTHONPATH="$ROOT/src:$ROOT"
export CUDA_VISIBLE_DEVICES="$(seq -s, 0 $((NPROC-1)))"
export TOKENIZERS_PARALLELISM=false PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True
export TRITON_CACHE_DIR="/tmp/triton_${DATASET}" TORCHINDUCTOR_CACHE_DIR="/tmp/inductor_${DATASET}"

"$PYTRAIN" -m accelerate.commands.launch --num_processes "$NPROC" \
  -m agentauditor.train \
  --run B --data_dir "$DATA" --out "$OUT" \
  --lr "$LR" --epochs "$EP" --per_device_bs 1 --grad_accum "$GA" \
  --beta 0.1 --max_length "$MAXLEN" --eval_steps 50 2>&1 | tee "$LOG"
echo "TRAIN DONE -> $OUT"
ls -la "$OUT"/adapter_model.safetensors 2>/dev/null
