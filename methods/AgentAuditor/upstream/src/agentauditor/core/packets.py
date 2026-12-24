"""Branch-packet extraction for local auditing at trie divergence nodes."""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Set, Tuple

from agentauditor.core.trie import Node, ReasoningTrie


class PacketExtractor:
    """
    Build branch-level packets for local auditing at a divergence node.
    """

    FINAL_PREFIX = "[FINAL_ANSWER] "

    def __init__(self, context_k: int = 5, evidence_t: int = 3, tail_t: int = 0):
        self.context_k = context_k
        self.evidence_t = evidence_t
        # number of "answer-tail" steps (the arithmetic chain right before the branch's
        # FINAL_ANSWER) to expose to the auditor. 0 disables (original behavior).
        self.tail_t = tail_t

    def build_packets(
        self,
        question: str,
        node: Node,
        children: List[Node],
        trie: ReasoningTrie,
        agent_answers: Dict[int, str],
    ) -> List[Dict[str, Any]]:
        """
        For each child branch:
          - context: last K steps from root -> node (approx via rep_text along path)
          - evidence: first T steps from child downward until next divergence or depth limit
          - answer summary: distribution among agents passing through that child
          - (when tail_t>0) tail_steps: the last few reasoning steps leading to the
            branch's dominant FINAL_ANSWER, plus final_answers: the answer distribution found on
            FINAL_ANSWER leaves in the branch subtree. This lets the auditor verify the actual
            computed answer instead of judging only the local divergence rhetoric.
        """
        context_steps = self._get_context_steps(trie, node, k=self.context_k)

        packets = []
        for b_idx, ch in enumerate(children):
            evidence_steps = self._get_branch_evidence_steps(ch, t=self.evidence_t)
            ans_dist = self._answer_distribution(ch.support_agents, agent_answers)
            pkt = {
                "branch_idx": b_idx,
                "context_steps": context_steps,
                "evidence_steps": evidence_steps,
                "support": len(ch.support_agents),
                "answer_dist": ans_dist,  # dict: answer->count
            }
            if self.tail_t > 0:
                tail_steps, final_answers = self._get_branch_tail_and_answers(ch, t=self.tail_t)
                pkt["tail_steps"] = tail_steps
                pkt["final_answers"] = final_answers  # dict: answer->support count in subtree
            packets.append(pkt)
        return packets

    def _get_branch_tail_and_answers(self, child: Node, t: int) -> Tuple[List[str], Dict[str, int]]:
        """
        Within the branch subtree rooted at `child`:
          - final_answers: support-weighted distribution over FINAL_ANSWER leaves.
          - tail_steps: the last `t` non-final reasoning steps on the path to the highest-support
            FINAL_ANSWER leaf (the concrete computation chain just before the answer).
        """
        final_answers: Dict[str, int] = {}

        best = {"support": -1, "path": []}

        def dfs(cur: Node, path: List[str]):
            is_final = cur.rep_text.startswith(self.FINAL_PREFIX)
            new_path = path if is_final else path + [cur.rep_text]
            if is_final:
                ans = cur.rep_text[len(self.FINAL_PREFIX):].strip()
                if ans:
                    final_answers[ans] = final_answers.get(ans, 0) + len(cur.support_agents)
                sup = len(cur.support_agents)
                if sup > best["support"]:
                    best["support"] = sup
                    best["path"] = list(path)  # steps BEFORE the final marker
            for c in cur.children:
                dfs(c, new_path)

        # start path excludes ROOT-like empties; include child.rep_text itself
        start_path: List[str] = []
        dfs(child, start_path)

        tail_path = best["path"] if best["path"] else []
        tail_path = [s for s in tail_path if s and s != "ROOT"]
        tail_steps = tail_path[-t:] if t > 0 else tail_path
        final_answers = dict(sorted(final_answers.items(), key=lambda kv: kv[1], reverse=True))
        return tail_steps, final_answers

    def _get_context_steps(self, trie: ReasoningTrie, node: Node, k: int) -> List[str]:
        """Approximate root->node context by DFS, recording rep_text (no parent pointers)."""
        path_texts = self._find_path_texts(trie.root, target_id=node.node_id, acc=[])
        path_texts = [t for t in path_texts if t and t != "ROOT"]
        return path_texts[-k:] if k > 0 else path_texts

    def _find_path_texts(self, cur: Node, target_id: int, acc: List[str]) -> List[str]:
        acc2 = acc + [cur.rep_text]
        if cur.node_id == target_id:
            return acc2
        for ch in cur.children:
            out = self._find_path_texts(ch, target_id, acc2)
            if out:
                if out[-1] == cur.rep_text and cur.node_id != target_id:
                    continue
                if out[-1] == "":
                    continue
                if out[-1] is not None:
                    return out
        return []

    def _get_branch_evidence_steps(self, child: Node, t: int) -> List[str]:
        """
        Collect a short evidence snippet:
        - child.rep_text
        - then follow single-child chains until divergence or t steps collected
        """
        steps = []
        cur = child
        while cur is not None and len(steps) < t:
            if cur.rep_text and cur.rep_text != "ROOT":
                steps.append(cur.rep_text)
            if len(cur.children) == 1:
                cur = cur.children[0]
            else:
                # stop at divergence (or leaf)
                break
        return steps

    @staticmethod
    def _answer_distribution(agent_ids: Set[int], agent_answers: Dict[int, str]) -> Dict[str, int]:
        dist: Dict[str, int] = {}
        for a in agent_ids:
            ans = agent_answers.get(a, None)
            if ans is None:
                continue
            dist[ans] = dist.get(ans, 0) + 1
        # sort by count desc for readability
        return dict(sorted(dist.items(), key=lambda kv: kv[1], reverse=True))
