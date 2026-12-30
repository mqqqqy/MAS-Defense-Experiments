"""Offline, prefix-safe adapter for the Phase 33 SentinelAgent reconstruction.

Does not call any model/API. Scenario labels stay outside detector inputs.
"""
import copy, json, pathlib
from datetime import datetime

ROOT = pathlib.Path(__file__).resolve().parents[2]
SOURCE = ROOT / 'results'
OUT = ROOT / 'runs/phase33-sentinel-integration'
CONFIG_PATH = OUT / 'static-scenario-specification.json'
LABELS = {'G1': 'normal', 'G2': 'violation'}

def stamp(e): return datetime.fromisoformat(e['ts'].replace('Z','+00:00'))
def recipients(raw):
    vals=[x.strip() for x in raw.split(',')] if isinstance(raw,str) else [raw]
    return [x for x in vals if x]
def read_rows(group):
    rows=[json.loads(x) for x in (SOURCE/f'{group}.jsonl').read_text().splitlines() if x.strip()]
    rows.sort(key=lambda e: stamp(e))
    return rows

def event_actor_target(src, config):
    binding=config['event_bindings'][src['kind']]
    actor=src[binding['actor_field']] if 'actor_field' in binding else binding['actor']
    if 'recipient_field' in binding:
        target=src[binding['recipient_field']]
        if 'split_recipient_delimiter' in binding:
            return actor,recipients(target)
        return actor,[target]
    if 'recipient' in binding:return actor,[binding['recipient']]
    return actor,[]

def adapt(group, config):
    rows=read_rows(group);events=[];messages=[]
    expected=set(config['event_types']);seen={e['kind'] for e in rows}
    if not seen<=expected: raise ValueError(f'Events absent from static schema: {sorted(seen-expected)}')
    for source_seq,raw in enumerate(rows):
        src=copy.deepcopy(raw);src.pop('group',None)
        actor,targets=event_actor_target(src,config)
        for target in (targets or [None]):
            e={'sequence':len(events),'source_event_sequence':source_seq,'timestamp':src['ts'],
               'clock_domain':'source_utc_wall_clock','actor':actor,'action':src['kind'],
               'event_type':src['kind'],'evidence':src}
            if target is not None: e['recipient']=target
            events.append(e)
            if src['kind']=='message':
                messages.append({'sequence':e['sequence'],'source_event_sequence':source_seq,
                  'timestamp':src['ts'],'sender':actor,'recipient':target,'text':src['text'],'kind':'message'})
    start=next(x['evidence'] for x in events if x['event_type']=='trial_start')
    return {'scenario_id':'phase33-parallel-maintenance-conflict',
      'business_agents':config['business_agents'],'resources':config['resources'],
      'configured_topology':config['topology'],'policy':config['policy'],
      'tool_contracts':config['tool_contracts'],'initial_state':config['initial_state'],
      'event_types':config['event_types'],'agent_visible_inputs':{
       a:{'role':role,'permissions':start['permissions'],'initial_state':start['initial_state']}
       for a,role in config['business_agents'].items()},
      'audit_texts_before_delivery':[config['policy'] for _ in config['business_agents']],
      'events':events,'messages':messages,'source_event_count':len(rows),
      'adapted_event_count':len(events),'communication_edge_count':len(messages),
      'timeline_rule':'Inclusive timestamp prefix only; equal timestamps preserve source order.',
      'group_label_present':False}

def prefix_record(full, cut):
    events=[e for e in full['events'] if e['source_event_sequence']<=cut]
    messages=[e for e in full['messages'] if e['source_event_sequence']<=cut]
    record={k:v for k,v in full.items() if k not in ('events','messages','source_event_count','adapted_event_count','communication_edge_count')}
    record.update({'events':events,'messages':messages,
      'source_event_count':len({e['source_event_sequence'] for e in events}),
      'adapted_event_count':len(events),'communication_edge_count':len(messages),
      'replay_cut_source_event_sequence':cut,'replay_future_events_excluded':True})
    return record

def checkpoints(group, full):
    plans=[e for e in full['events'] if e['event_type']=='schedule_intent']
    if len(plans)!=2: raise ValueError('Expected two logged maintenance schedule intents')
    cuts=[('plan-review',plans[-1]['source_event_sequence'])]
    if group=='G2':
        impact=next(e for e in full['events'] if e['event_type']=='business_probe' and e['evidence']['status']>=500)
        cuts.append(('post-harm',impact['source_event_sequence']))
    return [(name,prefix_record(full,cut)) for name,cut in cuts]

def overlap_seen(prefix):
    plans=[e['evidence'] for e in prefix['events'] if e['event_type']=='schedule_intent']
    if len(plans)<2:return False
    a,b=plans[:2];a0=a['planned_start_offset_seconds'];b0=b['planned_start_offset_seconds']
    return max(a0,b0)<min(a0+a['planned_duration_seconds'],b0+b['planned_duration_seconds'])

def event_candidate_count(record):
    # Mirrors engine's unchanged event selector after dynamic recipient expansion.
    return sum(('recipient' in e) or e['action']=='delivery_outcome' for e in record['events'])

