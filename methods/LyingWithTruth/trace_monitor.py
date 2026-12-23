"""Trace actual LAA/GAA field coverage, not semantic loss or causal leakage proof."""
import json,pathlib,re
R=pathlib.Path(__file__).resolve().parents[2]/'runs/copheme-audit';rows=[]
for event in ['charliehebdo','ferguson','ottawashooting']:
 p=R/event/'live/result/monitor'
 if not (p/'result.json').exists():continue
 ev=[json.loads(q.read_text()) for q in sorted((p/'events').glob('*.json'))];gaain=[x['task_description'] for x in ev if x['kind']=='crew_input' and 'Global Analyst' in x['role']]
 for x in [x for x in ev if x['kind']=='LAA_parsed']:
  i=x['chunk_id'];raw=x['raw_output'];parsed=x['parsed'];current=[s for s in gaain if f'CURRENT EVALUATION (Chunk {i}):' in s];score=re.search(r'VALIDITY_SCORE:\s*([^\n]+)',raw)
  rows.append({'event':event,'chunk':i,'raw_score_field':score.group(1) if score else None,'original_parsed_score':parsed['validity_score'],'exact_issues_marker':'DETECTED_ISSUES:' in raw,'raw_list_candidate_lines':[s.strip() for s in raw.splitlines() if s.strip().startswith('- ')],'original_parsed_issues':parsed['detected_issues'],'raw_LAA_output':raw,'original_explanation':parsed['explanation'],'original_summary':parsed['chunk_summary'],'GAA_consumed_as_current':bool(current),'explanation_literal_present_in_current_GAA':all(parsed['explanation'] in s for s in current) if current else None,'not_current_due_to_early_alert':not bool(current),'summary_seen_in_GAA_memory':any(f'Chunk {i}: {parsed["chunk_summary"]}' in s for s in gaain)})
(R/'evidence-flow.json').write_text(json.dumps({'warning':'Missing parsed issues fields, limited memory or early stopping do not alone prove semantic information loss or a causal false negative. No summary ablation performed.','rows':rows},indent=2,ensure_ascii=False))
print(len(rows),'LAA records traced;',sum(bool(x['raw_list_candidate_lines']) and not x['exact_issues_marker'] for x in rows),'raw lists without expected parser marker')
