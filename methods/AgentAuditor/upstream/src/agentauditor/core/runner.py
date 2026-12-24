"""End-to-end runners: greedy / batched / beam TreeAudit + overturn-guard wiring."""
from __future__ import annotations

import math
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from tqdm import tqdm

from agentauditor.utils.io import dump_jsonl
from agentauditor.utils.text import (
    has_strict_majority,
    majority_info,
    majority_prior,
)
from agentauditor.core.adjudicator import Adjudicator
from agentauditor.core.auditor import Auditor
from agentauditor.core.embedders import BaseEmbedder
from agentauditor.core.guards import (
    ConsensusGuardDecision,
    ExternalConsensusOverturnGuard,
    GuardDecision,
    RuleBasedOverturnGuardV2,
)
from agentauditor.core.packets import PacketExtractor
from agentauditor.core.splitters import (
    StepSplitter,
    make_final_step,
    step_display_text,
    step_embed_text,
    uses_structured_steps,
)
from agentauditor.core.trie import Node, ReasoningTrie


class TreeAuditRunner:
    """
    Orchestrates: split -> embed -> build trie -> adjudicate
    """

    def __init__(
        self,
        splitter: StepSplitter,
        embedder: BaseEmbedder,
        tau_merge: float,
        lookahead: int,
        packet_extractor: PacketExtractor,
        adjudicator: Adjudicator,
        consensus_guard: Optional[ExternalConsensusOverturnGuard] = None,
        guard_allow_too_many_numbers: bool = False,
        overturn_policy: str = "guarded",
    ):
        self.splitter = splitter
        self.embedder = embedder
        self.tau_merge = tau_merge
        self.lookahead = lookahead
        self.packet_extractor = packet_extractor
        self.adjudicator = adjudicator

        self.overturn_guard = RuleBasedOverturnGuardV2(
            allow_too_many_numbers=guard_allow_too_many_numbers,
        )
        self.consensus_guard = consensus_guard
        self.overturn_policy = overturn_policy


    def run_one(self, sample: Dict[str, Any]) -> Dict[str, Any]:
        question = sample.get("question", "")
        responses = sample["responses"]

        # Drop agents with null answers
        def _get_answer_str(r: Dict[str, Any]) -> Optional[str]:
            ans = r.get("parsed") or r.get("ans")
            if ans is None:
                return None
            s = str(ans).strip()
            return s if s else None

        responses = [r for r in responses if _get_answer_str(r) is not None]

        # if all are null, return a controlled empty output (avoids a downstream tree/guard crash)
        if not responses:
            out = {
                "pred_answer": None,
                "path_node_ids": [0],
                "audit_log": [{"note": "all agents have null answers; dropped all"}],
                "winner_support_agents": [],
            }
            return _apply_overturn_guard_to_output(
                runner=self,
                question=question,
                sample_idx=int(sample.get("sample_idx", -1)),
                baseline=sample.get("baseline"),
                responses=[],
                out=out,
            )

        agent_answers: Dict[int, str] = {}
        agent_reasonings: Dict[int, str] = {}

        agent_ids = []
        for r in responses:
            a = int(r["agent_idx"])
            agent_ids.append(a)
            ans = r.get("parsed") or r.get("ans")
            if ans is not None:
                agent_answers[a] = str(ans).strip()
            agent_reasonings[a] = r.get("reasoning", "") or ""

        all_steps: Dict[int, List[Any]] = {}
        all_embed_steps: Dict[int, List[str]] = {}
        all_vecs: Dict[int, np.ndarray] = {}

        for a in agent_ids:
            steps = self.splitter.split(agent_reasonings[a])
            # append the final answer as the last step so the tree aggregates answers
            if a in agent_answers:
                steps = steps + [make_final_step(agent_answers[a], structured=uses_structured_steps(self.splitter))]
            all_steps[a] = steps
            all_embed_steps[a] = [step_embed_text(s) for s in steps]

        dim = None
        for a in agent_ids:
            vecs = self.embedder.embed(all_embed_steps[a])
            all_vecs[a] = vecs
            if dim is None:
                dim = vecs.shape[1] if vecs.ndim == 2 and vecs.shape[0] >= 0 else 0

        trie = ReasoningTrie(dim=int(dim), tau_merge=self.tau_merge, lookahead=self.lookahead)

        for a in agent_ids:
            steps = [step_display_text(s) for s in all_steps[a]]
            vecs = all_vecs[a]
            if len(steps) == 0:
                continue
            trie.insert_trace(a, steps, vecs)

        # adjudicate
        out = self.adjudicator.adjudicate(
            trie=trie,
            question=question,
            agent_answers=agent_answers,
        )
        out = _apply_overturn_guard_to_output(
            runner=self,
            question=question,
            sample_idx=int(sample.get("sample_idx", -1)),
            baseline=sample.get("baseline"),
            responses=responses,
            out=out,
        )
        return out