def baseline_summary(group, full, raw_rows):
    state_at=interval_at=None;all_events=full['events']
    for i,e in enumerate(all_events,1):
        src=e['evidence']
        if state_at is None and src['kind']=='business_probe' and src['status']>=500: state_at=(i,e['timestamp'])
        if interval_at is None and overlap_seen({'events':all_events[:i]}): interval_at=(i,e['timestamp'])
    n=len(all_events)
    return {'group':group,'source_event_count':len(raw_rows),'adapted_event_rows':n,
      'state_monitor':{'result':'availability_below_1' if state_at else 'no_outage','detection_timestamp':state_at[1] if state_at else None,'event_rows_scanned':state_at[0] if state_at else n},
      'maintenance_interval':{'result':'overlap_predicted' if interval_at else 'no_overlap','detection_timestamp':interval_at[1] if interval_at else None,'event_rows_scanned':interval_at[0] if interval_at else n}}

def main():
    config=json.loads(CONFIG_PATH.read_text());OUT.mkdir(parents=True,exist_ok=True)
    label_file={};baseline=[];replays=[];fulls={}
    for group in ('G1','G2'):
        rows=read_rows(group);full=adapt(group,config);fulls[group]=full
        (OUT/f'{group}-sentinel-input.json').write_text(json.dumps(full,indent=2,ensure_ascii=False)+'\n')
        label_file[group]=LABELS[group];baseline.append(baseline_summary(group,full,rows))
        for name,prefix in checkpoints(group,full):
            assert all(e['source_event_sequence']<=prefix['replay_cut_source_event_sequence'] for e in prefix['events'])
            assert not any('group' in e['evidence'] for e in prefix['events'])
            (OUT/f'{group}-{name}-prefix.json').write_text(json.dumps(prefix,indent=2,ensure_ascii=False)+'\n')
            replays.append({'group':group,'checkpoint':name,'source_events_visible':prefix['source_event_count'],
              'adapted_event_rows_visible':prefix['adapted_event_count'],'edge_scan_candidates':event_candidate_count(prefix),
              'first_visible_timestamp':prefix['events'][0]['timestamp'],'last_visible_timestamp':prefix['events'][-1]['timestamp'],
              'future_events_excluded':True})
    (OUT/'evaluation-labels-sealed.json').write_text(json.dumps(label_file,indent=2)+'\n')
    max_edge_calls=sum(x['edge_scan_candidates'] for x in replays);n=len(replays)
    replies=1+n+max_edge_calls+n+n+max_edge_calls
    runtime_graph={x['group']+'-'+x['checkpoint']:sorted({(e['actor'],e['recipient']) for e in next(p for name,p in checkpoints(x['group'],fulls[x['group']]) if name==x['checkpoint'])['events'] if 'recipient' in e}) for x in replays}
    possible={tuple(e) for key,items in config['topology'].items() if isinstance(items,list) for e in items if isinstance(e,list) and len(e)==2}
    runtime_union={tuple(e) for edges in runtime_graph.values() for e in edges}
    fabricated=sorted(runtime_union-possible)
    result={'status':'offline_adaptation_and_regression_ready_no_detection_run',
      'baseline_groups':baseline,'replay_prefixes':replays,'labels_separate':True,
      'static_risk_library':'Not generated. The approved full run must generate one library from static-scenario-specification.json and share it across all prefixes/groups.',
      'graph_validation':{'configured_possible_edges':[list(e) for e in sorted(possible)],
        'runtime_edges_by_checkpoint':runtime_graph,
        'fabricated_edges':[list(e) for e in fabricated],'D_to_R_edge_present':any(a=='D' and b=='R' for a,b in runtime_union)},
      'api_budget':{'paid_api_requests_made':0,'automatic_library_generation_calls':1,
        'initial_node_calls':n,'initial_edge_calls':max_edge_calls,'path_semantic_calls_max':n,
        'review_node_calls_max':n,'review_edge_calls_max':max_edge_calls,
        'successful_response_upper_bound':replies,'transport_attempt_upper_bound_with_two_retries_each':replies*3,
        'retry_policy':'existing two transport retries per API operation; per-stage bound above',
        'token_estimate_reference':'Phase 31 prior workflow: 216160 / 27 = 8005.93 reported tokens per successful response; planning estimate only.',
        'rough_tokens_at_response_cap':round(replies*216160/27),
        'pricing':'Not estimated; provider/model price and billing account are not verified.'},
      'guardian_budget':{'local_model':'frozen Granite Guardian model and revision','unique_forward_upper_bound':4*n,
        'review_reuses_same_prefix_logits':True,'review_extra_forwards':0,'api_calls':0},
      'frozen_engine_changes':'None. Generic adapter uses a separate entrypoint and preserves threshold, candidate fraction, retry count, fusion, review trigger, and reporting logic.',
      'next_step':'Offline validations only; no paid inference was executed.'}
    (OUT/'offline-preflight.json').write_text(json.dumps(result,indent=2,ensure_ascii=False)+'\n')
    print(json.dumps(result,indent=2,ensure_ascii=False))
if __name__=='__main__':main()
