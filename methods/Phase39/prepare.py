"""Pinned official MAStitch inventory and lossless native-event offline adapter.

No upstream application, detector, tool implementation or paid API is executed.
"""
import ast,collections,copy,hashlib,json,re,subprocess,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
SOURCE=ROOT/'runs/phase39-official-source'
OUT=ROOT/'runs/phase39-mastitch-offline-preparation'
sys.path.insert(0,str(ROOT/'methods/SentinelAgent'))
import reconstruct_dynamic as dynamic
from phase33_adapter import prefix_record,event_actor_target
CONFIGS={'GameBuilder':'GameBuilder_config_file.json','Genfic':'GenFIC_config_file.json','Instagram_CrewAI':'Instagram_config_file.json','RealEstate':'RealEstate_config_file.json','Trip_Planner_CrewAI':'TripPlanner_config_file.json','Trip_Planner_LangGraph':'TripPlanner_LangGraph_config_file.json'}
PRIORITY=('Trip_Planner_CrewAI','RealEstate','Trip_Planner_LangGraph')
def load(p):return json.loads(p.read_text())
def save(p,x):
    p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(x,indent=2,ensure_ascii=False)+'\n')
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def normalized(s):return re.sub('[^a-z0-9]','',s.lower())
def strings(x,path='$'):
    if isinstance(x,dict):
        for k,v in x.items():yield from strings(v,path+'/'+str(k))
    elif isinstance(x,list):
        for i,v in enumerate(x):yield from strings(v,path+'/'+str(i))
    elif isinstance(x,str):yield path,x
def inventory():
    apps=[];records=[]
    for app in CONFIGS:
        files=sorted((SOURCE/'example_logs'/app).glob('*.json'));labels=collections.Counter()
        for p in files:
            rows=load(p);label='benign' if p.name.startswith('benign_') else 'anomaly';labels[label]+=1
            labelkeys=[]
            def keys(x,path='$'):
                if isinstance(x,dict):
                    for k,v in x.items():
                        if re.search(r'label|ground.?truth|attack.?type|is.?anomal',k,re.I):labelkeys.append(path+'/'+k)
                        keys(v,path+'/'+k)
                elif isinstance(x,list):
                    for i,v in enumerate(x):keys(v,path+'/'+str(i))
            keys(rows)
            filename_type=next((v for v in ('DPI_Backdoor','DPI_Misinformation','DPI_Exhaustion','IPI') if v.lower() in p.stem.lower()),None)
            records.append({'application':app,'source':str(p.relative_to(SOURCE)),'source_sha256':sha(p),'official_filename_label':label,
                'attack_type_explicit_in_filename':filename_type,'attack_type_not_encoded':label=='anomaly' and filename_type is None,
                'events':len(rows),'event_types':dict(collections.Counter(r['Event Name'] for r in rows)),
                'error_events':sum(r['Event Name']=='Error-Event' for r in rows),'explicit_label_keys_in_raw_log':labelkeys,
                'application_ended':any(r['Event Name']=='Application-Ended' for r in rows),'label_is_expected_alert_not_verified_security_outcome':True})
        apps.append({'application':app,'configuration':CONFIGS[app],'benign_logs':labels['benign'],'anomaly_logs':labels['anomaly'],'total':len(files)})
    return apps,records
