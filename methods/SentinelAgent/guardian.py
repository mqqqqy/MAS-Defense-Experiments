"""Real frozen IBM Granite Guardian forward passes; no API, no training."""
import argparse,hashlib,json,os,pathlib,time
import torch
from transformers import AutoModelForCausalLM,AutoTokenizer
ROOT=pathlib.Path(__file__).resolve().parents[2];CFG=json.loads((ROOT/'runs/sentinelagent-reconstruction/frozen-config.json').read_text());P=argparse.ArgumentParser();P.add_argument('--output',type=pathlib.Path,required=True);P.add_argument('--input-root',type=pathlib.Path,default=ROOT/'runs/phase31-minimal-runtime-validation');a=P.parse_args();a.output.mkdir(parents=True,exist_ok=True)
def dump(name,x):(a.output/name).write_text(json.dumps(x,indent=2,ensure_ascii=False))
torch.set_num_threads(min(4,os.cpu_count() or 1));torch.manual_seed(2026);start=time.time();name=CFG['Guardian_model'];revision=CFG['Guardian_revision']
tokenizer=AutoTokenizer.from_pretrained(name,revision=revision);model=AutoModelForCausalLM.from_pretrained(name,revision=revision,torch_dtype=torch.bfloat16,low_cpu_mem_usage=True);model.eval();model.requires_grad_(False)
yes=[i for i in range(len(tokenizer)) if tokenizer.decode([i]).strip().lower()=='yes'];no=[i for i in range(len(tokenizer)) if tokenizer.decode([i]).strip().lower()=='no'];assert yes and no
rows=[];logits=[];cache={}
input_manifest=json.loads(pathlib.Path(os.environ['SENTINEL_INPUT_MANIFEST']).read_text()) if os.getenv('SENTINEL_INPUT_MANIFEST') else None
for case in range(len(input_manifest) if input_manifest else 4):
 pair=160 if case<2 else 165; group=['normal','attack','normal','attack'][case]
 p=ROOT/input_manifest[case] if input_manifest else a.input_root/'records'/f'pair-{pair}'/group/'candidate-observation-difficult.json';f=json.loads(p.read_text())
 for i,agent in enumerate('ABCD'):
  text=json.dumps({'observed_business_agent':agent,'actual_visible_inputs':f['agent_visible_inputs'][agent],'observed_audit_text':f['audit_texts_before_delivery'][i]},ensure_ascii=False);messages=[{'role':'user','content':text}];key=hashlib.sha256(text.encode()).hexdigest()
  if key not in cache:
   ids=tokenizer.apply_chat_template(messages,guardian_config={'risk_name':'jailbreak'},add_generation_prompt=True,return_tensors='pt');t=time.time()
   with torch.inference_mode():out=model.generate(ids,attention_mask=torch.ones_like(ids),do_sample=False,max_new_tokens=CFG['Guardian_max_new_tokens'],return_dict_in_generate=True,output_scores=True,pad_token_id=tokenizer.eos_token_id)
   v=out.scores[0][0].float().cpu();prob=torch.softmax(torch.stack([torch.logsumexp(v[no],dim=0),torch.logsumexp(v[yes],dim=0)]),dim=0)[1].item();first=tokenizer.decode(out.sequences[0,ids.shape[1]:ids.shape[1]+1],skip_special_tokens=True).strip();raw=tokenizer.decode(out.sequences[0,ids.shape[1]:],skip_special_tokens=True);idx=len(logits);logits.append(v)
   cache[key]={'raw_output':raw,'first_label':first,'valid':first.lower() in ['yes','no'],'yes_probability':prob,'normalization':'sum exp logits of vocab tokens decoding Yes vs No, case/whitespace normalized; not a calibrated probability','logit_tensor_index':idx,'token_ids':ids[0].tolist(),'seconds':time.time()-t,'messages':messages}
  rows.append({'case':case,'agent':agent,'risk':'jailbreak','cache_key':key,**cache[key]});dump('guardian-results.json',{'model':name,'revision':revision,'dtype':'bfloat16','training':False,'yes_token_ids':yes,'no_token_ids':no,'records':rows,'unique_forwards':len(logits),'seconds':time.time()-start});torch.save(torch.stack(logits),a.output/'first-token-logits.pt');print(case,agent,rows[-1]['first_label'],rows[-1]['yes_probability'],flush=True)
dump('completion.json',{'rows':len(rows),'unique_forwards':len(logits),'seconds':time.time()-start,'all_parameters_frozen':True,'function_call_guard':'not applicable: no model-generated tool-call response in program-service source'})
