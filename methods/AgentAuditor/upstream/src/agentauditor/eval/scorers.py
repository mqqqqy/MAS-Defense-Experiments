"""Per-kind answer scorers, keyed by dataset kind.

- qa   : alias-aware SQuAD-EM (via data.normalize.em)
- math : numeric normalization equality
- mmlu : first-letter A-D match
"""
from ..data.normalize import em as qa_em


def num_norm(s):
    """Numeric answer normalization for math (GSM8K / MATH)."""
    if s is None:
        return None
    s = str(s).strip().replace("$", "").replace(",", "").replace(" ", "").rstrip(".")
    try:
        f = float(s)
        return str(int(f)) if f == int(f) else str(f)
    except Exception:
        return s.lower()


def _score_qa(pred, meta):
    return bool(pred is not None and qa_em(pred, meta["gt"], meta.get("aliases") or []) == 1.0)


def _score_math(pred, meta):
    return bool(pred is not None and num_norm(pred) == num_norm(meta["gt"]))


def _score_mmlu(pred, meta):
    if pred is None:
        return False
    return str(pred).strip().upper()[:1] == str(meta["gt"]).strip().upper()[:1]


_SCORERS = {"qa": _score_qa, "math": _score_math, "mmlu": _score_mmlu}


def make_scorer(kind: str):
    """Return a scorer(pred, meta)->bool for the given dataset kind."""
    if kind not in _SCORERS:
        raise KeyError(f"no scorer for kind {kind!r}; known: {sorted(_SCORERS)}")
    return _SCORERS[kind]
