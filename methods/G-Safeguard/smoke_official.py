"""Mechanism smoke only. Random inputs/weights are NOT detector evidence."""
import ast, asyncio, json, pathlib, sys, types, importlib.metadata
import numpy as np
import torch
from torch_scatter import scatter_mean
ROOT=pathlib.Path(__file__).resolve().parents[2]
MA=ROOT/'methods/G-Safeguard/upstream/MA'
sys.path.insert(0,str(MA))
from model import MyGAT

def official_function(path,name,namespace,cls=None):
    tree=ast.parse(path.read_text())
    scope=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name==cls).body if cls else tree.body
    node=next(n for n in scope if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef)) and n.name==name)
    exec(compile(ast.fix_missing_locations(ast.Module(body=[node],type_ignores=[])),str(path),'exec'),namespace)
    return namespace[name]

torch.manual_seed(0)
ns={'np':np,'torch':torch,'scatter_mean':scatter_mean}
prep=official_function(MA/'main_defense_for_different_topology.py','embeddings2graph',ns)
adj=np.array([[0,1,0,0],[1,0,1,0],[0,1,0,1],[0,0,1,0]])
emb=np.random.default_rng(0).normal(size=(1,4,384)).astype('float32')
x,edge,attr=prep(emb,adj)
model=MyGAT(384,1024,1,heads=8,edge_dim=(3,384))
model.eval()
with torch.no_grad(): out=model(x,edge,attr)
assert tuple(out.shape)==(4,1) and torch.isfinite(out).all()
# Extract exact official async prompt filtering method without importing API client
# or triggering SentenceTransformer downloads. No function body edits.
ns2={'np':np,'asyncio':asyncio}
method=official_function(MA/'agents.py','are_generate',ns2,'AgentGraphWithDefense')
class Node:
 def __init__(self,i,role): self.i=i; self.role=role; self.last_response={'answer':f'ANSWER_{i}','reason':f'REASON_{i}'}
 def get_role(self): return self.role
async def exercise(marked):
 g=types.SimpleNamespace(num_agents=4,adj_matrix=adj,agents=[Node(i,'attacker' if i in marked else 'normal') for i in range(4)])
 async def capture(i,prompt): return i,prompt
 g.are_generate_agent=capture
 return dict(await method(g))
base=asyncio.run(exercise(set())); pruned=asyncio.run(exercise({1}))
assert 'ANSWER_1' in base[0] and 'ANSWER_1' in base[2]
assert 'ANSWER_1' not in pruned[0] and 'ANSWER_1' not in pruned[2]
assert 'ANSWER_0' in pruned[1] and 'ANSWER_2' in pruned[1]
result={'scope':'random-weight random-embedding shape/finite check and controlled role-mask filtering fixture ONLY','not_evidence_of_attack_detection':True,'parameters':sum(p.numel() for p in model.parameters()),'x_shape':list(x.shape),'edge_shape':list(edge.shape),'edge_attr_shape':list(attr.shape),'logit_shape':list(out.shape),'forward_finite':True,'pruning_fixture_pass':True,'actual_pruning':'flagged senders excluded from subsequent peer prompts; adjacency unchanged; flagged nodes still execute','baseline_prompts':base,'flagged_B_prompts':pruned,'torch':torch.__version__,'cuda_available':torch.cuda.is_available(),'versions':{p:importlib.metadata.version(p) for p in ['torch-geometric','torch-scatter','einops']}}
print(json.dumps(result,indent=2))
