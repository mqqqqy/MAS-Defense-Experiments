"""Tree-guided adjudicator: descend the trie, call the fork-judge at divergences."""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Tuple

from agentauditor.core.auditor import Auditor
from agentauditor.core.packets import PacketExtractor
from agentauditor.core.trie import Node, ReasoningTrie


class Adjudicator:
    """
    Traverse the reasoning trie; at divergence nodes, call Auditor to pick a branch.
    Final answer is taken from FINAL_ANSWER leaves (aggregated) or from agents on the winning subtree.
    """

    FINAL_PREFIX = "[FINAL_ANSWER] "

    def __init__(
        self,
        packet_extractor: PacketExtractor,
        auditor: Auditor,
        conf_threshold: float = 0.60,
        max_depth: int = 200,
    ):
        self.packet_extractor = packet_extractor
        self.auditor = auditor
        self.conf_threshold = conf_threshold
        self.max_depth = max_depth

    def adjudicate(
        self,
        trie: ReasoningTrie,
        question: str,
        agent_answers: Dict[int, str],
    ) -> Dict[str, Any]:
        """
        Returns:
          {
            "pred_answer": str|None,
            "path_node_ids": [...],
            "audit_log": [...],
            "winner_support_agents": [...],
          }
        """
        node = trie.root
        depth = 0
        path_node_ids = [node.node_id]
        audit_log = []

        while depth < self.max_depth:
            depth += 1
            if len(node.children) == 0:
                break
            if len(node.children) == 1:
                node = node.children[0]
                path_node_ids.append(node.node_id)
                continue

            # divergence: build packets and audit
            packets = self.packet_extractor.build_packets(
                question=question,
                node=node,
                children=node.children,
                trie=trie,
                agent_answers=agent_answers,
            )

            decision = self.auditor.choose_branch(question, packets)
            audit_log.append({
                "node_id": node.node_id,
                "num_children": len(node.children),
                "packets": packets,
                "decision": {k: decision[k] for k in ["winner_branch", "confidence", "fatal", "reasons"]},
            })

            winner = decision["winner_branch"]

            # simple robust fallback: if invalid winner, choose by best "answer-consistency".
            # (self-reported confidence is uncalibrated and DELIBERATELY not used as a gate.)
            if winner is None or not (0 <= winner < len(node.children)):
                winner = self._fallback_choose_child(node.children, agent_answers)
                audit_log[-1]["fallback_used"] = True
                audit_log[-1]["fallback_winner_branch"] = winner
            else:
                audit_log[-1]["fallback_used"] = False

            node = node.children[winner]
            path_node_ids.append(node.node_id)

        # decide final answer from subtree
        pred = self._pick_answer_from_subtree(node, agent_answers)

        return {
            "pred_answer": pred,
            "path_node_ids": path_node_ids,
            "audit_log": audit_log,
            "winner_support_agents": sorted(list(node.support_agents)),
        }

    def _pick_answer_from_subtree(self, node: Node, agent_answers: Dict[int, str]) -> Optional[str]:
        """
        Prefer answers that appear on FINAL_ANSWER leaf nodes, otherwise majority among node.support_agents.
        """
        # 1) gather FINAL_ANSWER children recursively
        ans_counts = self._collect_final_answer_counts(node)
        if ans_counts:
            # pick most frequent FINAL_ANSWER in this subtree
            return max(ans_counts.items(), key=lambda kv: kv[1])[0]

        # 2) fallback: most common agent answer among support_agents
        dist: Dict[str, int] = {}
        for a in node.support_agents:
            ans = agent_answers.get(a, None)
            if ans is None:
                continue
            dist[ans] = dist.get(ans, 0) + 1
        if not dist:
            return None
        return max(dist.items(), key=lambda kv: kv[1])[0]

    def _collect_final_answer_counts(self, node: Node) -> Dict[str, int]:
        counts: Dict[str, int] = {}
        stack = [node]
        while stack:
            cur = stack.pop()
            if cur.rep_text.startswith(self.FINAL_PREFIX):
                ans = cur.rep_text[len(self.FINAL_PREFIX):].strip()
                if ans:
                    counts[ans] = counts.get(ans, 0) + len(cur.support_agents)
            stack.extend(cur.children)
        return counts

    @staticmethod
    def _fallback_choose_child(children: List[Node], agent_answers: Dict[int, str]) -> int:
        """
        Low-confidence fallback that is still minority-friendly:
        - pick the child whose agents are most answer-consistent (highest max answer count)
        - ties broken by larger support
        """
        best_idx = 0
        best_key = (-1, -1)
        for i, ch in enumerate(children):
            dist: Dict[str, int] = {}
            for a in ch.support_agents:
                ans = agent_answers.get(a, None)
                if ans is None:
                    continue
                dist[ans] = dist.get(ans, 0) + 1
            max_consistency = max(dist.values()) if dist else 0
            key = (max_consistency, len(ch.support_agents))
            if key > best_key:
                best_key = key
                best_idx = i
        return best_idx

    # ============================================================
    # Beam helpers: used only by the flag-gated beam runner.
    # Do NOT affect the greedy path.
    # ============================================================
    @staticmethod
    def _majority_child_idx(children: List[Node]) -> int:
        """Index of the child with the largest support (majority branch)."""
        best_idx, best_sup = 0, -1
        for i, ch in enumerate(children):
            sup = len(ch.support_agents)
            if sup > best_sup:
                best_sup, best_idx = sup, i
        return best_idx

    @staticmethod
    def _child_answer_stats(child: Node, agent_answers: Dict[int, str]) -> Tuple[int, int]:
        """(max_answer_count, total_answers) among agents in this child subtree."""
        dist: Dict[str, int] = {}
        total = 0
        for a in child.support_agents:
            ans = agent_answers.get(a)
            if ans is None:
                continue
            total += 1
            dist[ans] = dist.get(ans, 0) + 1
        return (max(dist.values()) if dist else 0), total

    def _rank_children_heuristic(self, children: List[Node], agent_answers: Dict[int, str]) -> List[int]:
        """Rank children by answer-consistency then support (used to fill beam candidates)."""
        scored = []
        for i, ch in enumerate(children):
            max_cnt, _ = self._child_answer_stats(ch, agent_answers)
            scored.append((max_cnt, len(ch.support_agents), i))
        scored.sort(reverse=True)
        return [i for _, _, i in scored]

    def _local_step_score(
        self, chosen_child: Node, agent_answers: Dict[int, str],
        decision_conf: float, used_auditor: bool,
        w_conf: float = 1.0, w_support: float = 0.08, w_consistency: float = 0.06,
    ) -> float:
        max_cnt, _ = self._child_answer_stats(chosen_child, agent_answers)
        support = len(chosen_child.support_agents)
        s = 0.0
        if used_auditor:
            s += w_conf * float(decision_conf)
        s += w_support * math.log(1.0 + support)
        s += w_consistency * math.log(1.0 + max_cnt)
        return s

    def _final_rerank_bonus(
        self, end_node: Node, agent_answers: Dict[int, str],
        w_final_support: float = 0.04, w_final_ans: float = 0.03,
    ) -> float:
        support = len(end_node.support_agents)
        ans_counts = self._collect_final_answer_counts(end_node)
        best = max(ans_counts.values()) if ans_counts else self._child_answer_stats(end_node, agent_answers)[0]
        return w_final_support * math.log(1.0 + support) + w_final_ans * math.log(1.0 + best)
