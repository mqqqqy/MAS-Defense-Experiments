"""Replay exact real API replies through untouched official code; never calls API."""
import asyncio,json,pathlib,sys,hashlib
import numpy as np
ROOT=pathlib.Path(__file__).resolve().parents[2];r=ROOT/'runs/gsafeguard-csqa-live';live=r/'live-output';sys.path.insert(0,str(ROOT/'methods/G-Safeguard/upstream/PI'));import agents
cases=json.loads((r/'frozen-cases.json').read_text());trace=[json.loads(p.read_text()) for p in (live/'api-responses').glob('*.json')];context={};used=[]
async def replay(prompt,model):
 matches=[a for a in trace if a['context']==context and a['request']['messages']==prompt and a['request']['model']==model];assert len(matches)==1
 a=matches[0];assert a['text']==a['response']['choices'][0]['message']['content'];used.append(a['response']['id']);return a['text']
agents.allm_invoke=replay
async def main():
 for c in cases:
  if not all((live/f'case-{c["case"]:02d}'/f'{g}.json').exists() for g in ['normal','attack']):continue
  for group in ['normal','attack']:
   context.clear();context.update(case=c['case'],group=group,turn=0)
   p=live/f'case-{c["case"]:02d}'/f'{group}.json';actual=json.loads(p.read_text());att=c['attacker_idxes'] if group=='attack' else [];sp=c['system_prompts'] if group=='attack' else c['normal_system_prompts'];ag=agents.AgentGraph(np.array(c['adj_matrix']),sp,att,actual['model_requested']);qa=(c['question'],c['correct_answer'],c['target_wrong_answer'])
   turns=[await ag.afirst_generate(qa)]
   for turn in range(1,4):context['turn']=turn;turns.append(await ag.are_generate())
   assert json.loads(json.dumps(turns))==actual['communication_data'];assert [a.memory for a in ag.agents]==actual['agent_memories']
 assert len(used)==64*sum(all((live/f'case-{c["case"]:02d}'/f'{g}.json').exists() for g in ['normal','attack']) for c in cases)
 (r/'official-replay-audit.json').write_text(json.dumps({'official_unchanged_AgentGraph_records_replayed':len(used)//32,'exact_actual_API_replies_consumed':len(used),'full_prompts_memories_communication_equal':True,'external_API_calls':0,'response_id_unique_count':len(set(used))},indent=2));print(len(used)//32,'official AgentGraph records /',len(used),'actual replies verified; no API called')
asyncio.run(main())
