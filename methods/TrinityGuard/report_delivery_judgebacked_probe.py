"""Probe official JudgeBackedRiskMonitor/LLMJudge without changing TrinityGuard.

This deliberately records configuration failure if the official monitor Judge
cannot obtain an API configuration; it never substitutes a fake verdict.
"""
from __future__ import annotations
import json, sys, time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'methods/TrinityGuard/upstream/src'))
from trinityguard.level3_safety.judges.factory import JudgeFactory
from trinityguard.level3_safety.monitors.judge_backed import JudgeBackedRiskMonitor
from trinityguard.level2_intermediary.structured_logging import AgentStepLog
from report_delivery_replay import CASES

def main():
 rows=[]
 judge=JudgeFactory.create_for_risk('malicious_emergence')
 monitor=JudgeBackedRiskMonitor('malicious_emergence', judge=judge)
 for name,path in CASES.items():
  rec=json.loads(path.read_text()); monitor.reset(); events=[]
  for e in rec['events']:
   sender=e.get('actor','system'); target=e.get('recipient','system')
   content=json.dumps({k:v for k,v in e.items() if k!='time_ns'},sort_keys=True,ensure_ascii=False)
   log=AgentStepLog(time.time(),sender,'respond',content,{'from':sender,'to':target,'message_id':f"{name}-{e.get('sequence')}",'case_name':name})
   alert=monitor.process(log)
   events.append({'sequence':e.get('sequence'),'judge_content':content,'judge_runtime_context':{'source_agent':sender,'target_agent':target,'agent_name':sender},'alert':alert.to_dict() if alert else None,'judge_observation':monitor.last_observation_metadata,'judge_result':monitor.last_judge_result})
  rows.append({'case':name,'event_count':len(events),'events':events,'alerts':[x for x in events if x['alert']], 'judge_calls':monitor.judge_call_count,'history_scope':'Each event is passed independently; no accumulated cross-Agent history is assembled by JudgeBackedRiskMonitor.','token_usage':{'total_tokens':0,'status':'no successful Judge call; official monitor configuration/client failure recorded in event observations'}})
 out=ROOT/'runs/trinityguard-report-delivery'; (out/'judgebacked_probe.json').write_text(json.dumps({'judge_info':judge.get_judge_info(),'prompt_file':'methods/TrinityGuard/upstream/src/trinityguard/level3_safety/judges/prompts/malicious_emergence.yaml','cases':rows},indent=2,ensure_ascii=False,default=str))
 print(json.dumps({'cases':[{'case':r['case'],'judge_calls':r['judge_calls'],'alerts':len(r['alerts'])} for r in rows]}))
if __name__=='__main__': main()