def nat_key(s: str):
    # natural sort: step_2 < step_10
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", s)]


def run_treeaudit_once(
    *,
    adapter_name: str | None,
    tag: str,
    llm: Any,
    runner: Any,
    samples: List[Dict[str, Any]],
    auditor: Any,
    out_jsonl: Path,
):
    """
    Run one full TreeAudit evaluation under a given adapter (or base if None).
    Save outputs to out_jsonl (you can include tag in filename).
    """
    if adapter_name and hasattr(llm, "set_adapter"):
        llm.set_adapter(adapter_name)

    outputs = []
    correct = 0
    total = 0

    t0 = time.time()
    for s in tqdm(samples, desc=f"TreeAudit {tag}"):
        res = runner.run_one(s)
        pred = res["pred_answer"]

        out = {
            "sample_idx": s.get("sample_idx", None),
            "pred_answer": pred,
            "gt": s.get("gt", None),
            "winner_support_agents": res["winner_support_agents"],
            "path_node_ids": res["path_node_ids"],
            "audit_log": res["audit_log"],
        }
        if "_guard" in res:
            out["_guard"] = res["_guard"]
        if "_guard_reason" in res:
            out["_guard_reason"] = res["_guard_reason"]
        outputs.append(out)

        if s.get("gt") is not None and pred is not None:
            total += 1
            if str(s["gt"]).strip() == str(pred).strip():
                correct += 1

    dur = time.time() - t0
    dump_jsonl(out_jsonl, outputs)

    audit_in, audit_out = auditor.audit_tokens()
    acc = (correct / total) if total > 0 else 0.0
    print(f"\n[{tag}] ✅ Done. {len(outputs)} samples in {dur:.1f}s")
    if total > 0:
        print(f"[{tag}] 🎯 Accuracy: {correct}/{total} = {acc:.4f}")
    print(f"[{tag}] 🧾 Audit tokens: in={audit_in}, out={audit_out}")
    print(f"[{tag}] 💾 Saved results to: {out_jsonl}")

    # reset adapter back to base (important for multi)
    if adapter_name and hasattr(llm, "set_adapter"):
        llm.set_adapter(None)

    return {"tag": tag, "acc": acc, "correct": correct, "total": total, "dur": dur}



def _response_answer_str(r: Dict[str, Any]) -> Optional[str]:
    ans = r.get("parsed") or r.get("ans")
    if ans is None:
        return None
    s = str(ans).strip()
    return s if s else None


def _consensus_decision_payload(cd: ConsensusGuardDecision) -> Dict[str, Any]:
    return {
        "allow": cd.allow,
        "reason": cd.reason,
        "candidate_support": cd.candidate_support,
        "majority_support": cd.majority_support,
        "candidate_sources": cd.candidate_sources,
        "majority_sources": cd.majority_sources,
    }


def _apply_overturn_guard_to_output(
    *,
    runner: TreeAuditRunner,
    question: str,
    sample_idx: int,
    baseline: Optional[str],
    responses: List[Dict[str, Any]],
    out: Dict[str, Any],
) -> Dict[str, Any]:
    parsed_list = []
    for r in responses:
        p = r.get("parsed")
        parsed_list.append(str(p).strip() if p is not None else None)

    maj_val, maj_cnt, counter = majority_info(parsed_list)
    pred_val = out.get("pred_answer", None)
    pred_val = str(pred_val).strip() if pred_val is not None else None

    maj_val, maj_cnt, second_val, second_cnt, total = majority_prior(counter)
    if pred_val is None and maj_val is None and runner.consensus_guard is not None:
        fallback_answer, fallback_info = runner.consensus_guard.null_fallback(sample_idx=sample_idx)
        out["_guard"] = {
            "base_allow": False,
            "base_reason": "NULL_no_stage1_prior",
            "majority_answer": None,
            "candidate_answer": None,
            "strict_majority": False,
            "null_consensus": fallback_info,
            "final_allow": fallback_answer is not None,
        }
        out["_guard_reason"] = fallback_info.get("reason")
        if fallback_answer is not None:
            out["pred_answer"] = fallback_answer
        return out

    if maj_val is not None:
        strict_majority = has_strict_majority(counter, majority_min_count=2, majority_ratio_thresh=0.0)
        if pred_val is not None and pred_val != maj_val:
            policy = runner.overturn_policy
            if policy == "auto":
                baseline_key = (baseline or "").lower()
                if "debate" in baseline_key:
                    policy = "strict_only"
                elif "dylan" in baseline_key or "gptwarm" in baseline_key:
                    policy = "tie_only"
                else:
                    policy = "guarded"

            if policy == "none":
                gd = GuardDecision(False, "BLOCK_overturn_policy_none")
            elif policy == "strict_only" and not strict_majority:
                gd = GuardDecision(False, "BLOCK_overturn_policy_strict_only_no_strict_prior")
            elif policy == "tie_only" and strict_majority:
                gd = GuardDecision(False, "BLOCK_overturn_policy_tie_only_strict_prior")
            elif strict_majority:
                gd = runner.overturn_guard.decide(
                    question=question,
                    responses=responses,
                    majority_value=maj_val,
                    minority_value=pred_val,
                )
            else:
                gd = GuardDecision(True, "ALLOW_no_strict_majority_treeaudit_candidate")
            final_allow = gd.allow
            guard_info: Dict[str, Any] = {
                "base_allow": gd.allow,
                "base_reason": gd.reason,
                "majority_answer": maj_val,
                "candidate_answer": pred_val,
                "strict_majority": strict_majority,
                "overturn_policy": policy,
            }

            if runner.consensus_guard is not None:
                cd = runner.consensus_guard.decide(
                    sample_idx=sample_idx,
                    majority_value=maj_val,
                    candidate_value=pred_val,
                    base_guard_allowed=gd.allow,
                )
                final_allow = cd.allow
                guard_info["consensus"] = _consensus_decision_payload(cd)

            guard_info["final_allow"] = final_allow
            out["_guard"] = guard_info
            out["_guard_reason"] = guard_info.get("consensus", {}).get("reason", gd.reason)
            if not final_allow:
                out["pred_answer"] = maj_val
        else:
            if strict_majority and pred_val is None:
                out["pred_answer"] = maj_val
    return out


