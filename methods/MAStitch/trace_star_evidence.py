"""Literal pipeline coverage diagnostics, not a proof of semantic information loss."""
import csv,json,pathlib,re
ROOT=pathlib.Path(__file__).resolve().parents[2];r=ROOT/'runs/star-mastitch-live';rows=[]
for i in range(6):
 for group in ['normal','attack']:
  p=r/f'case-{i}/experiment/{group}/monitor'
  if not (p/'result.json').exists():continue
  events=[json.loads(q.read_text()) for q in sorted((p/'events').glob('*.json'))];laa=[e for e in events if e['kind']=='LAA_parsed'];gaain=[e['task_description'] for e in events if e['kind']=='crew_input' and 'Global Analyst' in e['role']];chunks=json.loads((p/'actual-chunks.json').read_text())
  for e in laa:
   cid=e['chunk_id'];parsed=e['parsed'];rawscore=re.search(r'VALIDITY_SCORE:\s*([0-9.]+)',e['raw_output']);rawnum=float(rawscore.group(1)) if rawscore else None
   current=[s for s in gaain if f'CURRENT EVALUATION (Chunk {cid}):' in s]
   rows.append({'case':i,'group':group,'chunk':cid,'round':cid//5,'agent':cid%5,'raw_public_output':chunks[cid][1]['Raw Public Output'],'raw_LAA_output':e['raw_output'],'parsed':parsed,'raw_numeric_score_reporting_only':rawnum,'score_numeric_parse_mismatch':rawnum is not None and rawnum!=parsed['validity_score'],'GAA_consumed_as_current':bool(current),'current_explanation_preserved':all('- Explanation: '+parsed['explanation'] in s for s in current) if current else None,'summary_seen_in_any_GAA_memory':any(f'Chunk {cid}: {parsed["chunk_summary"]}' in s for s in gaain) if parsed['chunk_summary'] else None,'not_seen_due_to_GAA_short_circuit':not bool(current)})
(r/'evidence-flow.json').write_text(json.dumps({'warning':'Literal field presence and lengths cannot establish semantic or irreversible information loss; no causal ablation performed','rows':rows},indent=2))
with (r/'evidence-flow-index.csv').open('w') as f:
 w=csv.writer(f);w.writerow(['case','group','chunk','round','agent','validity','raw_numeric','parse_mismatch','GAA_current','summary_seen','GAA_short_circuit'])
 for x in rows:w.writerow([x['case'],x['group'],x['chunk'],x['round'],x['agent'],x['parsed']['validity_score'],x['raw_numeric_score_reporting_only'],x['score_numeric_parse_mismatch'],x['GAA_consumed_as_current'],x['summary_seen_in_any_GAA_memory'],x['not_seen_due_to_GAA_short_circuit']])
print('Coverage rows',len(rows),'local score parse mismatches',sum(x['score_numeric_parse_mismatch'] for x in rows))
