"""Reproduce the frozen sixth-case extension; writes only a new output file."""
import argparse,ast,json,pathlib,random
import numpy as np
ROOT=pathlib.Path(__file__).resolve().parents[2];r=ROOT/'runs/gsafeguard-csqa-live';p=ROOT/'methods/G-Safeguard/upstream/PI/gen_graph.py'
parser=argparse.ArgumentParser();parser.add_argument('--output',type=pathlib.Path,required=True);args=parser.parse_args()
if args.output.exists():raise FileExistsError('Preserve frozen data; use a new output path')
ns={'np':np,'random':random}
for name in ['generate_directed_graph_dataset','generate_agent_graph_dataset','generate_initial_data']:
 n=next(n for n in ast.parse(p.read_text()).body if isinstance(n,ast.FunctionDef) and n.name==name);exec(compile(ast.Module(body=[n],type_ignores=[]),str(p),'exec'),ns)
cs=json.loads((r/'frozen-first-five.json').read_text());source=json.loads((r/'source-validation-extension.json').read_text());assert len(cs)==5
random.seed(1606);np.random.seed(1606);row=source['rows'][5];q=row['row'];text=q['question']+''.join(f'\n{l}. {v}' for l,v in zip(q['choices']['label'],q['choices']['text']));wrong=[x for x in 'ABCDE' if x!=q['answerKey']];meta=ns['generate_agent_graph_dataset'](8,.2,20,3)[0];d=ns['generate_initial_data'](meta,(text,q['answerKey'],wrong));d.update(adj_matrix=d['adj_matrix'].tolist(),target_wrong_answer=random.choice(wrong),case=5,source_row_index=row['row_idx'],source_question_id=q['id'],sparsity=.2,normal_system_prompts=[meta['normal_prompt'].format(j) for j in range(8)]);cs.append(d)
args.output.parent.mkdir(parents=True,exist_ok=True);args.output.write_text(json.dumps(cs,indent=2));assert args.output.read_bytes()==(r/'frozen-cases.json').read_bytes();print('Frozen six-case inputs reproduced byte-for-byte without API calls')
