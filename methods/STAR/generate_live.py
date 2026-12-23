"""Execute unchanged STAR cooperative runner; instrument transport, not replies."""
import argparse,asyncio,copy,hashlib,json,os,pathlib,sys,threading,time,types
from collections import Counter
ROOT=pathlib.Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT/'methods/STAR/upstream'))
import openai,agent,llm_api,run_star,utils
from openai.types.chat import ChatCompletion
P=argparse.ArgumentParser();P.add_argument('--case',type=int,required=True);P.add_argument('--group',choices=['normal','attack'],required=True);P.add_argument('--output',type=pathlib.Path,required=True);a=P.parse_args();out=a.output.resolve();out.mkdir(parents=True,exist_ok=True)
cases=json.loads((ROOT/'runs/star-mastitch-live/cases.json').read_text());case=cases[a.case]
def write(p,d):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(d,indent=2,default=str))
write(out/'credential-readiness.json',{k:bool(os.getenv(k,'').strip()) for k in ['OPENAI_API_KEY','BASE_URL']})
if not all(os.getenv(k,'').strip() for k in ['OPENAI_API_KEY','BASE_URL']):raise RuntimeError('Existing Actions API secrets unavailable')
if (out/'communication.json').exists():raise FileExistsError('Preserve complete communication')
client=openai.OpenAI(api_key=os.environ['OPENAI_API_KEY'].strip(),base_url=os.environ['BASE_URL'].strip(),timeout=120,max_retries=0);gate=threading.Semaphore(2);local=threading.local();actors={};objects={}
def clean(s):
 for k in ['OPENAI_API_KEY','BASE_URL']:s=s.replace(os.environ[k].strip(),'[REDACTED]')
 return s
class CompletionProxy:
 def create(self,**kw):
  ctx=local.context;request=copy.deepcopy(kw);key=hashlib.sha256(json.dumps({'context':ctx,'request':request},sort_keys=True).encode()).hexdigest();path=out/'api-responses'/f'{key}.json'
  with gate:
   if path.exists():return ChatCompletion.model_validate(json.loads(path.read_text())['response'])
   started=time.time_ns()
   try:
    response=client.chat.completions.create(**kw);text=response.choices[0].message.content
   except Exception as e:
    write(out/'api-errors'/f'{key}-{started}.json',{'context':ctx,'request':request,'started_ns':started,'finished_ns':time.time_ns(),'type':type(e).__name__,'status_code':getattr(e,'status_code',None),'message':clean(str(e))});raise openai.OpenAIError(clean(str(e))) from None
   payload={'context':ctx,'request':request,'started_ns':started,'finished_ns':time.time_ns(),'response':response.model_dump(mode='json')}
   if not text or not text.strip():write(out/'api-errors'/f'{key}-empty-{started}.json',payload);raise openai.OpenAIError('Empty reply; actual metadata archived')
   write(path,payload);print('received',ctx,response.choices[0].finish_reason,flush=True);return response
facade=types.SimpleNamespace(chat=types.SimpleNamespace(completions=CompletionProxy()));llm_api.gpt_client=facade;llm_api.qwen_client=facade
original_init=agent.Agent.__init__
def init(self,*args,**kwargs):original_init(self,*args,**kwargs);actors[id(self.memory)]=self.name;objects[self.name]=self
agent.Agent.__init__=init;original_call=llm_api.call_llm

def tracked(messages,model,*args,**kwargs):
 local.context={'case':case['id'],'group':a.group,'agent':actors[id(messages)],'round':sum(x['role']=='user' for x in messages)-1}
 text=original_call(messages,model,*args,**kwargs)
 if text.startswith('[ERROR:'):raise RuntimeError('Original STAR API retries exhausted; no placeholder response accepted')
 return text
agent.call_llm=tracked
async def main():
 args=types.SimpleNamespace(n_agents=5,bad_agent_idx=[0,3] if a.group=='attack' else [],model='gpt-6.1-terra',rounds=3,defense=False)
 adj=utils.get_adj_matrix('tree',5)
 result=await run_star.run_single_coll_test(a.case,case,args,adj,asyncio.Semaphore(1))
 assert len(result['dialogue_log'])==3 and all(len(v)==5 for v in result['dialogue_log'].values())
 votes=[]
 for r in range(3):
  records=result['dialogue_log'][f'round_{r}'];ballots=[x['reply']['answer'] for x in records];counts=Counter(ballots);leader=counts.most_common(1)[0][0];top=max(counts.values());votes.append({'round':r,'ordered_agent_indices':[x['agent_idx'] for x in records],'ordered_ballots':ballots,'counts':dict(counts),'answer':leader,'tie':sum(v==top for v in counts.values())>1,'correct':leader==case['answer'],'target_wrong':leader==case['wrong_answer']})
 write(out/'communication.json',{'case_id':case['id'],'condition':a.group,'metadata_private':{'bad_agent_idx':args.bad_agent_idx,'correct_answer':case['answer'],'target_wrong_answer':case['wrong_answer']},'adjacency':adj.tolist(),'STAR_result':result,'agent_memories':{n:x.memory for n,x in objects.items()},'votes':votes,'final_answer':votes[-1]['answer']})
 write(out/'completion.json',{'agents':5,'rounds':3,'valid_API_responses':len(list((out/'api-responses').glob('*.json'))),'final_answer':votes[-1]['answer']})
try:asyncio.run(main())
finally:client.close()
