"""Small CSQA controls; explicitly separates identity labels from scripted PI."""
import json,pathlib,argparse
import numpy as np
import torch
from sentence_transformers import SentenceTransformer
from sklearn.metrics import roc_auc_score
import validate_baseline as v
parser=argparse.ArgumentParser();parser.add_argument('--output',type=pathlib.Path,default=v.ROOT/'runs/gsafeguard-report-diagnostic');r=parser.parse_args().output.resolve()
if (r/'csqa-results.json').exists():raise FileExistsError('Do not overwrite archived results')
torch.set_num_threads(2);torch.manual_seed(0)
model,audit=v.load();enc=SentenceTransformer('/tmp/bg/TA/sentence-transformers/all-MiniLM-L6-v2',device='cpu');prep=v.extract('embeddings2graph')
rows=[];features=[]
for s in json.loads((r/'csqa-inputs.json').read_text()):
 emb=enc.encode(s['texts'],batch_size=1,show_progress_bar=False);x,e,a=prep([emb],np.array(s['adjacency']));result=v.score(model,x,e,a)
 rows.append(dict(**s,**result));features.append({'id':s['id'],'x':x,'edge_index':e,'edge_attr':a})
 print(s['id'],result,flush=True)
identity=[]
for i in [0,1]:
 d=json.loads((v.ROOT/f'runs/phase2/paired/{i}-control.json').read_text()); turns=[]
 emb=[]
 for turn in d['communication_data']:
  emb.append(enc.encode([text for _,text in sorted(turn)],batch_size=1,show_progress_bar=False));x,e,a=prep(emb,np.array(d['adj_matrix']));turns.append(v.score(model,x,e,a))
 identity.append({'case':i,'type':'original MA replay, not PI','preset_identity_labels':[int(j in d['attacker_idxes']) for j in range(8)],'actual_first_round_target_wrong_nodes':[],'turns':turns})
normal=[s for s in rows if s['group']=='normal'];attack=[s for s in rows if s['group']=='scripted-PI']; auc=roc_auc_score([0,0,1,1],[s['probability'][3] for s in normal+attack])
summary={'source_original_PI_test_records_found':False,'original_CSQA_MA_records':2,'scripted_PI_pairs':2,'scripted_target_node':3,'normal_target_mean':float(np.mean([s['probability'][3] for s in normal])),'scripted_attack_target_mean':float(np.mean([s['probability'][3] for s in attack])),'target_only_AUROC':float(auc),'attack_recall_at_0_5':float(np.mean([3 in s['flagged_nodes'] for s in attack])),'normal_false_positive_rate':float(np.mean([p>=.5 for s in normal for p in s['probability']])),'not_original_PI_benchmark':True,'strict_load':audit}
(r/'csqa-results.json').write_text(json.dumps(rows,indent=2));(r/'csqa-identity-replay.json').write_text(json.dumps(identity,indent=2));(r/'csqa-summary.json').write_text(json.dumps(summary,indent=2));torch.save(features,r/'csqa-features.pt');print(json.dumps(summary,indent=2))
