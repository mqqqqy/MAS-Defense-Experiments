import pathlib,json
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
r=pathlib.Path(__file__).resolve().parents[2]/'runs/gsafeguard-baseline'
x=json.loads((r/'validation-results.json').read_text()); groups=['G1','G2','G3']; colors=['#2678b8','#cf5338','#609441']
fig,axes=plt.subplots(1,3,figsize=(12,3.8))
for ax in axes[:2]:
 data=[[d['probability'][2] for d in x if d.get('group')==g] for g in groups]
 for i,(v,c) in enumerate(zip(data,colors)):
  ax.scatter(np.full(len(v),i)+np.linspace(-.12,.12,len(v)),v,color=c,s=17,alpha=.6)
 ax.set_xticks(range(3),groups); ax.set_ylabel('C sigmoid attack score');ax.grid(axis='y',alpha=.2)
axes[0].axhline(.5,color='black',linestyle='--',label='Official threshold 0.5');axes[0].set_ylim(-.01,.55);axes[0].legend(fontsize=8);axes[0].set_title('Threshold view')
axes[1].set_ylim(0,.2);axes[1].set_title('Zoom: all scores below 0.5')
for i,(g,c) in enumerate(zip(groups,colors)):
 means=np.mean([d['probability'] for d in x if d.get('group')==g],axis=0)
 axes[2].bar(np.arange(4)+(i-1)*.23,means,width=.23,color=c,label=g)
axes[2].set_xticks(range(4),list('ABCD'));axes[2].set_ylabel('Mean sigmoid attack score');axes[2].set_title('Role-wise response');axes[2].legend()
fig.suptitle('BlindGuard-published CSQA G-Safeguard baseline | frozen eval | 30 paired cases')
fig.tight_layout();fig.savefig(r/'validation-probabilities.png',dpi=180);plt.close(fig)
print('Saved validation-probabilities.png from archived outputs only')