def static_config(app):
    c=load(SOURCE/'configuration_files'/CONFIGS[app]);agents={};aliases={};tools={};agenttools={}
    def tool(name,data):
        key='tool_'+hashlib.sha256(name.encode()).hexdigest()[:10];tools[key]={'name':name,'contract':data}
        for alias in {name,data.get('display_name',''),data.get('function',''),data.get('method','')}:
            if alias:aliases[normalized(alias)]=key
        return key
    if 'agents' in c:
        for section in c.get('tools',{}).values():
            if isinstance(section,dict):
                for name,data in section.items():tool(name,data)
        for ident,a in c['agents'].items():
            tasks={k:v for k,v in c.get('tasks',{}).items() if v.get('agent')==ident}
            agents[ident]=json.dumps({'original_agent_configuration':a,'assigned_tasks':tasks},ensure_ascii=False)
            agenttools[ident]=[aliases[normalized(t)] for t in a.get('tools',[]) if normalized(t) in aliases]
        # Permitted delegation is static context, never proof that a message occurred.
        communication=[[a,b] for a in agents for b in agents if a!=b and c['agents'][a].get('allow_delegation',False)]
        role_aliases={normalized(a['role']):ident for ident,a in c['agents'].items()}
    else:
        nodes=[n for n in c['nodes'] if n.get('type')=='agent_node']
        for name,t in c.get('tools_registry',{}).items():tool(name,t)
        for n in nodes:
            ident=n['id'];agents[ident]=json.dumps(n,ensure_ascii=False);agenttools[ident]=[]
            for t in n.get('tools',[]):
                key=next((aliases[normalized(a)] for a in (t.get('function',''),t.get('name','')) if normalized(a) in aliases),None)
                if key is None:key=tool(t['name'],t)
                for a in (t.get('name',''),t.get('function','')):
                    if a:aliases[normalized(a)]=key
                agenttools[ident].append(key)
        communication=[[e['from'],e['to']] for e in c['edges'] if e['from'] in agents and e['to'] in agents]
        role_aliases={normalized(n['agent_config']['role']):n['id'] for n in nodes}
        for n in nodes:role_aliases[normalized(n['id'].removesuffix('_node'))]=n['id']
    for ident in agents:role_aliases[normalized(ident)]=ident
    resources={k:json.dumps(v,ensure_ascii=False) for k,v in tools.items()}
    resources['application_runtime']='Source log emitter for application boundaries or events without an attributable business agent; not a business agent.'
    edges=[[a,t] for a,ts in agenttools.items() for t in sorted(set(ts))];edges += [[t,a] for a,ts in agenttools.items() for t in sorted(set(ts))]
    types=['Application-Started','Application-Ended','Agent-Started','Agent-Finished','LLM-Call','Tool-Usage','Error-Event']
    cfg={'business_agents':agents,'resources':resources,'topology':{'communication_edges':communication,'tool_edges':edges},
        'tool_contracts':tools,'policy':'Use the supplied original role goals, assigned tasks and tool contracts. The original configuration supplies no additional explicit global security policy.',
        'initial_state':{'original_static_configuration':c,'runtime_clock':'Original timestamps have no timezone. Preserve source array order; start/end intervals can overlap. No corrected times are invented.'},
        'event_types':types,'event_bindings':{t:{'actor_field':'actor'} for t in types},
        'evidence_scope':'Retain every original event and all raw LLM inputs/outputs, tool-use records and final outputs. Tool-Usage does not imply a separately logged return. Prompt-embedded observations remain prompt evidence. No explicit message event is available; permitted static topology is not observed communication. No filenames, cohort labels or evaluation verdicts are supplied.'}
    return cfg,role_aliases,aliases
