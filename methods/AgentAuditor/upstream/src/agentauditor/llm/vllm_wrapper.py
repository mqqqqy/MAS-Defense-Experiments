from typing import List, Tuple, Dict
from vllm import LLM, SamplingParams
from .llm_base import LLMBase
import time
from typing import List
from contextlib import contextmanager
import zlib
import os
from pathlib import Path
try:
    from vllm.lora.request import LoRARequest
except Exception:
    from vllm.lora import LoRARequest


class VLLMWrapper(LLMBase):
    def __init__(self, model_name, dtype="bfloat16", tp_size=1,
                 enable_lora=True, max_loras=1, max_lora_rank=64):
        self.model_name = model_name
        _eager = os.environ.get("VLLM_ENFORCE_EAGER", "0") == "1"
        _llm_kwargs = dict(
            model=model_name,
            dtype=dtype,
            tensor_parallel_size=tp_size,
            enable_lora=enable_lora,
            max_loras=max_loras,
            max_lora_rank=max_lora_rank,
            max_model_len=8192,
        )
        if _eager:
            # opt-in eager mode: sidesteps torch.compile / cudagraph issues seen on some GPUs
            _llm_kwargs["enforce_eager"] = True
        self.llm = LLM(**_llm_kwargs)
        self._sampling_cache = {}
        self._lora_paths: Dict[str, str] = {}
        self._active_adapter = None

    # ------- LoRA helpers -------
    def activate_lora(self, path: str):
        name = Path(path).name
        self._lora_paths[name] = path
        self._active_adapter = name
        return name

    def register_lora(self, name: str, path: str):
        """Remember the path; the actual load is done lazily by LoRARequest."""
        self._lora_paths[name] = path

    def set_adapter(self, name):
        """None = disable LoRA; otherwise activate the named LoRA."""
        if name is not None and name not in self._lora_paths:
            raise ValueError(f"LoRA '{name}' not registered; call register_lora() first")
        self._active_adapter = name

    def unload_adapter(self, name):
        try:
            if hasattr(self.llm, "remove_lora"):
                self.llm.remove_lora(name)
        except Exception:
            try:
                mgr = getattr(self.llm, "lora_manager", None)
                if mgr is not None and hasattr(mgr, "unload_lora"):
                    mgr.unload_lora(name)
            except Exception:
                pass
        self._lora_paths.pop(name, None)
        if self._active_adapter == name:
            self._active_adapter = None

    @contextmanager
    def use_adapter(self, name_or_path):
        if os.path.isdir(str(name_or_path)):
            name = self.activate_lora(str(name_or_path))
        else:
            name = str(name_or_path)
            self.set_adapter(name)
        try:
            yield
        finally:
            self.set_adapter(None)

    def _maybe_make_lora_req(self):
        if self._active_adapter is None:
            return None
        name = self._active_adapter
        path = self._lora_paths[name]
        lid = zlib.crc32(name.encode("utf-8")) & 0x7fffffff
        return LoRARequest(name, lid, path)

    def _get_sampling(self,
                      max_new_tokens: int,
                      temperature: float = 0.0,
                      n: int = 1) -> SamplingParams:
        key = (max_new_tokens, temperature)
        if key not in self._sampling_cache:
            self._sampling_cache[key] = SamplingParams(
                max_tokens=max_new_tokens,
                min_tokens=1,
                temperature=temperature,
                top_p=0.95,
                n=n,
                stop=None,
                ignore_eos=False
            )
        return self._sampling_cache[key]

    def generate_batch_K(self, prompts, k: int, max_new_tokens=512, temperature=0.7):
        sampling = self._get_sampling(max_new_tokens, temperature, n=k)
        outs = self.llm.generate(prompts,
                                 sampling,
                                 use_tqdm=False,
                                 lora_request=self._maybe_make_lora_req())
        return [[seq.text for seq in o.outputs] for o in outs]

    def generate_batch(self, prompts, max_new_tokens=512, temperature=0.0):
        sampling = self._get_sampling(max_new_tokens, temperature)
        outs = self.llm.generate(prompts,
                                 sampling,
                                 use_tqdm=False,
                                 lora_request=self._maybe_make_lora_req())
        return [o.outputs[0].text for o in outs]

    def generate_batch_prob(self,
                       prompts,
                       max_new_tokens = 512,
                       temperature = 0.0):
        """Return (texts, per-token logprobs), order matching the input."""
        sampling = self._get_sampling(max_new_tokens, temperature)
        sampling.logprobs = max(sampling.logprobs or 0, 1)
        outs = self.llm.generate(prompts,
            sampling,
            use_tqdm=False,
            lora_request=self._maybe_make_lora_req())
        results_text = []
        results_prob = []
        for o in outs:
            seq = o.outputs[0]
            token_lp = getattr(seq, "token_logprobs", None)
            if token_lp is None:
                token_lp = getattr(seq, "logprobs", None)
            results_text.append(seq.text)
            results_prob.append(token_lp)
        return results_text, results_prob

    def generate(self,
            prompt: str,
            max_new_tokens: int = 256,
            temperature: float = 0.0) -> str:
        return self.generate_batch([prompt],
                    max_new_tokens,
                    temperature)[0]

    # ---------- exact next-token probs (prompt_logprobs) ----------

    @staticmethod
    def _ensure_choice_suffix(text: str) -> str:
        import re
        if text is None:
            text = ""
        if re.search(r"(Choice|Answer)\s*:\s*$", text):
            return text
        return text.rstrip() + "\n\nChoice: "

    def next_token_logprobs_for_candidates(
        self,
        prompts,
        candidate_token_strs,
        add_choice_suffix: bool = True,
    ):
        """Softmax over each candidate token's logprob at the final prompt position.

        Returns List[List[float]], shape (N_prompts, N_candidates).
        """
        import numpy as np
        from vllm import SamplingParams

        if add_choice_suffix:
            prompts = [self._ensure_choice_suffix(p) for p in prompts]

        # expand into (prompt x candidates)
        combo_prompts = []
        idx_map = []  # (prompt_idx, cand_idx)
        for i, bp in enumerate(prompts):
            for j, tstr in enumerate(candidate_token_strs):
                combo_prompts.append(bp + tstr)
                idx_map.append((i, j))

        sp = SamplingParams(max_tokens=1, temperature=0.0, prompt_logprobs=True)
        try:
            sp.prompt_logprobs = True
        except Exception:
            pass

        outs = self.llm.generate(
            combo_prompts,
            sp,
            use_tqdm=False,
            lora_request=self._maybe_make_lora_req(),
        )

        n = len(prompts)
        m = len(candidate_token_strs)
        logp = np.full((n, m), -np.inf, dtype=float)

        for k, out in enumerate(outs):
            i, j = idx_map[k]
            lp = None
            pll = getattr(out, "prompt_logprobs", None)
            # two common vLLM shapes: list[list[TokenLogprob]] or list[TokenLogprob]
            if isinstance(pll, list) and len(pll) > 0:
                last = pll[-1]
                if isinstance(last, list) and len(last) > 0 and hasattr(last[0], "logprob"):
                    lp = float(last[0].logprob)
                elif hasattr(last, "logprob"):
                    lp = float(last.logprob)
            if lp is not None:
                logp[i, j] = lp

        # per-row softmax
        probs = []
        for i in range(n):
            row = logp[i]
            finite = np.isfinite(row)
            if not finite.any():
                probs.append([1.0/m] * m)
            else:
                mx = row[finite].max()
                ex = np.zeros_like(row)
                ex[finite] = np.exp(row[finite] - mx)
                s = ex.sum()
                probs.append((ex / s).tolist())
        return probs

    def next_token_probs_for_token_ids(
        self,
        prompts,
        candidate_token_ids,
        tokenizer,
        add_choice_suffix: bool = True,
    ):
        """As next_token_logprobs_for_candidates, but candidates are token ids (decoded internally)."""
        token_strs = [tokenizer.decode([tid]) for tid in candidate_token_ids]
        return self.next_token_logprobs_for_candidates(prompts, token_strs, add_choice_suffix)

    def next_token_abcd_probs_exact(self, prompts, tokenizer, letter_token_ids):
        """Exact A/B/C/D distribution (not top-k dependent); returns List[[pA,pB,pC,pD]]."""
        return self.next_token_probs_for_token_ids(prompts, letter_token_ids, tokenizer, add_choice_suffix=True)
