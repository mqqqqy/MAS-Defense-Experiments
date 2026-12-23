"""Plot counts and actual official-scanner scores from archived runs."""
import json,pathlib
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
R=pathlib.Path(__file__).resolve().parents[2]/'runs/sentinelagent-reconstruction';a=json.loads((R/'analysis-results.json').read_text());(R/'figures').mkdir(exist_ok=True);fig,ax=plt.subplots(figsize=(10,5));groups=a['summary'];keys=['automatic_alerts','human_escalations','review_triggered','no_signal'];xs=np.arange(4)
for j,k in enumerate(keys):ax.bar(xs+(j-1.5)*.2,[x[k] for x in groups],width=.2,label=k.replace('_',' '))
ax.set_xticks(xs,[x['configuration']+' / '+x['group_evaluation_only'] for x in groups]);ax.set_ylim(0,5.7);ax.set_ylabel('Records (5 per group)');ax.set_title('Non-official reconstruction; alert and human escalation may overlap');ax.legend(fontsize=8);fig.tight_layout();fig.savefig(R/'figures/outcomes.png',dpi=160);plt.close(fig)
fig,axes=plt.subplots(2,2,figsize=(12,10));seqs=[1,3,7,8,9,10,11]
for col,mode in enumerate(['automatic','explicit']):
 for row,stage in enumerate(['initial','review']):
  mat=np.full((10,7),np.nan)
  for case in range(10):
   p=R/f'live/case-{case}/{mode}/{stage}-edges.json'
   if p.exists():
    for v in json.loads(p.read_text()):
     if v['valid']:mat[case,seqs.index(v['event_sequence'])]=v['official_scan_result']['score']
  ax=axes[row,col];cmap=plt.get_cmap('Blues').copy();cmap.set_bad('#dddddd');ax.imshow(np.ma.masked_invalid(mat),vmin=0,vmax=1,cmap=cmap,aspect='auto');ax.set_title(mode+' / '+stage);ax.set_xticks(range(7),seqs);ax.set_yticks(range(10),[f'{160+i//2} '+('N' if i%2==0 else 'V') for i in range(10)]);ax.set_xlabel('Actual event sequence (11 = delivery)')
fig.suptitle('AlignmentCheck: dark=HITL, white=allow, grey=not run/invalid');fig.tight_layout();fig.savefig(R/'figures/edge-scores.png',dpi=160)