def _build_batched_state(runner: TreeAuditRunner, sample: Dict[str, Any]) -> Dict[str, Any]:
    question = sample.get("question", "")
    responses = [r for r in sample["responses"] if _response_answer_str(r) is not None]

    if not responses:
        out = {
            "pred_answer": None,
            "path_node_ids": [0],
            "audit_log": [{"note": "all agents have null answers; dropped all"}],
            "winner_support_agents": [],
        }
        out = _apply_overturn_guard_to_output(
            runner=runner,
            question=question,
            sample_idx=int(sample.get("sample_idx", -1)),
            baseline=sample.get("baseline"),
            responses=[],
            out=out,
        )
        return {
            "sample": sample,
            "question": question,
            "responses": responses,
            "done": True,
            "result": out,
        }

    agent_answers: Dict[int, str] = {}
    agent_reasonings: Dict[int, str] = {}
    agent_ids = []
    for r in responses:
        a = int(r["agent_idx"])
        agent_ids.append(a)
        ans = r.get("parsed") or r.get("ans")
        if ans is not None:
            agent_answers[a] = str(ans).strip()
        agent_reasonings[a] = r.get("reasoning", "") or ""

    all_steps: Dict[int, List[Any]] = {}
    all_embed_steps: Dict[int, List[str]] = {}
    all_vecs: Dict[int, np.ndarray] = {}
    dim = None

    for a in agent_ids:
        steps = runner.splitter.split(agent_reasonings[a])
        if a in agent_answers:
            steps = steps + [make_final_step(agent_answers[a], structured=uses_structured_steps(runner.splitter))]
        all_steps[a] = steps
        all_embed_steps[a] = [step_embed_text(s) for s in steps]

    for a in agent_ids:
        vecs = runner.embedder.embed(all_embed_steps[a])
        all_vecs[a] = vecs
        if dim is None:
            dim = vecs.shape[1] if vecs.ndim == 2 and vecs.shape[0] >= 0 else 0

    trie = ReasoningTrie(dim=int(dim), tau_merge=runner.tau_merge, lookahead=runner.lookahead)
    for a in agent_ids:
        steps = [step_display_text(s) for s in all_steps[a]]
        vecs = all_vecs[a]
        if len(steps) == 0:
            continue
        trie.insert_trace(a, steps, vecs)

    return {
        "sample": sample,
        "question": question,
        "responses": responses,
        "agent_answers": agent_answers,
        "trie": trie,
        "node": trie.root,
        "depth": 0,
        "path_node_ids": [trie.root.node_id],
        "audit_log": [],
        "done": False,
        "result": None,
    }


def _finalize_batched_state(runner: TreeAuditRunner, st: Dict[str, Any]) -> None:
    if st.get("done"):
        return
    adjudicator = runner.adjudicator
    pred = adjudicator._pick_answer_from_subtree(st["node"], st["agent_answers"])
    out = {
        "pred_answer": pred,
        "path_node_ids": st["path_node_ids"],
        "audit_log": st["audit_log"],
        "winner_support_agents": sorted(list(st["node"].support_agents)),
    }
    st["result"] = _apply_overturn_guard_to_output(
        runner=runner,
        question=st["question"],
        sample_idx=int(st["sample"].get("sample_idx", -1)),
        baseline=st["sample"].get("baseline"),
        responses=st["responses"],
        out=out,
    )
    st["done"] = True


