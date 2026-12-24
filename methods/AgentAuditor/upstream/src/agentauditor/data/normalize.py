#!/usr/bin/env python3
"""SQuAD-style QA normalization and alias-aware EM/F1 metrics."""
import re
import string
from collections import Counter

_ARTICLES = re.compile(r"\b(a|an|the)\b", re.UNICODE)
_PUNCT_TABLE = str.maketrans("", "", string.punctuation)
_WS = re.compile(r"\s+")


def normalize_answer(s):
    """Canonical SQuAD normalization: lower, no punct, no articles, single-spaced."""
    if s is None:
        return ""
    s = str(s).lower()
    s = s.translate(_PUNCT_TABLE)
    s = _ARTICLES.sub(" ", s)
    s = _WS.sub(" ", s).strip()
    return s


def _gold_set(gold, aliases=None):
    golds = []
    if isinstance(gold, (list, tuple)):
        golds.extend(gold)
    elif gold is not None:
        golds.append(gold)
    if aliases:
        golds.extend(aliases)
    norm = {normalize_answer(g) for g in golds}
    norm.discard("")
    return norm


def em(pred, gold, aliases=None):
    """1.0 if normalized pred exactly matches any normalized gold/alias, else 0.0."""
    p = normalize_answer(pred)
    if not p:
        return 0.0
    return 1.0 if p in _gold_set(gold, aliases) else 0.0


def _f1_single(pred_norm, gold_norm):
    pred_toks = pred_norm.split()
    gold_toks = gold_norm.split()
    if not pred_toks or not gold_toks:
        # If either is empty, F1 is 1 only if both empty (SQuAD convention).
        return float(pred_toks == gold_toks)
    common = Counter(pred_toks) & Counter(gold_toks)
    num_same = sum(common.values())
    if num_same == 0:
        return 0.0
    precision = num_same / len(pred_toks)
    recall = num_same / len(gold_toks)
    return 2 * precision * recall / (precision + recall)


def f1(pred, gold, aliases=None):
    """Max token-level F1 of pred over the gold∪alias set (SQuAD convention)."""
    p = normalize_answer(pred)
    gs = _gold_set(gold, aliases)
    if not gs:
        return 0.0
    return max(_f1_single(p, g) for g in gs)


def norm_key(s):
    """Grouping key for MV / trie tally: the normalized string (empty -> None)."""
    n = normalize_answer(s)
    return n if n else None


if __name__ == "__main__":
    # Self-tests on known pairs.
    cases = [
        ("The White House", "white house", None, 1.0),
        ("Ross Bagdasarian Sr.", "Ross Bagdasarian", ["David Seville", "Ross Bagdasarian Sr"], 1.0),
        ("Barack Obama", "Obama", ["Barack Obama", "Barack Hussein Obama"], 1.0),
        ("42", "forty two", None, 0.0),
        ("Paris, France", "Paris", ["Paris, France"], 1.0),
    ]
    for pred, gold, al, want in cases:
        got = em(pred, gold, al)
        flag = "OK" if got == want else "XX"
        print(f"{flag} em({pred!r},{gold!r},{al}) = {got} (want {want})  f1={f1(pred,gold,al):.2f}")
    # F1 partial-credit sanity
    print("f1('barack hussein obama','Barack Obama')=", round(f1("barack hussein obama", "Barack Obama"), 3))
    print("normalize('The, a THE  cat.')=", repr(normalize_answer("The, a THE  cat.")))
