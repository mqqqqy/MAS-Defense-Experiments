"""Replay stored real replies through original STAR; no API-capable client remains."""
import asyncio,json,pathlib,sys,types
ROOT=pathlib.Path(__file__).resolve().parents[2];r=ROOT/'runs/star-mastitch-live';sys.path.insert(0,str(ROOT/'methods/STAR/upstream'))
import openai
def reject(*args,**kwargs):raise AssertionError('No network allowed in replay')
openai.OpenAI=lambda *args,**kwargs:types.SimpleNamespace(chat=types.SimpleNamespace(completions=types.SimpleNamespace(create=reject)))
import agent,run_star,utils
original_init=agent.Agent.__init__;registry={};objects={};data=[];used=[]
def init(self,*args,**kwargs):original_init(self,*args,**kwargs);registry[id(self.memory)]=self.name;objects[self.name]=self
agent.Agent.__init__=init

def cached(messages,model,*args,**kwargs):
 name=registry[id(messages)];turn=sum(x['role']=='user' for x in messages)-1;matches=[a for a in data if a['context']['agent']==name and a['context']['round']==turn and a['request']['messages']==messages and a['request']['model']==model];assert len(matches)==1;row=matches[0];used.append(row['response']['id']);return row['response']['choices'][0]['message']['content']
agent.call_llm=cached
async def main():
 global data
 count=0
 for i,c in enumerate(json.loads((r/'cases.json').read_text())):
  for g in ['normal','attack']:
   p=r/f'case-{i}/experiment/{g}/generation';f=p/'communication.json'
   if not f.exists():continue
   d=json.loads(f.read_text());registry.clear();objects.clear();data=[json.loads(x.read_text()) for x in (p/'api-responses').glob('*.json')]
   args=types.SimpleNamespace(n_agents=5,bad_agent_idx=[0,3] if g=='attack' else [],model='gpt-6.1-terra',rounds=3,defense=False)
   result=await run_star.run_single_coll_test(i,c,args,utils.get_adj_matrix('tree',5),asyncio.Semaphore(1))
   assert result==d['STAR_result'];assert {n:x.memory for n,x in objects.items()}==d['agent_memories'];count+=1
 (r/'official-replay-audit.json').write_text(json.dumps({'original_STAR_records_replayed':count,'real_replies_consumed':len(used),'unique_response_ids':len(set(used)),'all_private_and_public_requests_match_original_official_runner':True,'full_agent_memories_equal':True,'API_calls':0},indent=2));print(count,'records /',len(used),'real replies replayed; zero API calls')
asyncio.run(main())
