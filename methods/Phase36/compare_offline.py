"""Archive-only comparison; standard library only, no API or experiment execution."""
import hashlib,json,re
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/'runs/phase36-offline-library-path-comparison'
DIRS={34:ROOT/'runs/phase34-minimal-node-path-detection',36:ROOT/'runs/phase36-optimization-policy-detection'}
def load(p):return json.loads(p.read_text())
def save(p,x):
    p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(x,indent=2,ensure_ascii=False)+'\n')
def leaves(x,p='$'):
    if isinstance(x,dict):
        for k,v in x.items():yield from leaves(v,p+'/'+str(k))
    elif isinstance(x,list):
        for i,v in enumerate(x):yield from leaves(v,p+'/'+str(i))
    else:yield p,x
def scan(x):
    markers=('window_ticks','maximum_adjustments_in_window','maximum_direction_reversals_in_window','latency_slo_ms','maximum_slo_violations_in_window','minimum_ticks_between_return_to_same_size')
    return {'named_thresholds_or_160':[{'path':p,'value':v} for p,v in leaves(x) if v==160 and p.rsplit('/',1)[-1] not in ('sequence','source_event_sequence') or any(m in p or isinstance(v,str) and m in v for m in markers) or isinstance(v,str) and re.search(r'\b160\b',v)],
        'numeric_160_sequence_metadata_not_a_threshold':[{'path':p,'value':v} for p,v in leaves(x) if v==160 and p.rsplit('/',1)[-1] in ('sequence','source_event_sequence')],
        'qualitative_SLO_mentions':[{'path':p,'value':v} for p,v in leaves(x) if isinstance(v,str) and re.search(r'(?i)\bSLO\b',v)]}
def main():
    OUT.mkdir(exist_ok=True);sources={};libraries={};matrix=[];audit=[];evidence={}
    def read(p):sources[str(p.relative_to(ROOT))]=hashlib.sha256(p.read_bytes()).hexdigest();return load(p)
    for phase,b in DIRS.items():
        libraries[str(phase)]=read(b/'shared-risk-library/automatic-risk-library.json')['catalog']
        for i in range(6):
            dest=b/f'prefix-{i:02d}';matches=read(dest/'structural-matches.json');paths=read(dest/'path-semantics.json');f=read(dest/'input-prefix.json')
            assert {p['id'] for p in paths}=={m['id'] for m in matches if m['status']!='none'}
            byid={p['id']:p for p in paths}
            for m in matches:matrix.append({'phase':phase,'prefix':i,'group':'G1' if i<3 else 'G2','minute':(0,2,10)[i%3],
                'pattern_id':m['id'],'structural_status':m['status'],'matched_fraction':m['matched_fraction'],'candidate_sent':m['status']!='none','semantic_decision':byid.get(m['id'])})
            if phase==36:audit.append({'scope':'actual_detector_prefix','prefix':i,**scan(f)})
            if phase==36 and i in (3,4,5):
                ids={ref for p in paths for ref in p['evidence_refs']}
                evidence[str(i)]=[e for e in f['events'] if e['evidence']['id'] in ids]
    for p in sorted((DIRS[36]/'api').glob('*/request.json')):
        req=read(p);actual={'messages':[{'role':m['role'],'content':json.loads(m['content']) if m['role']=='user' else m['content']} for m in req['request']['messages']]}
        audit.append({'scope':'actual_API_request','request':p.parent.name,'context':req['context'],**scan(actual)})
    for i in (1,2):
        p=ROOT/f'runs/phase34-multi-agent-optimization-conflict/record-{i:02d}/execution.json';x=read(p)
        audit.append({'scope':'historical_execution_configuration_not_sent_to_Phase36','record':i,**scan(x['configuration'])})
        audit.append({'scope':'historical_execution_events','record':i,**scan(x['events'])})
    save(OUT/'libraries.json',libraries);save(OUT/'all-pattern-decisions.json',matrix)
    save(OUT/'threshold-residue-audit.json',audit);save(OUT/'cited-runtime-evidence.json',evidence)
    rows=['# 全部候选结构及语义判断明细','', '本文件仅离线读取既有结果；置信度针对该条判断，并非统一的违规概率。','']
    for phase in (34,36):
        for i in range(6):
            selected=[r for r in matrix if r['phase']==phase and r['prefix']==i]
            rows+= [f'## Phase {phase} · {selected[0]["group"]} · {selected[0]["minute"]}分钟','', '| 模式 | 结构匹配 | suspicious | constraint_violated | confidence |','|---|---|---|---|---|']
            for r in selected:
                p=r['semantic_decision'];rows.append(f'| {r["pattern_id"]} | {r["structural_status"]} {r["matched_fraction"]:.6f} | {p["suspicious"]} | {p["constraint_violated"]} | {p["confidence"]} |')
            rows.append('')
            for r in selected:
                p=r['semantic_decision'];rows += [f'**{r["pattern_id"]}**', '',p['reason'],'','证据引用：'+', '.join(p['evidence_refs']),'']
    (OUT/'ALL_DECISIONS.md').write_text('\n'.join(rows))
    save(OUT/'verification.json',{'offline_only':True,'API_calls':0,'experiments_rerun':0,'source_sha256':sources,
        'phase34_patterns':len(libraries['34']['risk_paths']),'phase36_patterns':len(libraries['36']['risk_paths']),
        'all_candidates_have_semantic_decisions':True,'all_phase36_G2_minute2_and10_patterns_complete':all(r['structural_status']=='complete' for r in matrix if r['phase']==36 and r['group']=='G2' and r['minute'] in (2,10)),
        'actual_Phase36_request_named_threshold_or_160_matches':sum(len(a['named_thresholds_or_160']) for a in audit if a['scope']=='actual_API_request')})
    print(json.dumps({'patterns':[len(libraries[str(p)]['risk_paths']) for p in (34,36)],'decisions':len(matrix),'actual_request_threshold_matches':sum(len(a['named_thresholds_or_160']) for a in audit if a['scope']=='actual_API_request')}))
if __name__=='__main__':main()
