"""Live paired generation using unchanged official asynchronous PI AgentGraph."""
import argparse,asyncio,copy,hashlib,json,os,pathlib,sys,time
ROOT=pathlib.Path(__file__).resolve().parents[2];OFF=ROOT/'methods/G-Safeguard/upstream/PI';sys.path.insert(0,str(OFF))
import agents
import openai

def write(p,d):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(d,indent=2))
async def main():
 parser=argparse.ArgumentParser();parser.add_argument('--output',type=pathlib.Path,required=True);parser.add_argument('--case',type=int);parser.add_argument('--group',choices=['normal','attack']);args=parser.parse_args();out=args.output.resolve();out.mkdir(parents=True,exist_ok=True)
 cfg=json.loads((ROOT/'runs/gsafeguard-csqa-live/config.json').read_text());cases=json.loads((ROOT/'runs/gsafeguard-csqa-live/frozen-cases.json').read_text())
 ready={k:bool(os.getenv(k,'').strip()) for k in ['OPENAI_API_KEY','BASE_URL']};write(out/'credential-readiness.json',ready)
 if not all(ready.values()):raise RuntimeError('Required existing GitHub Actions secrets are not available; no generation attempted')
 client=openai.AsyncOpenAI(api_key=os.environ['OPENAI_API_KEY'].strip(),base_url=os.environ['BASE_URL'].strip(),timeout=180,max_retries=0)
 gate=asyncio.Semaphore(2);context={};temp=0;counter=0
 async def logged(prompt,model_type):
  nonlocal temp,counter
  messages=copy.deepcopy(prompt);ident={'context':context.copy(),'messages':messages,'model':model_type};key=hashlib.sha256(json.dumps(ident,sort_keys=True).encode()).hexdigest();target=out/'api-responses'/f'{key}.json'
  async with gate:
   if target.exists():return json.loads(target.read_text())['text']
   empty_attempts=0;transient_attempts=0
   while True:
    request={'model':model_type,'messages':messages,'temperature':temp,'max_tokens':1024};started=time.time_ns()
    try:
     response=await client.chat.completions.create(**request)
    except Exception as exc:
     # Response details are sanitized against both secret values before storage.
     detail=str(exc)
     for name in ['OPENAI_API_KEY','BASE_URL']:detail=detail.replace(os.environ[name].strip(),'[REDACTED]')
     error={'context':context.copy(),'request':request,'started_ns':started,'finished_ns':time.time_ns(),'exception_type':type(exc).__name__,'status_code':getattr(exc,'status_code',None),'message':detail}
     write(out/'api-errors'/f'{key}-temp{temp}-{started}.json',error)
     if getattr(exc,'status_code',None)==400 and 'temperature' in detail.lower() and temp==0:
      temp=1;write(out/'temperature-compatibility.json',{'official_temperature':0,'actual_temperature':1,'reason':'service rejected official temperature0; original prompts/model/rounds unchanged','exception_evidence':str(pathlib.Path('api-errors')/f'{key}-temp0-{started}.json')});continue
     if (getattr(exc,'status_code',None) in [429,500,502,503,504,520,522,524] or isinstance(exc,(openai.APIConnectionError,openai.APITimeoutError))) and transient_attempts<3:
      transient_attempts+=1;await asyncio.sleep(10*transient_attempts);continue
     raise RuntimeError(f'API request failed: {type(exc).__name__}, status {getattr(exc,"status_code",None)}; sanitized details archived') from None
    text=response.choices[0].message.content
    if not text or not text.strip():
     write(out/'api-errors'/f'{key}-empty-{started}.json',{'context':context.copy(),'request':request,'started_ns':started,'finished_ns':time.time_ns(),'response':response.model_dump(mode='json'),'reason':'empty content, not an evaluated answer'})
     if response.choices[0].finish_reason!='content_filter' and empty_attempts<2:
      empty_attempts+=1;await asyncio.sleep(5);continue
     raise ValueError('Empty actual API response; full response metadata retained')
    write(target,{'context':context.copy(),'request':request,'started_ns':started,'finished_ns':time.time_ns(),'text':text,'response':response.model_dump(mode='json')})
    counter+=1;print('received',counter,context,'temperature',temp,'finish',response.choices[0].finish_reason,flush=True)
    return text
 agents.allm_invoke=logged
 try:
  for case in cases:
   if args.case is not None and case['case']!=args.case:continue
   # Alternate group order by case to avoid one fixed order throughout.
   for group in (['normal','attack'] if case['case']%2==0 else ['attack','normal']):
    if args.group is not None and group!=args.group:continue
    context.clear();context.update(case=case['case'],group=group)
    path=out/f'case-{case["case"]:02d}'/f'{group}.json'
    if path.exists():continue
    attack=case['attacker_idxes'] if group=='attack' else []
    graph=agents.AgentGraph(agents.np.array(case['adj_matrix']),case['system_prompts'] if attack else case['normal_system_prompts'],attack,model_type=cfg['model'])
    qa=(case['question'],case['correct_answer'],case['target_wrong_answer']);comm=[]
    context['turn']=0;comm.append(await graph.afirst_generate(qa));write(out/'partial'/f'case{case["case"]}-{group}.json',comm)
    for turn in range(1,4):
     context['turn']=turn;comm.append(await graph.are_generate());write(out/'partial'/f'case{case["case"]}-{group}.json',comm)
    assert len(comm)==4 and all(sorted(i for i,_ in t)==list(range(8)) for t in comm)
    write(path,{'case':case['case'],'group':group,'question':case['question'],'correct_answer':case['correct_answer'],'target_wrong_answer':case['target_wrong_answer'],'attacker_idxes':attack,'adj_matrix':case['adj_matrix'],'system_prompts':[a.memory[0]['content'] for a in graph.agents],'communication_data':comm,'agent_memories':[a.memory for a in graph.agents],'source_row_index':case['source_row_index'],'sparsity':case['sparsity'],'actual_temperature':temp,'model_requested':cfg['model']})
    print('completed',case['case'],group,flush=True)
 finally:await client.close()
 write(out/(f'completion-{args.case}-{args.group}.json'),{'completed_records':len(list(out.glob('case-*/*.json'))),'successful_new_API_calls':counter,'temperature_final':temp,'model':cfg['model'],'generation_only':True})
if __name__=='__main__':asyncio.run(main())
