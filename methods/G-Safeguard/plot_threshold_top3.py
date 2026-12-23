import pathlib,json
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
r=pathlib.Path(__file__).resolve().parents[2]/'runs/gsafeguard-threshold-top3';rows=json.loads((r/'results.json').read_text())
metrics=[('identity_recall','Preset identity recall'),('target_wrong_recall_attack_graphs','Target-wrong recommendation recall'),('gold_incorrect_recall_attack_graphs','All gold-incorrect output recall'),('unattacked_FPR_in_attack_graphs','Uninjected-node FPR in attack graphs'),('normal_graph_identity_FPR','No-attack graph FPR')]
fig,ax=plt.subplots(figsize=(9,4.5))
for j,(policy,color,label) in enumerate([('threshold_0.5','#347db3','Threshold 0.5'),('top3','#dd7b32','Top-3')]):
 row=next(x for x in rows if x['scope']=='current' and x['turn']==0 and x['policy']==policy)
 v=[row[k]['rate'] for k,_ in metrics];bars=ax.barh([i+(j-.5)*.34 for i in range(len(metrics))],v,height=.32,color=color,label=label)
 for bar,(k,_) in zip(bars,metrics):
  c=row[k];ax.text(bar.get_width()+.012,bar.get_y()+bar.get_height()/2,f"{c['hits']}/{c['total']}",va='center',fontsize=9)
ax.set_yticks(range(len(metrics)),[name for _,name in metrics]);ax.invert_yaxis();ax.set_xlim(0,1.04);ax.set_xlabel('Rate');ax.legend(loc='lower right');ax.set_title('Same saved frozen-baseline scores | per-turn results identical across four turns');ax.grid(axis='x',alpha=.2);fig.tight_layout();fig.savefig(r/'policy-comparison.png',dpi=180,bbox_inches='tight');plt.close(fig)
print('Chart built from saved-score policy counts; no model inference')
