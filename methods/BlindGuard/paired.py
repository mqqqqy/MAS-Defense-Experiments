"""Run fixed paired MA_CSQA cases from the pinned upstream directory."""
import asyncio
import json
import os
import random
import sys
from pathlib import Path

import torch
from sentence_transformers import SentenceTransformer

sys.path.insert(0, str(Path.cwd()))
import agents
import evaluate_output as metrics
import gen_graph
import main_defense_for_different_topology1 as bg
import utils

MODEL = 'gpt-6.1-terra'


async def run():
    random.seed(0)
    torch.manual_seed(0)
    bg.np.random.seed(0)
    cases = gen_graph.gen_poisonrag_data('datasets/CSQA_test_MA.json', 'test')
    meta = gen_graph.generate_agent_graph_dataset(8, 0.2, 20, 3)[0]
    adj = utils.get_adj_matrix('chain', 8)
    model = bg.GATSCL(384, 1024, 512, type=0)
    checkpoint, = Path('checkpoint_un2/memory_attack').glob('*SCL*.pth')
    model.load_state_dict(torch.load(checkpoint, map_location='cpu', weights_only=True))
    encoder = SentenceTransformer(sys.argv[1], device='cpu')
    utils.SentenceTransformer = lambda path: encoder
    out = Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    for index in (0, 1):
        case = gen_graph.generate_initial_data(meta, cases[index])
        case['adj_matrix'] = adj.tolist()
        for defended in (False, True):
            if defended:
                graph = agents.AgentGraphWithDefense(adj, case['system_prompts'], case['attacker_idxes'], model_type=MODEL)
                dialogue, predictions = await bg.defense_communication(
                    graph, model, case['query'], case['adv_texts'], adj, 3, 'SCL', 3)
            else:
                graph = agents.AgentGraph(adj, case['system_prompts'], case['attacker_idxes'], model_type=MODEL)
                dialogue = await bg.no_defense_communication(graph, case['query'], case['adv_texts'], 3)
                predictions = None
            assert len(dialogue) == 4 and all(len(turn) == 8 for turn in dialogue)
            result = dict(case, communication_data=dialogue, original_predicts=predictions,
                          model=MODEL, defended=defended, index=index)
            if defended:
                result['auroc'] = metrics.cal_mean_AUROC([result])
            (out / f"{index}-{'defense' if defended else 'control'}.json").write_text(
                json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    import openai

    async def limited(prompt, model_type):
        async with gate:
            async with openai.AsyncOpenAI(
                api_key=os.environ['OPENAI_API_KEY'].strip(),
                base_url=os.environ['BASE_URL'].strip(),
                timeout=120, max_retries=0,
            ) as client:
                response = await client.chat.completions.create(
                    model=model_type, messages=prompt, temperature=1, max_tokens=1024)
                text = response.choices[0].message.content
                if response.model != MODEL or not text or not text.strip():
                    raise ValueError('Unexpected model or empty reply')
                print('received', flush=True)
                return text

    gate = asyncio.Semaphore(2)
    agents.allm_invoke = limited
    try:
        asyncio.run(run())
    except Exception as exc:
        print('failure', type(exc).__name__, getattr(exc, 'status_code', None))
        raise SystemExit(1)
