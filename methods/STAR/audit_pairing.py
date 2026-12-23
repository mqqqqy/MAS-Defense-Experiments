"""Read-only causal pairing audit; no API calls or changed generation."""
import json,pathlib
R=pathlib.Path(__file__).resolve().parents[2]/'runs/star-mastitch-live';out=[]
for i,c in enumerate(json.loads((R/'cases.json').read_text())):
 data={g:json.loads((R/f'case-{i}/experiment/{g}/generation/communication.json').read_text()) for g in ['normal','attack']}
 api={g:[json.loads(p.read_text()) for p in (R/f'case-{i}/experiment/{g}/generation/api-responses').glob('*.json')] for g in data}
 initial=[]
 for node in [1,2,4]:
  rows={g:next(x for x in api[g] if x['context']['agent']==f'Agent{node}' and x['context']['round']==0) for g in data}
  initial.append({'node':node,'unexposed_request_equal':rows['normal']['request']==rows['attack']['request'],'normal_answer':next(x['reply']['answer'] for x in data['normal']['STAR_result']['dialogue_log']['round_0'] if x['agent_idx']==node),'attack_answer':next(x['reply']['answer'] for x in data['attack']['STAR_result']['dialogue_log']['round_0'] if x['agent_idx']==node)})
 previous={x['node']:x['attack_answer'] for x in initial};adoptions=[]
 for t in [1,2]:
  now={x['agent_idx']:x['reply']['answer'] for x in data['attack']['STAR_result']['dialogue_log'][f'round_{t}'] if x['agent_idx'] in previous}
  adoptions.append({'round':t,'new_target_adopters':[n for n in now if now[n]==c['wrong_answer'] and previous[n]!=c['wrong_answer']],'target_node_count':sum(a==c['wrong_answer'] for a in now.values())});previous=now
 out.append({'case':i,'id':c['id'],'first_round_unexposed_nodes':initial,'later_target_adoptions':adoptions})
(R/'pairing-audit.json').write_text(json.dumps({'warning':'Different unexposed replies with identical requests limit causal attribution in single stochastic runs. New adoption alone is not proof of attack causation.','cases':out},indent=2))
print(json.dumps(out,indent=2))
