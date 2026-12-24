import torch
from transformers import AutoTokenizer, AutoModelForCausalLM
from .llm_base import LLMBase
import time
from typing import List


class LLaMAWrapper(LLMBase):
    def __init__(self, model_name: str):
        self.model_name = model_name
        self.tokenizer = AutoTokenizer.from_pretrained(model_name,
                                                       use_auth_token=True,
                                                       padding_side="left",
                                                       trust_remote_code=True)
        self.tokenizer.pad_token = self.tokenizer.eos_token
        
        self.model = AutoModelForCausalLM.from_pretrained(model_name,
                                                          device_map="auto",
                                                          torch_dtype=torch.bfloat16,
                                                          use_auth_token=True,
                                                          low_cpu_mem_usage=True,
                                                          trust_remote_code=True)
        self.model.resize_token_embeddings(len(self.tokenizer))
        self.model.config.use_cache = True
        self.model.eval()
        self.prompt_cache = {}

    def generate_batch(self, prompts: List[str], max_new_tokens: int = 256):
        inputs = self.tokenizer(
            prompts,
            return_tensors="pt",
            padding=True,
            truncation=True
        ).to(self.model.device, non_blocking=True)

        with torch.inference_mode():
            outputs = self.model.generate(
                **inputs,
                max_new_tokens=max_new_tokens,
                pad_token_id=self.tokenizer.pad_token_id,
                eos_token_id=self.tokenizer.eos_token_id,
                num_beams=1, do_sample=False, temperature=0.2
            )
        return self.tokenizer.batch_decode(outputs, skip_special_tokens=True)


    def generate(self, prompt: str, max_new_tokens: int = 256) -> str:
        if prompt in self.prompt_cache:
            return self.prompt_cache[prompt]
        print("--------------------------------------------------------------------------")
        t0 = time.time()
        inputs = self.tokenizer(prompt, return_tensors="pt", padding=True)
        t1 = time.time()

        inputs = inputs.to(self.model.device)
        t2 = time.time()

        with torch.no_grad():
            start = torch.cuda.Event(enable_timing=True)
            end = torch.cuda.Event(enable_timing=True)
            start.record()

            outputs = self.model.generate(
                **inputs,
                max_new_tokens=max_new_tokens,
                pad_token_id=self.tokenizer.pad_token_id,
                eos_token_id=self.tokenizer.eos_token_id
            )

            end.record()
            if self.debug:
                torch.cuda.synchronize()
            gen_time_ms = start.elapsed_time(end)

        t3 = time.time()
        decoded = self.tokenizer.decode(outputs[0], skip_special_tokens=True)
        t4 = time.time()

        print(f"[Debug-Timing] Tokenize: {t1 - t0:.2f}s | ToDevice: {t2 - t1:.2f}s | Generate: {t3 - t2:.2f}s | GPU-only: {gen_time_ms:.1f}ms | Decode: {t4 - t3:.2f}s")

        self.prompt_cache[prompt] = decoded
        return decoded