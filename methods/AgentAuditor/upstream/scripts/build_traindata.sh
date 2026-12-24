#!/bin/bash
# Representative TRAIN-DATA build — turn a train-split crowd cache into grouped-fork ACPO units
# for the fork-judge, for any dataset.
#
# Pipeline (one construction for every domain):
#   1) build_fork_pairs.py     keep ONLY answer-divergent forks where GT is a branch;
#                              chosen = GT branch, rejected = hardest wrong branch.
#   2) damage-guard downsample cap MV-already-correct forks to DMG_RATIO x recover forks.
#   3) build_balanced_units.py cyclic-rotation balance + exhaustive all-negative units,
#                              fork-grouped train/val split -> {train,val}_units.jsonl
#
# Dataset config (kind -> QA alias-EM labeling vs MC/math) comes from adapters.py. Worked
# example below is QA (the headline result); GEN/OUTDIR are overridable for other crowds.
#
#   DATASET=musique USECTX=1 bash scripts/build_traindata.sh
#   DATASET=triviaqa USECTX=0 bash scripts/build_traindata.sh
set -eu
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
export PYTHONPATH="$ROOT/src:$ROOT"
PY="${PY:-python}"                                                   # vLLM env python
LLAMA="${LLAMA:-${AGENTAUDITOR_BASE_MODEL:-meta-llama/Llama-3.1-8B-Instruct}}"  # tokenizer for pair build

DATASET="${DATASET:-musique}"
USECTX="${USECTX:-1}"; CTAG=""; [ "$USECTX" = "1" ] && CTAG="_ctx"
DMG_RATIO="${DMG_RATIO:-1.5}"

# scorer kind for this dataset (qa -> alias-EM fork labeling); single source of truth
KIND=$("$PY" -c "import sys;sys.path.insert(0,'src');from agentauditor.data.adapters import get_dataset;print(get_dataset('$DATASET').kind)")

GEN="${GEN:-crowd_cache/${DATASET}_aux${CTAG}_diverse}"            # train-split crowd (aux) — you generate it; not bundled
OUTDIR="${OUTDIR:-train_data/fork_units/${DATASET}${CTAG}}"
PAIRS="train_data/${DATASET}_aux${CTAG}_pairs.jsonl"
POOL="train_data/${DATASET}_aux${CTAG}_pool_tagged.jsonl"
mkdir -p train_data "$OUTDIR"
[ -f "${GEN}.jsonl" ] || { echo "MISSING ${GEN}.jsonl (generate the train-split crowd first)"; exit 1; }
echo "build-traindata: dataset=$DATASET kind=$KIND gen=$GEN -> $OUTDIR (dmg_ratio=$DMG_RATIO)"

# 1) answer-divergent forks -> ACPO pairs (QA: alias-EM GT-labeling; else exact-match)
QA_FLAGS=""; [ "$KIND" = "qa" ] && QA_FLAGS="--qa --gt_json ${GEN}.gt.json --allow_multi_gt"
$PY -m agentauditor.dataprep.build_fork_pairs \
  --in_jsonl "${GEN}.jsonl" $QA_FLAGS \
  --tau_merge 0.90 --shuffle_branches --tokenizer "$LLAMA" \
  --out_jsonl "$PAIRS"

# 2) tag dataset + damage-guard downsample (keep ALL recover forks)
DMG_RATIO=$DMG_RATIO DSET=$DATASET $PY - "$PAIRS" "$POOL" <<'PY'
import sys, json, os, random
inp, out = sys.argv[1], sys.argv[2]
ratio = float(os.environ["DMG_RATIO"]); dset = os.environ["DSET"]
rec, dmg = [], []
for l in open(inp):
    r = json.loads(l); r["meta"]["dataset"] = dset
    (dmg if r["meta"].get("mv_correct") else rec).append(r)
random.Random(0).shuffle(dmg)
keep = rec + dmg[: int(len(rec) * ratio)]
random.Random(1).shuffle(keep)
with open(out, "w") as fo:
    for r in keep:
        fo.write(json.dumps(r, ensure_ascii=False) + "\n")
print(f"tagged {len(keep)} forks (recover={len(rec)} damage_kept={min(len(dmg),int(len(rec)*ratio))}/{len(dmg)})")
PY

# 3) permutation-balanced + all-negative fork-grouped units, group-level train/val split
$PY -m agentauditor.dataprep.build_balanced_units --in_jsonl "$POOL" --out_dir "$OUTDIR"
wc -l "$OUTDIR"/train_units.jsonl "$OUTDIR"/val_units.jsonl 2>/dev/null
echo "TRAINDATA DONE -> $OUTDIR"