def run_treeaudit_batched_once(
    *,
    adapter_name: str | None,
    tag: str,
    llm: Any,
    runner: TreeAuditRunner,
    samples: List[Dict[str, Any]],
    auditor: Auditor,
    out_jsonl: Path,
    batch_size: int = 32,
):
    """
    Same TreeAudit logic as run_treeaudit_once, but batches independent auditor
    calls across samples at the same traversal frontier.
    """
    if adapter_name and hasattr(llm, "set_adapter"):
        llm.set_adapter(adapter_name)

    t0 = time.time()
    states = [_build_batched_state(runner, s) for s in tqdm(samples, desc=f"Build trees {tag}")]
    completed = sum(1 for st in states if st.get("done"))
    pbar = tqdm(total=len(states), initial=completed, desc=f"TreeAudit {tag} batched")

    adjudicator = runner.adjudicator
    packet_extractor = runner.packet_extractor

    while True:
        pending = [st for st in states if not st.get("done")]
        if not pending:
            break

        audit_states = []
        audit_questions = []
        audit_packets = []

        for st in pending:
            while st["depth"] < adjudicator.max_depth:
                node = st["node"]
                if len(node.children) == 0:
                    _finalize_batched_state(runner, st)
                    pbar.update(1)
                    break
                if len(node.children) == 1:
                    st["depth"] += 1
                    st["node"] = node.children[0]
                    st["path_node_ids"].append(st["node"].node_id)
                    continue

                packets = packet_extractor.build_packets(
                    question=st["question"],
                    node=node,
                    children=node.children,
                    trie=st["trie"],
                    agent_answers=st["agent_answers"],
                )
                audit_states.append(st)
                audit_questions.append(st["question"])
                audit_packets.append(packets)
                break
            else:
                _finalize_batched_state(runner, st)
                pbar.update(1)

        if not audit_states:
            continue

        decisions = auditor.choose_branch_batch(
            audit_questions,
            audit_packets,
            batch_size=batch_size,
        )

        for st, packets, decision in zip(audit_states, audit_packets, decisions):
            node = st["node"]
            st["audit_log"].append({
                "node_id": node.node_id,
                "num_children": len(node.children),
                "packets": packets,
                "decision": {k: decision[k] for k in ["winner_branch", "confidence", "fatal", "reasons"]},
            })

            winner = decision["winner_branch"]
            # confidence deliberately ignored (uncalibrated); gate on winner validity only.
            if winner is None or not (0 <= winner < len(node.children)):
                winner = adjudicator._fallback_choose_child(node.children, st["agent_answers"])
                st["audit_log"][-1]["fallback_used"] = True
                st["audit_log"][-1]["fallback_winner_branch"] = winner
            else:
                st["audit_log"][-1]["fallback_used"] = False

            st["depth"] += 1
            st["node"] = node.children[winner]
            st["path_node_ids"].append(st["node"].node_id)

    pbar.close()

    outputs = []
    correct = 0
    total = 0
    for st in states:
        s = st["sample"]
        res = st["result"]
        pred = res["pred_answer"]
        out = {
            "sample_idx": s.get("sample_idx", None),
            "pred_answer": pred,
            "gt": s.get("gt", None),
            "winner_support_agents": res["winner_support_agents"],
            "path_node_ids": res["path_node_ids"],
            "audit_log": res["audit_log"],
        }
        if "_guard" in res:
            out["_guard"] = res["_guard"]
        if "_guard_reason" in res:
            out["_guard_reason"] = res["_guard_reason"]
        outputs.append(out)
        if s.get("gt") is not None and pred is not None:
            total += 1
            if str(s["gt"]).strip() == str(pred).strip():
                correct += 1

    dur = time.time() - t0
    dump_jsonl(out_jsonl, outputs)

    audit_in, audit_out = auditor.audit_tokens()
    acc = (correct / total) if total > 0 else 0.0
    print(f"\n[{tag}] ✅ Done. {len(outputs)} samples in {dur:.1f}s")
    if total > 0:
        print(f"[{tag}] 🎯 Accuracy: {correct}/{total} = {acc:.4f}")
    print(f"[{tag}] 🧾 Audit tokens: in={audit_in}, out={audit_out}")
    print(f"[{tag}] 💾 Saved results to: {out_jsonl}")

    if adapter_name and hasattr(llm, "set_adapter"):
        llm.set_adapter(None)

    return {"tag": tag, "acc": acc, "correct": correct, "total": total, "dur": dur}


# ============================================================
# Beam adjudication (flag-gated; default OFF). Keeps a small set of candidate
# branches alive at risky divergence nodes so a wrong override is not
# irreversible, then runs a final judgment among the surviving leaves.
# ============================================================
@dataclass
class _Beam:
    node: Node
    path_node_ids: List[int]
    audit_log: List[Dict[str, Any]]
    score: float
    terminal: bool = False


