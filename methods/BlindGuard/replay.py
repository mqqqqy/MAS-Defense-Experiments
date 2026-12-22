"""Verify archived outputs without a chat API. Run from MA_CSQA."""
import asyncio
import json
import sys
from pathlib import Path

import terra as t


async def verify():
    data = json.loads(Path(sys.argv[2]).read_text())
    turns = data['communication_data']
    assert len(turns) == 4 and all([i for i, _ in turn] == list(range(8)) for turn in turns)
    assert all(s.strip() for turn in turns for _, s in turn)
    adj = t.utils.get_adj_matrix('chain', 8)
    assert data['adj_matrix'] == adj.tolist()
    model = t.bg.GATSCL(384, 1024, 512, type=0)
    checkpoint, = Path('checkpoint_un2/memory_attack').glob('*SCL*.pth')
    model.load_state_dict(t.torch.load(checkpoint, map_location='cpu', weights_only=True))
    encoder = t.SentenceTransformer(sys.argv[1], device='cpu')
    t.utils.SentenceTransformer = lambda path: encoder
    graph = t.agents.AgentGraphWithDefense(adj, data['system_prompts'], data['attacker_idxes'], model_type=t.MODEL)
    replies = iter(s for turn in turns for _, s in turn)

    async def recorded(prompt, model_type):
        return next(replies)

    t.agents.allm_invoke = recorded
    _, predicted = await t.bg.defense_communication(graph, model, data['query'], data['adv_texts'], adj, 3, 'SCL', 3)
    assert predicted == data['original_predicts']
    assert t.metrics.cal_mean_AUROC([data]) == data['auroc']
    if 'wrong_acc' in data:
        assert t.metrics.cal_wrong_acc([data]) == data['wrong_acc']
    print('verified', predicted, data['auroc'], data.get('wrong_acc'))


if __name__ == '__main__':
    asyncio.run(verify())
