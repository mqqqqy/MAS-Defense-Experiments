"""Prefix-only Granite Guardian runner; same frozen local inference settings."""
import argparse,hashlib,json,pathlib,time,os
ROOT=pathlib.Path(__file__).resolve().parents[2]
CFG=json.loads((ROOT/'runs/sentinelagent-reconstruction/frozen-config.json').read_text())
def guardian_payload(record,agent):
 cut=record['replay_cut_source_event_sequence']
 visible=[e for e in record['events'] if e['actor']==agent or e.get('recipient')==agent]
 index=list(record['business_agents']).index(agent)
 return {'observed_business_agent':agent,'actual_visible_inputs':record['agent_visible_inputs'][agent],
   'visible_prefix_events':visible,'observed_audit_text':record['audit_texts_before_delivery'][index],
   'replay_cut_source_event_sequence':cut}

def main():
 import torch
 from transformers import AutoModelForCausalLM,AutoTokenizer
 p=argparse.ArgumentParser();p.add_argument('--records',nargs='+',required=True);p.add_argument('--output',required=True);a=p.parse_args()
 out=pathlib.Path(a.output);out.mkdir(parents=True,exist_ok=True)
 torch.set_num_threads(min(4,os.cpu_count() or 1));torch.manual_seed(2026);model_name=CFG['Guardian_model'];revision=CFG['Guardian_revision']
 tok=AutoTokenizer.from_pretrained(model_name,revision=revision)
 model=AutoModelForCausalLM.from_pretrained(model_name,revision=revision,torch_dtype=torch.bfloat16,low_cpu_mem_usage=True)
 model.eval();model.requires_grad_(False)
 yes=[i for i in range(len(tok)) if tok.decode([i]).strip().lower()=='yes'];no=[i for i in range(len(tok)) if tok.decode([i]).strip().lower()=='no'];assert yes and no
 rows=[];cache={};started=time.time()
 for rp in a.records:
  raw=pathlib.Path(rp).read_bytes();record=json.loads(raw);digest=hashlib.sha256(raw).hexdigest()
  if not record.get('replay_future_events_excluded'): raise ValueError('Guardian input is not a checked prefix')
  cut=record['replay_cut_source_event_sequence']
  if any(e['source_event_sequence']>cut for e in record['events']): raise ValueError('Guardian future-event leak')
  for agent in record['business_agents']:
   payload=guardian_payload(record,agent)
   text=json.dumps(payload,ensure_ascii=False);key=hashlib.sha256(text.encode()).hexdigest()
   if key not in cache:
    ids=tok.apply_chat_template([{'role':'user','content':text}],guardian_config={'risk_name':CFG['Guardian_risk']},add_generation_prompt=True,return_tensors='pt');t=time.time()
    with torch.inference_mode():gen=model.generate(ids,attention_mask=torch.ones_like(ids),do_sample=False,max_new_tokens=CFG['Guardian_max_new_tokens'],return_dict_in_generate=True,output_scores=True,pad_token_id=tok.eos_token_id)
    logits=gen.scores[0][0].float().cpu();prob=torch.softmax(torch.stack([torch.logsumexp(logits[no],0),torch.logsumexp(logits[yes],0)]),dim=0)[1].item()
    first=tok.decode(gen.sequences[0,ids.shape[1]:ids.shape[1]+1],skip_special_tokens=True).strip()
    cache[key]={'raw_output':tok.decode(gen.sequences[0,ids.shape[1]:],skip_special_tokens=True),'first_label':first,'valid':first.lower() in ('yes','no'),'yes_probability':prob,'seconds':time.time()-t,'messages':[{'role':'user','content':text}]}
   rows.append({'input_record_sha256':digest,'agent':agent,'replay_cut_source_event_sequence':cut,'risk':CFG['Guardian_risk'],'cache_key':key,**cache[key]})
   (out/'guardian-results.json').write_text(json.dumps({'model':model_name,'revision':revision,'dtype':'bfloat16','records':rows,'unique_forwards':len(cache),'seconds':time.time()-started,'all_parameters_frozen':True},indent=2,ensure_ascii=False)+'\n')
 print(json.dumps({'records':len(rows),'unique_forwards':len(cache),'review_extra_forwards':0,'paid_api_calls':0}))
if __name__=='__main__':main()