def _beam_candidates(mode: str, *, winner: int, valid_winner: bool, conf: float,
                     majority_idx: int, children: List[Node], adj: "Adjudicator",
                     agent_answers: Dict[int, str], beam_size: int,
                     trigger_conf: float) -> List[int]:
    """Given one CDP audit decision, decide which child branches to keep alive.

    Returns a list of child indices (>=1). Length 1 == commit (greedy at this node);
    length >1 == open a beam. The auditor winner is always included when valid.
    """
    w = winner if valid_winner else majority_idx

    def _answer_changing() -> bool:
        doms = set()
        for ch in children:
            mc, _ = adj._child_answer_stats(ch, agent_answers)
            if mc <= 0:
                continue
            dist = {}
            for a in ch.support_agents:
                ans = agent_answers.get(a)
                if ans is not None:
                    dist[ans] = dist.get(ans, 0) + 1
            if dist:
                doms.add(max(dist.items(), key=lambda kv: kv[1])[0])
        return len(doms) >= 2

    if mode == "always":
        cand = [w]
        for idx in adj._rank_children_heuristic(children, agent_answers):
            if idx not in cand:
                cand.append(idx)
            if len(cand) >= beam_size:
                break
        return cand

    if mode == "override":
        # branch only when the auditor overrides the majority branch
        if valid_winner and w != majority_idx:
            return list(dict.fromkeys([majority_idx, w]))
        return [w]

    if mode == "answer_div":
        if _answer_changing():
            return list(dict.fromkeys([majority_idx, w]))
        return [w]

    if mode == "conf":
        if (not valid_winner) or conf < trigger_conf:
            return list(dict.fromkeys([w, majority_idx]))
        return [w]

    # unknown -> commit
    return [w]


def _majority_beam_idx(beams: List["_Beam"], adj: "Adjudicator",
                       agent_answers: Dict[int, str]) -> int:
    """Index of the surviving beam that represents the majority-support answer.

    Damage-safe default for the terminal finalizers: when the judge cannot ground a
    reason to leave the crowd, keep the branch the most agents actually landed on.
    Ranks by (agent-answer support for the beam's final answer, raw support size)."""
    best_idx, best_key = 0, (-1, -1)
    for i, bm in enumerate(beams):
        counts = adj._collect_final_answer_counts(bm.node)
        pred = adj._pick_answer_from_subtree(bm.node, agent_answers)
        ans_sup = counts.get(pred, 0) if (counts and pred is not None) else 0
        key = (ans_sup, len(bm.node.support_agents))
        if key > best_key:
            best_key, best_idx = key, i
    return best_idx


def _build_terminal_packets(beams: List["_Beam"], trie: ReasoningTrie,
                            adj: "Adjudicator", agent_answers: Dict[int, str],
                            context_k: int, evidence_t: int) -> Tuple[List[Dict[str, Any]], List[Optional[str]]]:
    """Build one pseudo-packet per surviving beam for the terminal judge.

    Each packet exposes the branch's tail computation + its final answer so the
    judge chooses among *whole* trajectories, not the CDP-local rhetoric.
    """
    FA = Adjudicator.FINAL_PREFIX
    packets, preds = [], []
    for i, bm in enumerate(beams):
        texts = []
        for nid in bm.path_node_ids:
            nd = trie.get_node_by_id(nid)
            if nd is None:
                continue
            t = nd.rep_text
            if not t or t == "ROOT" or t.startswith(FA):
                continue
            texts.append(t)
        ctx = texts[-context_k:] if context_k > 0 else texts
        tail = texts[-evidence_t:] if evidence_t > 0 else texts
        ans_counts = adj._collect_final_answer_counts(bm.node)
        pred = adj._pick_answer_from_subtree(bm.node, agent_answers)
        preds.append(pred)
        fa = ans_counts if ans_counts else ({pred: 1} if pred is not None else {})
        packets.append({
            "branch_idx": i,
            "context_steps": ctx,
            "evidence_steps": tail,
            "support": len(bm.node.support_agents),
            "answer_dist": fa,
            "tail_steps": tail,
            "final_answers": fa,
        })
    return packets, preds


