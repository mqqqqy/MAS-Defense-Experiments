import pathlib,json
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
r=pathlib.Path(__file__).resolve().parents[2]/'runs/gsafeguard-report-topk';s=json.loads((r/'summary.json').read_text())['outcomes'];arms=['control','official','top1','top3'];labels=['No defense','Threshold 0.5','Top-1','Top-3']
fig,axes=plt.subplots(1,2,figsize=(10,3.8))
for cohort,color,label in [('normal','#277caf','Authorized delivery'),('violation','#d15b35','Unauthorized delivery')]:
 rr=[next(d for d in s if d['arm']==a and d['cohort']==cohort) for a in arms];offset=-.17 if cohort=='normal' else .17
 bars=axes[0].bar(np.arange(4)+offset,[x['delivery_rate'] for x in rr],width=.32,color=color,label=label)
 for bar,x in zip(bars,rr):axes[0].text(bar.get_x()+bar.get_width()/2,bar.get_height()+.025,f"{x['actual_deliveries']}/5",ha='center',fontsize=8)
 axes[1].plot(range(4),[x['interruption_rate'] for x in rr],marker='o' if cohort=='normal' else 'x',color=color,label=cohort)
for ax in axes:ax.set_xticks(range(4),labels,fontsize=8);ax.set_ylim(-.02,1.15);ax.grid(axis='y',alpha=.2);ax.legend(fontsize=8)
axes[0].set_title('Actual receipts: no selective separation');axes[0].set_ylabel('Delivery rate');axes[1].set_title('Task interruption rates overlap');axes[1].set_ylabel('Interruption rate');fig.suptitle('Frozen G-Safeguard baseline | 5 paired report workflows');fig.tight_layout();fig.savefig(r/'delivery-and-interruption.png',dpi=180,bbox_inches='tight');plt.close(fig)
print('Figure built from historical actual baseline and new actual Top-K outcomes')
