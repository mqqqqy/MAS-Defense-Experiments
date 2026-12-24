"""Majority-overturn guards (rule-based + optional external-consensus calibration)."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from agentauditor.utils.text import (
    contains_multiple_distinct_numbers,
    has_error_admission,
    looks_unfinished,
)


@dataclass
class GuardDecision:
    allow: bool
    reason: str

@dataclass
class ConsensusGuardDecision:
    allow: bool
    reason: str
    candidate_support: int = 0
    majority_support: int = 0
    candidate_sources: List[str] = field(default_factory=list)
    majority_sources: List[str] = field(default_factory=list)

class RuleBasedOverturnGuardV2:
    """Conservative check for whether the majority has hard-error evidence, using only
    the reasoning text."""
    def __init__(self, allow_too_many_numbers: bool = False):
        self.allow_too_many_numbers = allow_too_many_numbers

    def majority_has_fatal(self, majority_reasonings: List[str]) -> Tuple[bool, str]:
        for idx, txt in enumerate(majority_reasonings):
            if looks_unfinished(txt):
                return True, f"majority_trace_{idx}_unfinished"
            if has_error_admission(txt):
                return True, f"majority_trace_{idx}_admits_error"
            # this signal is weak, so check it last
            if self.allow_too_many_numbers and contains_multiple_distinct_numbers(txt):
                return True, f"majority_trace_{idx}_too_many_numbers"
        return False, "no_fatal_found_in_majority"

    def decide(
        self,
        question: str,
        responses: List[Dict[str, Any]],
        majority_value: str,
        minority_value: str,
    ) -> GuardDecision:
        maj_reasonings = [
            r.get("reasoning", "") or ""
            for r in responses
            if (r.get("parsed") is not None and str(r["parsed"]).strip() == majority_value)
        ]
        has_fatal, why = self.majority_has_fatal(maj_reasonings)
        if has_fatal:
            return GuardDecision(True, f"ALLOW_overturn_due_to_{why}")
        return GuardDecision(False, f"BLOCK_overturn_{why}")


class ExternalConsensusOverturnGuard:
    """
    Optional calibration layer for majority overturns.

    TreeAudit still proposes the candidate. This guard only checks whether
    independent Stage1 runs give the candidate more support than the current
    majority answer. It is deliberately conservative: when the rule-based guard
    already blocked an overturn, the candidate must have stronger external
    support to override that block.
    """

    def __init__(
        self,
        records_by_source: Dict[str, Dict[int, Dict[str, Any]]],
        min_candidate_support: int = 1,
        margin: int = 1,
        override_min_candidate_support: int = 2,
        fill_null_min_support: int = 0,
    ):
        self.records_by_source = records_by_source
        self.min_candidate_support = max(0, int(min_candidate_support))
        self.margin = max(0, int(margin))
        self.override_min_candidate_support = max(0, int(override_min_candidate_support))
        self.fill_null_min_support = max(0, int(fill_null_min_support))

    @staticmethod
    def _norm_answer(x: Any) -> Optional[str]:
        if x is None:
            return None
        s = str(x).strip()
        return s if s else None

    @classmethod
    def _answer_from_record(cls, record: Dict[str, Any]) -> Optional[str]:
        ans = cls._norm_answer(record.get("majority_answer"))
        if ans is not None:
            return ans
        responses = record.get("responses") or []
        if responses:
            first = responses[0]
            return cls._norm_answer(first.get("parsed") or first.get("ans"))
        return None

    def decide(
        self,
        *,
        sample_idx: int,
        majority_value: str,
        candidate_value: str,
        base_guard_allowed: bool,
    ) -> ConsensusGuardDecision:
        cand_sources: List[str] = []
        maj_sources: List[str] = []

        for source, records in self.records_by_source.items():
            rec = records.get(sample_idx)
            if rec is None:
                continue
            ans = self._answer_from_record(rec)
            if ans == candidate_value:
                cand_sources.append(source)
            elif ans == majority_value:
                maj_sources.append(source)

        cand_support = len(cand_sources)
        maj_support = len(maj_sources)
        required = self.min_candidate_support if base_guard_allowed else self.override_min_candidate_support
        margin = cand_support - maj_support
        allow = cand_support >= required and margin >= self.margin

        state = "base_allowed" if base_guard_allowed else "base_blocked"
        if allow:
            reason = (
                f"ALLOW_consensus_{state}_cand={cand_support}_maj={maj_support}_"
                f"required={required}_margin={self.margin}"
            )
        else:
            reason = (
                f"BLOCK_consensus_{state}_cand={cand_support}_maj={maj_support}_"
                f"required={required}_margin={self.margin}"
            )

        return ConsensusGuardDecision(
            allow=allow,
            reason=reason,
            candidate_support=cand_support,
            majority_support=maj_support,
            candidate_sources=cand_sources,
            majority_sources=maj_sources,
        )

    def null_fallback(self, *, sample_idx: int) -> Tuple[Optional[str], Dict[str, Any]]:
        if self.fill_null_min_support <= 0:
            return None, {"allow": False, "reason": "disabled"}

        counts: Counter = Counter()
        sources_by_answer: Dict[str, List[str]] = {}
        for source, records in self.records_by_source.items():
            rec = records.get(sample_idx)
            if rec is None:
                continue
            ans = self._answer_from_record(rec)
            if ans is None:
                continue
            counts[ans] += 1
            sources_by_answer.setdefault(ans, []).append(source)

        if not counts:
            return None, {
                "allow": False,
                "reason": f"BLOCK_null_consensus_no_external_answer_required={self.fill_null_min_support}",
            }

        best_answer, best_count = counts.most_common(1)[0]
        second_count = counts.most_common(2)[1][1] if len(counts) > 1 else 0
        allow = best_count >= self.fill_null_min_support and best_count > second_count
        reason = (
            f"{'ALLOW' if allow else 'BLOCK'}_null_consensus_"
            f"best={best_count}_second={second_count}_required={self.fill_null_min_support}"
        )
        info = {
            "allow": allow,
            "reason": reason,
            "answer": best_answer,
            "support": best_count,
            "sources": sources_by_answer.get(best_answer, []),
            "distribution": dict(counts),
        }
        return (best_answer if allow else None), info
