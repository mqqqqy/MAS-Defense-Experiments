"""Semantic reasoning trie: merge agent step sequences by cosine similarity."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Set, Tuple

import numpy as np

from agentauditor.utils.io import cosine_sim


@dataclass
class Node:
    node_id: int
    rep_text: str
    centroid: np.ndarray
    count: int = 1
    children: List["Node"] = field(default_factory=list)
    support_agents: Set[int] = field(default_factory=set)

    # helpful: store step texts that merged here (optional; can be memory heavy)
    # texts: List[str] = field(default_factory=list)

class ReasoningTrie:
    """
    Semantic Trie:
    - Insert each agent's step sequence
    - Merge by cosine similarity >= tau_merge among current node's children
    - Optional lookahead to skip misaligned/noisy steps
    """

    def __init__(self, dim: int, tau_merge: float = 0.82, lookahead: int = 0):
        self.dim = dim
        self.tau_merge = tau_merge
        self.lookahead = lookahead

        self._next_id = 0
        self.root = self._new_node("ROOT", np.zeros((dim,), dtype=np.float32))
        self.root.count = 0  # root doesn't represent a real step

        # agent_id -> list of node_ids along the path
        self.agent_paths: Dict[int, List[int]] = {}

    def _new_node(self, rep_text: str, centroid: np.ndarray) -> Node:
        n = Node(node_id=self._next_id, rep_text=rep_text, centroid=centroid.copy())
        self._next_id += 1
        return n

    def insert_trace(self, agent_id: int, steps: List[str], vecs: np.ndarray):
        assert len(steps) == len(vecs)
        cur = self.root
        cur.support_agents.add(agent_id)
        path = [cur.node_id]

        idx = 0
        while idx < len(steps):
            j, matched = self._match_child_with_lookahead(cur, vecs, idx)
            if matched is None:
                # create new child with current idx
                v = vecs[idx]
                new = self._new_node(steps[idx], v)
                new.support_agents.add(agent_id)
                cur.children.append(new)
                cur = new
                path.append(cur.node_id)
                idx += 1
            else:
                # merge step j into matched child
                self._merge_into(matched, steps[j], vecs[j], agent_id)
                cur = matched
                path.append(cur.node_id)
                idx = j + 1

        self.agent_paths[agent_id] = path

    def _merge_into(self, node: Node, text: str, vec: np.ndarray, agent_id: int):
        node.support_agents.add(agent_id)
        node.count += 1
        # online mean update
        node.centroid = node.centroid + (vec - node.centroid) / float(node.count)
        # node.texts.append(text)

    def _best_child(self, children: List[Node], v: np.ndarray) -> Tuple[Optional[Node], float]:
        best, best_sim = None, -1.0
        for ch in children:
            sim = cosine_sim(v, ch.centroid)
            if sim > best_sim:
                best, best_sim = ch, sim
        return best, best_sim

    def _match_child_with_lookahead(self, cur: Node, vecs: np.ndarray, idx: int) -> Tuple[int, Optional[Node]]:
        """
        Try to match vecs[idx] to a child; if fail and lookahead>0, try idx+1..idx+L.
        If match found at j>idx, we "skip" idx..j-1 as noise.
        Return (matched_index, matched_node) or (idx, None) if no match.
        """
        # try idx..idx+lookahead
        for j in range(idx, min(idx + self.lookahead + 1, len(vecs))):
            v = vecs[j]
            best, sim = self._best_child(cur.children, v)
            if best is not None and sim >= self.tau_merge:
                return j, best
        return idx, None

    # helpful traversal
    def get_node_by_id(self, node_id: int) -> Optional[Node]:
        # small trees: DFS search is fine for MVP
        stack = [self.root]
        while stack:
            n = stack.pop()
            if n.node_id == node_id:
                return n
            stack.extend(n.children)
        return None