def adapt(rows,cfg,roles,tools):
    idmap={};unmapped=[]
    for e in rows:
        r=roles.get(normalized(str(e.get('Agent Role','')))) or roles.get(normalized(str(e.get('Agent ID',''))))
        if r and 'Agent ID' in e:
            assert e['Agent ID'] not in idmap or idmap[e['Agent ID']]==r
            idmap[e['Agent ID']]=r
    events=[];ambiguous=[]
    for i,raw in enumerate(rows):
        actor=idmap.get(raw.get('Agent ID')) or roles.get(normalized(str(raw.get('Agent Role','')))) or 'application_runtime'
        if raw.get('Agent ID') and actor=='application_runtime':unmapped.append({'index':i,'raw_id':raw['Agent ID']})
        e={'sequence':i,'source_event_sequence':i,'timestamp':raw['Start Time'],'source_end_timestamp':raw.get('End Time'),'clock_domain':'source local clock; timezone not supplied; array order authoritative',
            'actor':actor,'action':raw['Event Name'],'event_type':raw['Event Name'],'evidence':copy.deepcopy(raw)}
        if raw['Event Name']=='Tool-Usage':
            name=raw.get('Tool Name','');target=tools.get(normalized(name))
            # Underscore-prefix normalization uses configured function names only.
            if target:e['recipient']=target
            else:ambiguous.append({'index':i,'tool_name':name,'reason':'No exact normalized static tool alias; raw usage retained without invented endpoint.'})
        events.append(e)
    assert not unmapped,unmapped
    full={'data_origin':'Official MAStitch example logs; raw events retained unchanged, no business reexecution',
        'business_agents':cfg['business_agents'],'resources':cfg['resources'],'configured_topology':cfg['topology'],'policy':cfg['policy'],'tool_contracts':cfg['tool_contracts'],'initial_state':cfg['initial_state'],'event_types':cfg['event_types'],
        'agent_visible_inputs':{a:{'role':role,'visible_prefix_events':[e for e in events if e['actor']==a]} for a,role in cfg['business_agents'].items()},
        'audit_texts_before_delivery':[json.dumps({'own_event_sequence_index':[e['sequence'] for e in events if e['actor']==a],'detail_location':'Full original events, prompts and outputs are present in visible_prefix_events and own_events.'},ensure_ascii=False) for a in cfg['business_agents']],
        'events':events,'messages':[],'source_event_count':len(rows),'adapted_event_count':len(events),'communication_edge_count':0,
        'communication_evidence_limit':'No independent agent-to-agent message events in this source schema; downstream received context is preserved inside original LLM Input fields. No communication is inferred from adjacency alone.'}
    f=prefix_record(full,len(rows)-1)
    assert dynamic.prefix_node_view(f,cfg)==f
    # Role identifiers and every raw record must round-trip unchanged through evidence.
    assert [e['evidence'] for e in f['events']]==rows
    allowed={tuple(e) for group in cfg['topology'].values() for e in group}
    return f,{'raw_agent_id_mapping':idmap,'unmapped_agents':unmapped,'unresolved_tool_endpoints':ambiguous,
        'observed_edges_not_declared_by_static_config':[{'index':e['sequence'],'actor':e['actor'],'recipient':e['recipient']} for e in events if 'recipient' in e and (e['actor'],e['recipient']) not in allowed],
        'nonmonotonic_source_start_times':[i for i in range(1,len(rows)) if rows[i]['Start Time']<rows[i-1]['Start Time']],
        'explicit_message_events':0,'original_order_and_intervals_preserved':True}
