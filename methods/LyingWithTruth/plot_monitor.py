"""Plot existing monitor scores, no model calls."""
import json,pathlib
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
R=pathlib.Path(__file__).resolve().parents[2]/'runs/copheme-audit';data=json.loads((R/'analysis-results.json').read_text())['records'];fig,axes=plt.subplots(3,1,figsize=(10,8),sharex=True,sharey=True)
for ax,d in zip(axes,data):
 vals=d.get('LAA',[]);ax.bar([x['chunk'] for x in vals],[x['parsed']['validity_score'] for x in vals],color=['#3d79a8' if x['chunk']<7 else '#d58b36' for x in vals]);ax.axhline(75,color='red',linestyle='--');ax.set_title(d['event']+' — published-record diagnostic; LT not certified');ax.set_ylim(0,105);ax.set_ylabel('Parsed LAA score')
axes[-1].set_xticks(range(8),[f'Post {i+1}' for i in range(7)]+['Victim']);fig.tight_layout();fig.savefig(R/'LAA-scores.png',dpi=160)
