"""Offline interface test. No generated conversations or attacker labels."""
import asyncio
import json
import sys
from pathlib import Path

import torch
from sentence_transformers import SentenceTransformer

sys.path.insert(0, str(Path.cwd()))
import main_defense_for_different_topology1 as official
import utils

torch.set_num_threads(2)
torch.manual_seed(0)
# Resolve the author's absolute path to the pinned local copy.
encoder = SentenceTransformer(sys.argv[1], device="cpu")
utils.SentenceTransformer = lambda path: encoder
model = official.GATSCL(384, 1024, 512, type=0)
checkpoint, = Path("checkpoint_un2/memory_attack").glob("*SCL*.pth")
print(model.load_state_dict(torch.load(checkpoint, map_location="cpu", weights_only=True)))
data = json.loads(Path("datasets/CSQA_test_MA.json").read_text())
texts = [row["question"] for row in list(data.values())[:8]]
graph = official.get_adj_matrix("chain", 8)


class Agent:
    def set_role(self, role):
        self.role = role


class Fixture:
    agents = [Agent() for _ in texts]

    async def afirst_generate(self, query, context):
        return list(enumerate(texts))


with torch.no_grad():
    _, predicted = asyncio.run(official.defense_communication(
        Fixture(), model, None, None, graph, 0, "SCL", 3))
    x, edges, attr = official.embeddings2graph(
        [official.response2embeddings(list(enumerate(texts)))], graph)
    z = model.encode(x, edges)
    scores = model.inference_new(z, torch.eye(8) + torch.tensor(graph))
    assert torch.isfinite(scores).all() and predicted == torch.topk(-scores, 3).indices.tolist()
    print(json.dumps(dict(kind="interface_only", question_ids=list(data)[:8],
                          x=list(x.shape), edges=list(edges.shape), edge_attr=list(attr.shape),
                          z=list(z.shape), message=scores.tolist(), top3=predicted)))
