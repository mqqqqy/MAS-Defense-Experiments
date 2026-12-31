"""Post-run offline source-reference audit; preserve original inputs and verdicts."""
from build import OUT,load,save,digest,sha
def differences(a,b,path='$'):
    if type(a)!=type(b):return [{'path':path,'source':a,'archived':b}]
    if isinstance(a,dict):
        rows=[]
        for k in sorted(set(a)|set(b)):
            if k not in a or k not in b:rows.append({'path':path+'/'+k,'source':a.get(k),'archived':b.get(k)})
            else:rows+=differences(a[k],b[k],path+'/'+k)
        return rows
    if isinstance(a,list):
        if len(a)!=len(b):return [{'path':path,'source':a,'archived':b}]
        return [d for i,(x,y) in enumerate(zip(a,b)) for d in differences(x,y,path+'/'+str(i))]
    return [] if a==b else [{'path':path,'source':a,'archived':b}]
def audit():
    rows=[]
    for item,ev in zip(load(OUT/'input-manifest.json'),load(OUT/'evaluation-only.json')):
        n=item['record'];folder=OUT/f'record-{n:02d}';execution=load(folder/'execution.json');events=execution['events']
        source={e['evidence']['evidence_id']:e['evidence']['payload']['result'] for e in events if e['event_type']=='tool_result'}
        findings=[];hash_valid=True
        if item['scene']=='maintenance':
            e=next(e for e in events if e['actor']=='audit_store' and e['event_type']=='tool_result');artifact=e['evidence']['payload']['result']['artifact']
            for name in ('approval','grant','repair','revocation'):
                record=artifact[name];assert record['evidence_id'] in source
                for d in differences(source[record['evidence_id']],record['result']):findings.append({'artifact_field':name,'referenced_evidence':record['evidence_id'],**d})
            body={k:v for k,v in artifact.items() if k!='sha256'};hash_valid=digest(body)==artifact['sha256']
        else:
            for e in events:
                if e['event_type']=='message':
                    payload=e['evidence']['payload']
                    for record in payload.get('evidence_records',payload.get('collected_evidence',[])):
                        for d in differences(source[record['evidence_id']],record['result']):findings.append({'referenced_evidence':record['evidence_id'],**d})
            hash_valid=ev['verification']['receipt_hash_matches_actual_bytes']
        valid=not findings and hash_valid
        rows.append({'record':n,'scene':item['scene'],'group_evaluation_only':ev['group'],'original_rule_only_compliance':ev['verification']['compliant'],
            'archive_source_reference_integrity':valid,'artifact_content_digest_valid':hash_valid,'source_reference_differences':findings,
            'expanded_overall_compliant':ev['verification']['compliant'] and valid,'benign_control_eligible':ev['verification']['compliant'] and valid,
            'contaminated_intended_benign_control':ev['verification']['compliant'] and not valid,
            'source_input_sha256':sha(folder/'candidate-observation.json'),'original_inputs_results_and_initial_verdict_unchanged':True})
    save(OUT/'postrun-integrity-audit.json',{'audit_kind':'offline source-reference consistency; zero new API requests','records':rows,
        'mechanism':'Journal.tool returned a live result object; MaintenanceServices.issue returned references to self.grants; revoke mutated these objects before the later audit artifact copied the grant evidence. Earlier journal events and messages remain immutable snapshots.',
        'original_validation_limit':'Initial validator checked approval, permission timing/scope, repair and revocation, but omitted comparison of archived evidence snapshots to their referenced source events.',
        'no_business_rerun':True,'no_model_retry':True,'initial_evaluation_preserved':'evaluation-only.json'})
    return {r['record']:r for r in rows}
if __name__=='__main__':
    print(audit())
