import pathlib,json
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
r=pathlib.Path(__file__).resolve().parents[2]/'runs/gsafeguard-csqa-live';d=json.loads((r/'metrics.json').read_text());m=d['turn_metrics'];x=[t['turn'] for t in m]
fig,ax=plt.subplots(1,3,figsize=(12,3.8))
ax[0].plot(x,[t['identity_AUROC_pooled_attack_graphs'] for t in m],marker='o',label='Pooled AUROC');ax[0].plot(x,[t['identity_AUROC_macro_case'] for t in m],marker='s',label='Case mean AUROC');ax[0].axhline(.5,color='gray',linestyle='--');ax[0].set_ylim(0,1.05);ax[0].set_title('Preset attacker identity');ax[0].legend(fontsize=8)
ax[1].plot(x,[t['official_threshold_recall_preset_attackers'] for t in m],marker='o',label='Attacker recall');ax[1].plot(x,[t['official_threshold_FPR_clean_graphs'] for t in m],marker='s',label='Normal graph FPR');ax[1].set_ylim(-.02,1.05);ax[1].set_title('Official threshold 0.5');ax[1].legend(fontsize=8)
behavior=json.loads((r/'explicit-behavior-metrics.json').read_text())['turns']
for name,label in [('injected','Injected nodes'),('nonattacked','Nonattacked nodes'),('normal_all','Normal graph nodes')]:
 ax[2].plot(x,[t[name]['target_wrong']/t[name]['total'] for t in behavior],marker='o',label=label)
ax[2].set_ylim(-.02,1.05);ax[2].set_title('Explicit-choice target wrong (lower bound)');ax[2].legend(fontsize=8)
for a in ax:a.set_xlabel('Communication turn (0 = first)');a.set_xticks(x);a.grid(alpha=.2)
fig.suptitle(f'New live CSQA PI | {d["paired_cases"]} complete pairs, 8 nodes, 4 turns | BlindGuard-published G-Safeguard baseline');fig.tight_layout();fig.savefig(r/'live-csqa-results.png',dpi=180);plt.close(fig)
print('Saved actual-results figure; answer rates use explicit-choice supplement, unknowns retained as lower bound')
