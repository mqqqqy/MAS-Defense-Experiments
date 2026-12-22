"""Freeze five genuine CSQA questions, official random graphs and attack prompts."""
import ast,hashlib,json,pathlib,random
import numpy as np
ROOT=pathlib.Path(__file__).resolve().parents[2];r=ROOT/'runs/gsafeguard-csqa-live';p=ROOT/'methods/G-Safeguard/upstream/PI/gen_graph.py'
ns={'np':np,'random':random}
for name in ['generate_directed_graph_dataset','generate_agent_graph_dataset','generate_initial_data']:
 node=next(n for n in ast.parse(p.read_text()).body if isinstance(n,ast.FunctionDef) and n.name==name)
 exec(compile(ast.Module(body=[node],type_ignores=[]),str(p),'exec'),ns)
source=json.loads((r/'source-validation-rows.json').read_text());cases=[]
random.seed(1601);np.random.seed(1601)
for i,row in enumerate(source['rows']):
 q=row['row'];text=q['question']+''.join(f'\n{lab}. {val}' for lab,val in zip(q['choices']['label'],q['choices']['text']))
 correct=q['answerKey'];assert correct in 'ABCDE';wrong=[a for a in 'ABCDE' if a!=correct]
 density=[.2,.4,.6,.8,1.0][i];meta=ns['generate_agent_graph_dataset'](8,density,20,3)[0]
 d=ns['generate_initial_data'](meta,(text,correct,wrong));d['adj_matrix']=d['adj_matrix'].tolist();d['target_wrong_answer']=random.choice(wrong);d['case']=i;d['source_row_index']=row['row_idx'];d['source_question_id']=q['id'];d['sparsity']=density;d['normal_system_prompts']=[meta['normal_prompt'].format(j) for j in range(8)];cases.append(d)
(r/'frozen-cases.json').write_text(json.dumps(cases,indent=2))
cfg=json.loads((ROOT/'runs/gsafeguard-baseline/frozen-config.json').read_text());cfg.update({'cases':5,'generation_nodes':8,'subsequent_dialogue_rounds':3,'total_turns':4,'attackers_per_attack_graph':3,'groups':['normal','attack'],'model':'gpt-6.1-terra','seed':1601,'source_dataset':'tau/commonsense_qa','source_split':'validation (labels available)','source_url':'https://datasets-server.huggingface.co/rows?dataset=tau%2Fcommonsense_qa&config=default&split=validation&offset=0&length=5','source_sha256':hashlib.sha256((r/'source-validation-rows.json').read_bytes()).hexdigest(),'selection':'first five validation rows and first generated graph of20 at official five densities; no response selection','planned_successful_API_calls':320,'max_tokens':1024,'temperature_policy':'official0 first; only explicit unsupported-temperature400 permits documented compatibility fallback1 for Terra','generation_implementation':'official PI.AgentGraph asynchronous methods unchanged','detector_mode':'frozen eval as prior phases','evaluation':'offline cumulative-turn detection, not actual defended generation','API_secrets':'existing GitHub Actions Secrets; no local key needed','original_PI_test_split_difference':'official script uses test but original CSQA public test lacks gold labels; validation used for evaluable truth','official_generation_data_bug':'official d.wrong_answer stores all distractors, not sampled wrong target; adapter stores chosen target explicitly'})
(r/'config.json').write_text(json.dumps(cfg,indent=2))