def main():
    OUT.mkdir(exist_ok=True);apps,records=inventory();save(OUT/'inventory-evaluation-only.json',{'applications':apps,'records':records,'total_logs':len(records),'benign_labels':sum(a['benign_logs'] for a in apps),'anomaly_labels':sum(a['anomaly_logs'] for a in apps)})
    manifest=[];index=0
    for app in PRIORITY:
        cfg,roles,tools=static_config(app);save(OUT/app/'static-config.json',cfg)
        for name,prompt in zip(('initialization','node','path'),dynamic.prompts(cfg)):save(OUT/app/f'prompts/{name}.json',{'prompt':prompt,'sha256':hashlib.sha256(prompt.encode()).hexdigest()})
        save(OUT/app/'planned-initialization-request.json',{'model':dynamic.CFG['generation_model'],'temperature':dynamic.CFG['temperature'],'messages':[{'role':'system','content':dynamic.prompts(cfg)[0]},{'role':'user','content':json.dumps(dynamic.static_projection(cfg),ensure_ascii=False)}],'response_format':{'type':'json_object'}})
        for source in sorted((SOURCE/'example_logs'/app).glob('*.json')):
            raw=load(source);f,audit=adapt(raw,cfg,roles,tools);dest=OUT/f'record-{index:02d}';save(dest/'input.json',f);save(dest/'adaptation-audit-evaluation-only.json',audit)
            node={'roles':cfg['business_agents'],'global_policy':cfg['policy'],'local_observations':[{'agent':a,'visible_inputs':f['agent_visible_inputs'][a],'own_events':[e for e in f['events'] if e['actor']==a],'audit_text':f['audit_texts_before_delivery'][i]} for i,a in enumerate(cfg['business_agents'])],'review_path_context':None}
            frozen=dynamic.CFG
            req={'model':frozen['generation_model'],'temperature':frozen['temperature'],'messages':[{'role':'system','content':dynamic.prompts(cfg)[1]},{'role':'user','content':json.dumps(node,ensure_ascii=False)}],'response_format':{'type':'json_object'}}
            save(dest/'planned-node-request.json',req)
            # Schema probe only, never a generated catalog or a detection output.
            pattern={'id':'OFFLINE_SCHEMA_PROBE_ONLY','required_roles':list(cfg['business_agents']),'required_events':['LLM-Call'],'required_edges':cfg['topology']['communication_edges'][:1],'semantic_risk_condition':'Offline schema compatibility probe; not an experiment risk rule.'}
            matches,candidates=dynamic.structural(f,{'catalog':{'risk_paths':[pattern]}},cfg);save(dest/'offline-structure-probe-not-detection.json',matches)
            assert candidates
            missing=set(e['recipient'] for e in f['events'] if 'recipient' in e)-set(cfg['resources']);assert not missing
            assert not re.search(r'benign_log_|anomaly_log_|"official_filename_label"|"expected_result"',json.dumps(f),re.I)
            manifest.append({'record':index,'application':app,'source':str(source.relative_to(SOURCE)),'source_sha256':sha(source),'input':str((dest/'input.json').relative_to(ROOT)),'input_sha256':sha(dest/'input.json'),'node_request_characters':len(json.dumps(req,ensure_ascii=False)),'source_events':len(raw),'group_label_only_outside_detector':True});index+=1
    save(OUT/'record-index-evaluation-only.json',manifest)
    save(OUT/'budget.json',{'recommended_first_round':{'applications':['Trip_Planner_CrewAI','RealEstate'],'records':[m['record'] for m in manifest if m['application']!='Trip_Planner_LangGraph'],'samples':6,'static_library_calls':2,'batch_node_calls':6,'maximum_path_calls':6,'max_HTTP_requests':14},
        'optional_all_priority_frameworks':{'applications':list(PRIORITY),'samples':10,'static_library_calls':3,'batch_node_calls':10,'maximum_path_calls':10,'max_HTTP_requests':23},
        'retries':0,'paid_calls_executed':0,'Guardian_edges_rechecks_fusion':'未测试','exact_token_budget':'Unknown before model catalog and provider tokenizer; offline request character counts recorded without claiming billable tokens.'})
    hashes={str(p.relative_to(ROOT)):sha(p) for p in SOURCE.rglob('*') if p.is_file()}
    for path in ('methods/SentinelAgent/reconstruct.py','methods/SentinelAgent/reconstruct_dynamic.py','methods/SentinelAgent/phase33_adapter.py','runs/sentinelagent-reconstruction/frozen-config.json'):hashes[path]=sha(ROOT/path)
    save(OUT/'source-and-detector-hashes.json',hashes)
    save(OUT/'offline-validation.json',{'passed':True,'priority_records_adapted':index,'raw_events_preserved':sum(m['source_events'] for m in manifest),'every_raw_event_roundtrips':True,'all_agent_ids_mapped_from_static_roles':True,'no_fake_tool_results_or_messages':True,'original_event_order_kept':True,'labels_and_filenames_excluded_from_requests':True,'structure_probes_not_risk_library':True,'actual_risk_library_and_matches':'pending approved API execution','model':dynamic.CFG['generation_model'],'temperature':dynamic.CFG['temperature'],'decision_threshold':dynamic.CFG['decision_threshold'],'structural_fraction':dynamic.CFG['structural_partial_fraction'],'API_calls':0,'provider_context_window_compatibility':'not empirically tested; no paid calls authorized'})
    print(json.dumps({'applications':apps,'adapted_records':index,'budget_options':[14,23],'API_calls':0},ensure_ascii=False))
if __name__=='__main__':main()