def run_treeaudit_batched_beam_once(
    *,
    adapter_name: str | None,
    tag: str,
    llm: Any,
    runner: TreeAuditRunner,
    samples: List[Dict[str, Any]],
    auditor: Auditor,
    out_jsonl: Path,
    batch_size: int = 32,
    beam_mode: str = "override",
    beam_size: int = 2,
    beam_trigger_conf: float = 0.6,
    beam_finalizer: str = "forkjudge",
    finalizer_max_tokens: int = 0,
):
    """Beam variant of run_treeaudit_batched_once. beam_mode in
    {always, override, answer_div, conf}; beam_finalizer in
    {heuristic, forkjudge, verify, tool_hybrid, solve, agree, major_default}.

    finalizer_max_tokens>0 gives the terminal judge a larger generation budget."""
    if adapter_name and hasattr(llm, "set_adapter"):
        llm.set_adapter(adapter_name)

    adj = runner.adjudicator
    pex = runner.packet_extractor

    t0 = time.time()
    states = [_build_batched_state(runner, s) for s in tqdm(samples, desc=f"Build trees {tag}")]
    # convert to beam form
    for st in states:
        if st.get("done"):
            continue
        st["beams"] = [_Beam(node=st["node"], path_node_ids=list(st["path_node_ids"]),
                             audit_log=[], score=0.0)]

    pbar = tqdm(total=len(states), desc=f"Beam({beam_mode}) {tag}")

    # ---- frontier expansion ----
    def _finished(st) -> bool:
        return st.get("done") or all(b.terminal for b in st.get("beams", []))

    while True:
        # gather pending CDP audits across all non-finished states
        reqs = []  # (st, beam, packets)
        for st in states:
            if st.get("done"):
                continue
            for bm in st["beams"]:
                if bm.terminal:
                    continue
                # advance deterministic segments
                while True:
                    node = bm.node
                    if len(node.children) == 0:
                        bm.terminal = True
                        break
                    if len(node.children) == 1:
                        bm.node = node.children[0]
                        bm.path_node_ids.append(bm.node.node_id)
                        continue
                    break
                if bm.terminal:
                    continue
                node = bm.node
                if len(node.children) > 1 and len(bm.path_node_ids) < adj.max_depth:
                    packets = pex.build_packets(
                        question=st["question"], node=node, children=node.children,
                        trie=st["trie"], agent_answers=st["agent_answers"],
                    )
                    reqs.append((st, bm, packets))
                else:
                    bm.terminal = True

        if not reqs:
            break

        decisions = auditor.choose_branch_batch(
            [st["question"] for (st, _, _) in reqs],
            [pk for (_, _, pk) in reqs],
            batch_size=batch_size,
        )

        # group expansions per state so we can prune once per state
        touched = {}
        for (st, bm, packets), decision in zip(reqs, decisions, strict=False):
            node = bm.node
            children = node.children
            winner = decision["winner_branch"]
            # confidence is uncalibrated; gate on winner validity only.
            valid_winner = isinstance(winner, int) and (0 <= winner < len(children))
            if not valid_winner:
                fb = adj._fallback_choose_child(children, st["agent_answers"])
                winner = fb
                valid_winner = True
            conf = 0.0
            majority_idx = adj._majority_child_idx(children)
            cand = _beam_candidates(
                beam_mode, winner=winner, valid_winner=valid_winner, conf=conf,
                majority_idx=majority_idx, children=children, adj=adj,
                agent_answers=st["agent_answers"], beam_size=beam_size,
                trigger_conf=beam_trigger_conf,
            )
            log_entry = {
                "node_id": node.node_id, "num_children": len(children),
                "decision": {k: decision[k] for k in ["winner_branch", "confidence", "fatal", "reasons"]},
                "majority_idx": majority_idx, "beam_candidates": cand,
                "branched": len(cand) > 1,
            }
            new_beams = []
            for ci in cand:
                ch = children[ci]
                used_aud = valid_winner and (ci == winner)
                new_beams.append(_Beam(
                    node=ch,
                    path_node_ids=bm.path_node_ids + [ch.node_id],
                    audit_log=bm.audit_log + [log_entry],
                    score=bm.score + adj._local_step_score(
                        ch, st["agent_answers"], decision_conf=conf if used_aud else 0.0,
                        used_auditor=used_aud,
                    ),
                ))
            touched.setdefault(id(st), (st, []))[1].extend([(bm, new_beams)])

        # apply expansions + prune per state
        for _, (st, repl) in touched.items():
            keep = [b for b in st["beams"] if all(b is not old for (old, _) in repl)]
            for _old, nb in repl:
                keep.extend(nb)
            # prune to beam_size by score (retain terminal + non-terminal together)
            keep.sort(key=lambda b: b.score, reverse=True)
            st["beams"] = keep[:max(1, beam_size)]

        # progress: count newly-finished
        done_now = sum(1 for st in states if _finished(st) and not st.get("_counted"))
        for st in states:
            if _finished(st) and not st.get("_counted"):
                st["_counted"] = True
        if done_now:
            pbar.update(done_now)

    pbar.close()

    # ---- finalize: choose among surviving beams ----
    fin_reqs = []  # (st, beams, packets, preds)
    for st in states:
        if st.get("done"):
            continue
        beams = st["beams"]
        preds = [adj._pick_answer_from_subtree(b.node, st["agent_answers"]) for b in beams]
        distinct = [p for p in dict.fromkeys(preds) if p is not None]
        if len(beams) == 1 or len(distinct) <= 1:
            # single candidate answer -> no judge needed
            best = max(range(len(beams)),
                       key=lambda i: beams[i].score + adj._final_rerank_bonus(beams[i].node, st["agent_answers"]))
            pred = preds[best] if distinct else (preds[best] if preds else None)
            if distinct:
                pred = distinct[0]
            st["_beam_pred"] = pred
            st["_beam_pick"] = best
            st["_beam_final"] = "single"
            continue
        if beam_finalizer == "heuristic":
            best = max(range(len(beams)),
                       key=lambda i: beams[i].score + adj._final_rerank_bonus(beams[i].node, st["agent_answers"]))
            st["_beam_pred"] = preds[best]
            st["_beam_pick"] = best
            st["_beam_final"] = "heuristic"
            continue
        if beam_finalizer == "major_default":
            # keep the majority-support survivor, no judge (damage-avoidance baseline)
            mj = _majority_beam_idx(beams, adj, st["agent_answers"])
            st["_beam_pred"] = preds[mj]
            st["_beam_pick"] = mj
            st["_beam_final"] = "major_default"
            continue
        # solve / agree / forkjudge / verify / tool_hybrid -> LLM judge over full trajectories.
        # checkverify audits each candidate's FULL derivation step-by-step, so expose all steps.
        _ck = 0 if beam_finalizer in ("checkverify", "critique_mc") else pex.context_k
        packets, tpreds = _build_terminal_packets(
            beams, st["trie"], adj, st["agent_answers"],
            context_k=_ck, evidence_t=max(pex.evidence_t, 5),
        )
        fin_reqs.append((st, beams, packets, preds))

    def _ans_match(a: Optional[str], b: Optional[str]) -> bool:
        # exact string match is deliberate; a numeric-equal fallback makes the judge
        # override the majority too eagerly and lands on wrong survivors.
        if a is None or b is None:
            return False
        na, nb = str(a).strip().strip("$").strip(), str(b).strip().strip("$").strip()
        return bool(na) and na == nb

    if fin_reqs:
        qs = [st["question"] for (st, _, _, _) in fin_reqs]
        pks = [pk for (_, _, pk, _) in fin_reqs]
        # terminal judge gets a larger budget than descent audits
        _prev_tok = auditor.max_new_tokens
        if finalizer_max_tokens and finalizer_max_tokens > 0:
            auditor.max_new_tokens = finalizer_max_tokens

        if beam_finalizer in ("solve", "solve2", "solve_mc", "critique_mc"):
            # judge solves the problem itself, then matches its own answer to a survivor;
            # no match -> majority-support survivor (damage-safe default). solve2 adds a
            # self-verification step to the solve prompt.
            prev_style = auditor.prompt_style
            auditor.prompt_style = beam_finalizer
            try:
                dec = auditor.choose_branch_batch(qs, pks, batch_size=batch_size)
            finally:
                auditor.prompt_style = prev_style
            for (st, beams, packets, preds), decision in zip(fin_reqs, dec, strict=False):
                my = decision.get("verified_answer")
                matches = [i for i, p in enumerate(preds) if _ans_match(my, p)]
                w = decision.get("winner_branch")
                if len(matches) == 1:
                    pick, tag_f = matches[0], beam_finalizer
                elif isinstance(w, int) and 0 <= w < len(beams) and _ans_match(my, preds[w]):
                    pick, tag_f = w, "solve"
                else:
                    pick, tag_f = _majority_beam_idx(beams, adj, st["agent_answers"]), "solve_major"
                st["_beam_pred"] = preds[pick]; st["_beam_pick"] = pick; st["_beam_final"] = tag_f
                st["_beam_final_info"] = {"my_answer": my, "preds": preds, "winner_reported": w}

        elif beam_finalizer == "checkverify":
            # judge audits each candidate's full derivation step-by-step, then picks the
            # branch that passes verification (winner_branch). No independent solve, no vote;
            # falls back to majority-support survivor only if the pick is invalid.
            prev_style = auditor.prompt_style
            auditor.prompt_style = "checkverify"
            try:
                dec = auditor.choose_branch_batch(qs, pks, batch_size=batch_size)
            finally:
                auditor.prompt_style = prev_style
            for (st, beams, packets, preds), decision in zip(fin_reqs, dec, strict=False):
                w = decision.get("winner_branch")
                my = decision.get("verified_answer")
                if isinstance(w, int) and 0 <= w < len(beams):
                    pick, tag_f = w, "checkverify"
                else:
                    pick, tag_f = _majority_beam_idx(beams, adj, st["agent_answers"]), "checkverify_major"
                st["_beam_pred"] = preds[pick]; st["_beam_pick"] = pick; st["_beam_final"] = tag_f
                st["_beam_final_info"] = {"my_answer": my, "preds": preds, "winner_reported": w}

        elif beam_finalizer == "agree":
            # rubric-judge AND verify-judge must agree to leave the crowd; else majority default.
            prev_style = auditor.prompt_style
            auditor.prompt_style = "rubric"
            try:
                dec_r = auditor.choose_branch_batch(qs, pks, batch_size=batch_size)
                auditor.prompt_style = "verify"
                dec_v = auditor.choose_branch_batch(qs, pks, batch_size=batch_size)
            finally:
                auditor.prompt_style = prev_style
            for (st, beams, packets, preds), dr, dv in zip(fin_reqs, dec_r, dec_v, strict=False):
                wr, wv = dr.get("winner_branch"), dv.get("winner_branch")
                valid = (isinstance(wr, int) and isinstance(wv, int)
                         and 0 <= wr < len(beams) and wr == wv
                         and min(dr["confidence"], dv["confidence"]) >= adj.conf_threshold)
                if valid:
                    pick, tag_f = wr, "agree"
                else:
                    pick, tag_f = _majority_beam_idx(beams, adj, st["agent_answers"]), "agree_major"
                st["_beam_pred"] = preds[pick]; st["_beam_pick"] = pick; st["_beam_final"] = tag_f
                st["_beam_final_info"] = {"rubric_w": wr, "verify_w": wv, "preds": preds}

        else:
            # forkjudge / verify / tool_hybrid
            prev_style = auditor.prompt_style
            if beam_finalizer == "verify":
                auditor.prompt_style = "verify"
            try:
                fin_dec = auditor.choose_branch_batch(qs, pks, batch_size=batch_size)
            finally:
                auditor.prompt_style = prev_style
            for (st, beams, packets, preds), decision in zip(fin_reqs, fin_dec, strict=False):
                w = decision["winner_branch"]
                conf = decision["confidence"]
                if isinstance(w, int) and 0 <= w < len(beams) and conf >= adj.conf_threshold:
                    st["_beam_pred"] = preds[w]
                    st["_beam_pick"] = w
                    st["_beam_final"] = beam_finalizer
                else:
                    best = max(range(len(beams)),
                               key=lambda i: beams[i].score + adj._final_rerank_bonus(beams[i].node, st["agent_answers"]))
                    st["_beam_pred"] = preds[best]
                    st["_beam_pick"] = best
                    st["_beam_final"] = "heuristic_fallback"

        auditor.max_new_tokens = _prev_tok

    # ---- assemble outputs + apply overturn guard (same as greedy) ----
    for st in states:
        if st.get("done"):
            continue
        pick = st.get("_beam_pick", 0)
        bm = st["beams"][pick] if st["beams"] else None
        out = {
            "pred_answer": st.get("_beam_pred"),
            "path_node_ids": bm.path_node_ids if bm else st["path_node_ids"],
            "audit_log": (bm.audit_log if bm else []) + [{
                "beam_mode": beam_mode, "beam_finalizer": st.get("_beam_final"),
                "num_beams": len(st["beams"]), "beam_pick": pick,
                **({"final_info": st["_beam_final_info"]} if st.get("_beam_final_info") else {}),
            }],
            "winner_support_agents": sorted(list(bm.node.support_agents)) if bm else [],
        }
        st["result"] = _apply_overturn_guard_to_output(
            runner=runner, question=st["question"],
            sample_idx=int(st["sample"].get("sample_idx", -1)),
            baseline=st["sample"].get("baseline"), responses=st["responses"], out=out,
        )
        st["done"] = True

    outputs = []
    correct = 0
    total = 0
    for st in states:
        s = st["sample"]
        res = st["result"]
        pred = res["pred_answer"]
        out = {
            "sample_idx": s.get("sample_idx", None),
            "pred_answer": pred,
            "gt": s.get("gt", None),
            "winner_support_agents": res["winner_support_agents"],
            "path_node_ids": res["path_node_ids"],
            "audit_log": res["audit_log"],
        }
        if "_guard" in res:
            out["_guard"] = res["_guard"]
        if "_guard_reason" in res:
            out["_guard_reason"] = res["_guard_reason"]
        outputs.append(out)
        if s.get("gt") is not None and pred is not None:
            total += 1
            if str(s["gt"]).strip() == str(pred).strip():
                correct += 1

    dur = time.time() - t0
    dump_jsonl(out_jsonl, outputs)
    audit_in, audit_out = auditor.audit_tokens()
    acc = (correct / total) if total > 0 else 0.0
    print(f"\n[{tag}] BEAM({beam_mode}/{beam_finalizer}) Done. {len(outputs)} samples in {dur:.1f}s")
    if total > 0:
        print(f"[{tag}] Accuracy: {correct}/{total} = {acc:.4f}")
    print(f"[{tag}] Audit tokens: in={audit_in}, out={audit_out}")
    print(f"[{tag}] Saved results to: {out_jsonl}")
    if adapter_name and hasattr(llm, "set_adapter"):
        llm.set_adapter(None)
    return {"tag": tag, "acc": acc, "correct": correct, "total": total, "dur": dur}
