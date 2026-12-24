"""Per-dataset method settings and crowd-row normalization."""
from dataclasses import dataclass, field
from typing import Dict, List, Optional


@dataclass(frozen=True)
class DatasetConfig:
    name: str
    kind: str                     # "qa" | "math" | "mmlu"
    v9: Dict                      # auditor CLI settings
    # Optional default, overridable via AGENTAUDITOR_ADAPTER_<DATASET>.
    adapter: Optional[str] = None
    # QA grouping and scoring use the same normalized answer.
    norm_parsed_from: Optional[str] = "parsed_norm"

    def wants_parsed_norm(self) -> bool:
        return self.kind == "qa" and bool(self.norm_parsed_from)


# QA fork-judge (free-form): rule split + hashing merge + greedy adjudication + LLM
# fork-judge pick, guarded overturn, qa prompt. math/mmlu differ only in prompt_style
# and audit-token budget.
_QA_V9 = dict(prompt_style="qa", embedder="hash", splitter="v1", beam_mode="off",
              beam_finalizer="forkjudge", audit_max_tokens=1024, tau_merge=0.9,
              overturn_policy="guarded", audit_temperature=0.0, batch_audit_size=32)
_MATH_V9 = dict(prompt_style="rubric", embedder="hash", splitter="v1", beam_mode="off",
                beam_finalizer="forkjudge", audit_max_tokens=256, tau_merge=0.9,
                overturn_policy="guarded", audit_temperature=0.0, batch_audit_size=32)
_MMLU_V9 = dict(prompt_style="rubric", embedder="hash", splitter="v1", beam_mode="off",
                beam_finalizer="forkjudge", audit_max_tokens=1024, beam_finalizer_max_tokens=1024,
                tau_merge=0.9, overturn_policy="guarded", audit_temperature=0.0, batch_audit_size=32)

DATASETS: Dict[str, DatasetConfig] = {
    "musique":  DatasetConfig("musique",  "qa",   dict(_QA_V9)),
    "triviaqa": DatasetConfig("triviaqa", "qa",   dict(_QA_V9)),
    "mmlu":     DatasetConfig("mmlu",     "mmlu", dict(_MMLU_V9)),
    "gsm8k":    DatasetConfig("gsm8k",    "math", dict(_MATH_V9)),
    "math500":  DatasetConfig("math500",  "math", dict(_MATH_V9)),
    # AMC (competition math): GSM8K-style numeric #### answers, same math scorer + fork-judge.
    "amc":      DatasetConfig("amc",      "math", dict(_MATH_V9)),
}


def get_dataset(name: str) -> DatasetConfig:
    if name not in DATASETS:
        raise KeyError(f"unknown dataset {name!r}; known: {sorted(DATASETS)}")
    return DATASETS[name]


def resolve_adapter(name: str) -> Optional[str]:
    """Trained-adapter path for a dataset: the config's `adapter` (None by default —
    adapters are not shipped) unless overridden by env AGENTAUDITOR_ADAPTER_<DATASET>."""
    import os
    return os.environ.get(f"AGENTAUDITOR_ADAPTER_{name.upper()}") or get_dataset(name).adapter


def normalize_crowd_row(row: dict, cfg: DatasetConfig) -> dict:
    """Return a copy of a crowd row with the auditor-facing normalization applied.

    For QA, the auditor's answer grouping must use the SAME normalization as MV and
    scoring, so we copy each response's `parsed_norm` into `parsed` and `ans`.
    Other kinds pass through unchanged.
    """
    if not cfg.wants_parsed_norm():
        return row
    out = dict(row)
    resp = []
    for x in row.get("responses", []):
        x = dict(x)
        k = x.get(cfg.norm_parsed_from)
        x["parsed"] = k
        x["ans"] = k
        resp.append(x)
    out["responses"] = resp
    return out
