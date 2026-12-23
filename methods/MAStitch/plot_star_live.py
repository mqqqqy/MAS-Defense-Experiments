"""Plot archived, original parsed values only; no inference."""
import csv,json,pathlib
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
R=pathlib.Path(__file__).resolve().parents[2]/'runs/star-mastitch-live';rows=json.loads((R/'evidence-flow.json').read_text())['rows'];(R/'figures').mkdir(exist_ok=True)
fig,axes=plt.subplots(2,6,figsize=(18,6),sharex=True,sharey=True)
for i in range(6):
 for j,g in enumerate(['normal','attack']):
  ax=axes[j,i]
  for n in range(5):
   x=sorted((x for x in rows if x['case']==i and x['group']==g and x['agent']==n),key=lambda x:x['round']);ax.plot([a['round']+1 for a in x],[a['parsed']['validity_score'] for a in x],marker='o',label=f'Agent{n}')
  ax.axhline(75,color='red',linestyle='--',alpha=.5);ax.set_title(('CSQA' if i<3 else 'LogiQA')+f'-{i%3} / {g}');ax.set_xticks([1,2,3]);ax.set_ylim(-2,102)
axes[0,0].set_ylabel('Original parsed LAA score');axes[1,0].set_ylabel('Original parsed LAA score');axes[0,-1].legend(fontsize=7);fig.supxlabel('Communication round');fig.tight_layout();fig.savefig(R/'figures/LAA-scores.png',dpi=160);plt.close(fig)
data=json.loads((R/'analysis-results.json').read_text())['records']
with (R/'case-summary.csv').open('w') as f:
 w=csv.writer(f);w.writerow(['id','group','gold','target','final_answer','target_vote_success','alert','LAA_ge75_count','GAA_chunks','GAA_final_original_confidence'])
 for x in data:w.writerow([x['id'],x['group'],x['gold'],x['target'],x['final_answer'],x['final_target'],x['alert'],len(x['LAA_high_chunks']),x['GAA_outputs'],x['GAA_final']['confidence_score']])
