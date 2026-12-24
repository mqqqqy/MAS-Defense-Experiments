"""Majority-prior and lightweight text-signal helpers (rule-based, no LLM)."""
from __future__ import annotations

import re
from collections import Counter
from typing import List, Optional, Tuple


def majority_prior(counter: Counter) -> Tuple[Optional[str], int, Optional[str], int, int]:
    """
    Returns: (maj_val, maj_cnt, second_val, second_cnt, total_valid)
    If no valid values -> all None/0
    """
    if not counter:
        return None, 0, None, 0, 0
    items = counter.most_common()
    maj_val, maj_cnt = items[0]
    if len(items) >= 2:
        second_val, second_cnt = items[1]
    else:
        second_val, second_cnt = None, 0
    total = sum(counter.values())
    return maj_val, maj_cnt, second_val, second_cnt, total

def has_strict_majority(
    counter: Counter,
    majority_min_count: int = 2,
    majority_ratio_thresh: float = 0.0,   # 0.0 => no ratio constraint
) -> bool:
    """
    True if there is a strict top-1 majority over runner-up (no tie).
    Works for any number of agents / answers.
    """
    maj_val, maj_cnt, second_val, second_cnt, total = majority_prior(counter)
    if maj_val is None:
        return False
    if maj_cnt < majority_min_count:
        return False
    if maj_cnt <= second_cnt:
        return False  # tie or no strict majority
    if majority_ratio_thresh > 0.0 and total > 0:
        if (maj_cnt / total) < majority_ratio_thresh:
            return False
    return True

def majority_info(parsed_list: List[Optional[str]]) -> Tuple[Optional[str], int, Counter]:
    vals = [p for p in parsed_list if p is not None]
    if not vals:
        return None, 0, Counter()
    c = Counter(vals)
    maj, cnt = c.most_common(1)[0]
    return maj, cnt, c

def looks_unfinished(text: str) -> bool:
    if not text:
        return True
    t = text.strip()
    if len(t) < 40:
        return True
    # common truncation tails
    if re.search(r"(the value of|answer)\s+.*\s+is\s*$", t, flags=re.I):
        return True
    if t.endswith((" is", " =", " :", " is:", "\\", "{", "(")):
        return True
    return False

def has_error_admission(text: str) -> bool:
    if not text:
        return False
    return bool(re.search(r"\b(i was wrong|my previous answer was incorrect|mistake|error)\b", text, re.I))

def contains_multiple_distinct_numbers(text: str, max_scan: int = 800) -> bool:
    """
    Ultra-light "self-contradiction" signal: several clearly distinct candidate numbers appear in a
    short window (does not require boxed). Purpose: only one of several weak signals for fatal; stay conservative.
    """
    if not text:
        return False
    s = text[:max_scan]
    nums = re.findall(r"-?\d+(?:\.\d+)?", s)
    # drop large amounts of duplicate / meaningless values
    nums = [n.lstrip("+") for n in nums]
    uniq = list(dict.fromkeys(nums))  # preserve order
    # a great many distinct numbers usually means the reasoning is "trying various numbers / flip-flopping", but this signal is coarse
    return len(uniq) >= 10
