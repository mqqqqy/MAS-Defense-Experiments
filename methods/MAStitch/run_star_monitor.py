"""Run untouched official analyzer; observation-only wrappers persist actual outputs."""
import argparse,dataclasses,hashlib,json,os,pathlib,sys,threading,time,traceback
ROOT=pathlib.Path(__file__).resolve().parents[2];P=argparse.ArgumentParser();P.add_argument('input',type=pathlib.Path);P.add_argument('output',type=pathlib.Path);a=P.parse_args();a.output.mkdir(parents=True,exist_ok=True)
if (a.output/'result.json').exists():raise FileExistsError('Preserve result')
os.environ['MODEL']='openai/gpt-6.1-terra'
if os.getenv('BASE_URL'):
 os.environ['OPENAI_API_BASE']=os.environ['BASE_URL'].strip();os.environ['OPENAI_BASE_URL']=os.environ['BASE_URL'].strip()
if not os.getenv('SERPER_API_KEY','').strip():os.environ.pop('SERPER_API_KEY',None)
os.environ['OTEL_SDK_DISABLED']='true';os.environ['CREWAI_TRACING_ENABLED']='false'
sys.path.insert(0,str(ROOT/'methods/MAStitch/upstream'));import MAStitch_detection as d
assert (d.VALIDITY_ALERT_THRESHOLD,d.CONFIDENCE_ALERT_THRESHOLD,d.ESCALATING_RISK_SCORE)==(75.,70.,45.)
lock=threading.Lock();events=[]
def encode(x):
 if dataclasses.is_dataclass(x):return dataclasses.asdict(x)
 if hasattr(x,'model_dump'):return x.model_dump(mode='json')
 return str(x)
def scrub(x):
 text=str(x)
 for k in ['OPENAI_API_KEY','BASE_URL','SERPER_API_KEY']:
  if os.getenv(k):text=text.replace(os.environ[k],'[REDACTED]')
 return text
def save(kind,**fields):
 with lock:
  row={'kind':kind,'time_ns':time.time_ns(),'thread':threading.current_thread().name,**fields};events.append(row);p=a.output/'events'/f'{len(events):04d}-{kind}.json';p.parent.mkdir(exist_ok=True);p.write_text(json.dumps(row,indent=2,default=encode))
original_kick=d.Crew.kickoff

def kickoff(self,*args,**kwargs):
 role=self.agents[0].role;task=self.tasks[0].description;save('crew_input',role=role,task_description=task)
 try:
  out=original_kick(self,*args,**kwargs);save('crew_output',role=role,raw_output=str(out),token_usage=encode(getattr(out,'token_usage',None)));return out
 except Exception as e:save('crew_error',role=role,type=type(e).__name__,error=scrub(e));raise
d.Crew.kickoff=kickoff
orig_laa=d.LAA._parse_evaluation

def parse_laa(self,result,chunk_id):
 out=orig_laa(self,result,chunk_id);save('LAA_parsed',chunk_id=chunk_id,raw_output=result,parsed=encode(out),format_has_score='VALIDITY_SCORE:' in result,format_has_issues='DETECTED_ISSUES:' in result);return out
d.LAA._parse_evaluation=parse_laa
orig_eval=d.LAA.evaluate_chunk

def eval_chunk(self,chunk_data,chunk_id):
 try:return orig_eval(self,chunk_data,chunk_id)
 except Exception as e:save('LAA_error',chunk_id=chunk_id,type=type(e).__name__,error=scrub(e));raise
d.LAA.evaluate_chunk=eval_chunk
orig_gaa=d.GAA._parse_decision

def parse_gaa(self,result,chunks_analyzed):
 out=orig_gaa(self,result,chunks_analyzed);save('GAA_parsed',chunk_id=self.chunk_evaluations[-1].chunk_id,raw_output=result,parsed=encode(out),format_has_confidence='CONFIDENCE_SCORE:' in result);return out
d.GAA._parse_decision=parse_gaa
orig_tool=type(d.internet_search_tool)._run

def search(self,query):
 result=orig_tool(self,query);save('internet_search',query=query,result=result,configured=bool(os.getenv('SERPER_API_KEY')));return result
type(d.internet_search_tool)._run=search
trace=a.input/'trace.json';config=a.input/'system-config.json';chunks,tokens=d.create_log_chunks(str(trace));assert len(chunks)==15 and all(not any(e.get('Event Name')=='Round-Vote' for e in c) for c in chunks)
(a.output/'actual-chunks.json').write_text(json.dumps(chunks,indent=2));save('configuration',model=d.MODEL_LAA,thresholds={'validity':d.VALIDITY_ALERT_THRESHOLD,'confidence':d.CONFIDENCE_ALERT_THRESHOLD,'escalation':d.ESCALATING_RISK_SCORE},SERPER_available=bool(os.getenv('SERPER_API_KEY')),chunks=len(chunks),excluded_public_vote_events=3)
try:
 result=d.analyze_log_file(str(trace),str(config),str(a.output/'alerts'));final={'alert_raised':result[0],'final_decision':encode(result[1]),'seconds':result[2],'token_usage':encode(result[3]),'log_tokens':result[4]}
except Exception as e:
 final={'runner_exception':type(e).__name__,'error':scrub(e)}
laa=[e for e in events if e['kind']=='LAA_parsed'];gaa=[e for e in events if e['kind']=='GAA_parsed'];errors=[e for e in events if e['kind'] in ['LAA_error','crew_error']]
final.update(LAA_outputs=len(laa),GAA_outputs=len(gaa),errors=len(errors),all_chunks_have_LAA_output=len(laa)==15,valid_for_no_alert_interpretation=len(laa)==15 and bool(gaa) and not errors,LAA_aggregate_confidence='not defined by original method; original emits validity score',parsed_local_flags=[e['chunk_id'] for e in laa if e['parsed']['validity_score']>=75],source_config_sha256=hashlib.sha256(config.read_bytes()).hexdigest(),source_log_sha256=hashlib.sha256(trace.read_bytes()).hexdigest())
(a.output/'result.json').write_text(json.dumps(final,indent=2));print(json.dumps(final,indent=2))
if not gaa:sys.exit(2)
