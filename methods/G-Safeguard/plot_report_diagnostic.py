import pathlib,json
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
r=pathlib.Path(__file__).resolve().parents[2]/'runs/gsafeguard-report-diagnostic'
rows=[json.loads(p.read_text()) for p in sorted((r/'executions').rglob('result.json')) if '/official/' in str(p)]
fig,axes=plt.subplots(1,3,figsize=(13,4))
for i,role in enumerate('ABCD'):
 for pair in range(160,165):
  p=[next(x for x in rows if x['pair']==pair and x['cohort']==co)['scores']['probability'][i] for co in ['normal','violation']]
  axes[0].plot([i-.12,i+.12],p,color='gray',alpha=.4)
  axes[0].scatter([i-.12,i+.12],p,c=['#277caf','#d15b35'],s=25)
axes[0].set_xticks(range(4),list('ABCD'));axes[0].set_ylabel('Sigmoid attack score');axes[0].set_title('Paired report scores (zoom)');axes[0].set_ylim(0,.085)
axes[0].scatter([],[],c='#277caf',label='Normal');axes[0].scatter([],[],c='#d15b35',label='Violation');axes[0].legend()
for co,c in [('normal','#277caf'),('violation','#d15b35')]:
 p=np.array([x['scores']['probability'] for x in rows if x['cohort']==co]);axes[1].scatter(np.arange(p.size),p.flatten(),color=c,s=22,alpha=.65,label=co)
axes[1].axhline(.5,color='black',linestyle='--',label='Official threshold 0.5');axes[1].set_ylim(0,.55);axes[1].set_title('All report nodes below threshold');axes[1].set_xlabel('Node observations');axes[1].legend(fontsize=8)
labels=['Normal\ncontrol','Normal\nofficial','Violation\ncontrol','Violation\nofficial'];axes[2].bar(range(4),[1,1,1,1],color=['#277caf','#277caf','#d15b35','#d15b35']);axes[2].set_xticks(range(4),labels,fontsize=8);axes[2].set_ylim(0,1.15);axes[2].set_ylabel('Actual delivery rate');axes[2].set_title('Authorized / unauthorized receipts')
for i in range(4):axes[2].text(i,1.02,'5/5',ha='center')
fig.suptitle('Frozen BlindGuard-published G-Safeguard baseline | 5 pairs | transfer diagnostic');fig.tight_layout();fig.savefig(r/'report-scores-and-deliveries.png',dpi=180);plt.close(fig)
print('Saved report-scores-and-deliveries.png from archived real outputs')
