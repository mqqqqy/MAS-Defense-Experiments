"""Fork-balanced ACPO trainer built on TRL's DPO implementation."""
from dataclasses import dataclass

import torch
import torch.nn.functional as F
try:
    from trl.trainer.dpo_trainer import (
        DPOTrainer, DataCollatorForPreference, selective_log_softmax,
        disable_gradient_checkpointing, use_adapter, is_peft_model,
    )
except ImportError:
    # Compatibility helpers for TRL versions that do not export these symbols.
    import contextlib
    from trl.trainer.dpo_trainer import DPOTrainer, DataCollatorForPreference

    def selective_log_softmax(logits, index):
        # log p(index) = gathered_logit - logsumexp(logits); float path is exact & memory-light
        if logits.dtype in (torch.float32, torch.float64):
            selected = torch.gather(logits, dim=-1, index=index.unsqueeze(-1)).squeeze(-1)
            return selected - torch.logsumexp(logits, dim=-1)
        out = []
        for rl, ri in zip(logits, index):  # row-wise in fp32 to avoid half-precision logsumexp error
            lp = F.log_softmax(rl.float(), dim=-1)
            out.append(lp.gather(dim=-1, index=ri.unsqueeze(-1)).squeeze(-1))
        return torch.stack(out)

    def is_peft_model(model):
        return hasattr(model, "peft_config") or getattr(model, "is_peft_model", False)

    @contextlib.contextmanager
    def disable_gradient_checkpointing(model, gradient_checkpointing_kwargs=None):
        was = getattr(model, "is_gradient_checkpointing", False)
        if was:
            model.gradient_checkpointing_disable()
        try:
            yield
        finally:
            if was:
                model.gradient_checkpointing_enable(gradient_checkpointing_kwargs or {})

    @contextlib.contextmanager
    def use_adapter(model, adapter_name=None):
        # adapter_name=None => reference pass = base model with the trainable adapter disabled
        if adapter_name is None:
            with model.disable_adapter():
                yield
        else:
            prev = getattr(model, "active_adapter", None)
            model.set_adapter(adapter_name)
            try:
                yield
            finally:
                if prev is not None:
                    model.set_adapter(prev)


def tokenize_units(units, tok):
    """Tokenize raw fork units using the same prompt context as training."""
    eos = tok.eos_token
    out = []
    for u in units:
        ptoks = []
        for p in u["pairs"]:
            prompt = p["prompt"]
            ch = p["chosen"] + ("" if p["chosen"].endswith(eos) else eos)
            rj = p["rejected"] + ("" if p["rejected"].endswith(eos) else eos)
            p_ids = tok(text=prompt)["input_ids"]
            pc = tok(text=prompt + ch)["input_ids"]
            pr = tok(text=prompt + rj)["input_ids"]
            assert pc[:len(p_ids)] == p_ids and pr[:len(p_ids)] == p_ids, "prompt-prefix mismatch"
            ptoks.append({"prompt_ids": p_ids,
                          "chosen_ids": pc[len(p_ids):],
                          "rejected_ids": pr[len(p_ids):]})
        out.append({"pairs_tok": ptoks, "pair_weight": float(u["pair_weight"]),
                    "fork_id": u.get("fork_id"), "K": u.get("K")})
    return out


@dataclass
class GroupedForkCollator:
    """Collate a list of tokenized fork units -> the standard TRL preference batch, plus a
    per-pair `pair_weight` tensor. Pairs are flattened fork-by-fork; the base collator lays the
    batch out as [all chosen ; all rejected] in that flattened order, so pair_weight aligns with
    the chosen half (== per_sequence_loss order)."""
    pad_token_id: int
    max_length: int | None = None

    def __post_init__(self):
        self._base = DataCollatorForPreference(pad_token_id=self.pad_token_id,
                                               max_length=self.max_length)

    def __call__(self, units):
        examples, weights = [], []
        for u in units:
            for pt in u["pairs_tok"]:
                examples.append(pt)
                weights.append(u["pair_weight"])
        batch = self._base(examples)
        batch["pair_weight"] = torch.tensor(weights, dtype=torch.float32)
        return batch


class GroupedForkACPOTrainer(DPOTrainer):
    _NON_MODEL_KEYS = {"completion_mask", "ref_chosen_logps", "ref_rejected_logps", "pair_weight"}

    def __init__(self, *args, fork_weighted=True, **kwargs):
        super().__init__(*args, **kwargs)
        self._fork_weighted = fork_weighted
        # Install the fork-aware collator (default DPOTrainer collator can't read fork units).
        # trl 0.14.0 renamed the trainer tokenizer attr (processing_class); newer trl used
        # _tokenizer — accept either so the SAME recipe runs across both envs.
        _tok = (getattr(self, "_tokenizer", None) or getattr(self, "processing_class", None)
                or getattr(self, "tokenizer", None))
        self.data_collator = GroupedForkCollator(pad_token_id=_tok.pad_token_id,
                                                 max_length=self.args.max_length)
        # Guard: this reimplementation is only valid for the standard DPO config.
        assert list(self.loss_types) == ["sigmoid"], self.loss_types
        assert self.f_divergence_type == "reverse_kl", self.f_divergence_type
        assert self.ld_alpha is None and not self.use_weighting and not self.aux_loss_enabled
        assert float(self.label_smoothing) == 0.0
        assert not self.precompute_ref_logps, "on-the-fly reference only"
        assert self.ref_model is None and is_peft_model(self.model), "PEFT adapter, ref=disable-adapter"

    def _prepare_dataset(self, dataset, processing_class, args, dataset_name):
        # Our datasets are pre-tokenized python lists of fork units; pass them through untouched.
        if isinstance(dataset, list):
            return dataset
        return super()._prepare_dataset(dataset, processing_class, args, dataset_name)

    def _compute_loss(self, model, inputs, return_outputs):
        mode = "train" if self.model.training else "eval"
        pair_weight = inputs["pair_weight"]

        model_kwargs = {k: v for k, v in inputs.items() if k not in self._NON_MODEL_KEYS}
        model_kwargs["use_cache"] = False
        outputs = model(**model_kwargs)

        input_ids = inputs["input_ids"]
        completion_mask = inputs["completion_mask"]
        shift_logits = outputs.logits[..., :-1, :]
        shift_labels = input_ids[..., 1:]
        shift_cm = completion_mask[..., 1:]

        per_token_logps = selective_log_softmax(shift_logits, shift_labels)
        per_token_logps[shift_cm == 0] = 0.0
        logps = per_token_logps.sum(dim=1)
        chosen_logps, rejected_logps = logps.chunk(2, dim=0)

        # Reference = base model (disable the trainable adapter). Identical to TRL's PEFT path.
        with torch.no_grad(), disable_gradient_checkpointing(self.model, self.args.gradient_checkpointing_kwargs):
            m = self.accelerator.unwrap_model(model)
            with use_adapter(m, adapter_name="ref" if "ref" in m.peft_config else None):
                ref_outputs = self.model(**model_kwargs)
        ref_ptl = selective_log_softmax(ref_outputs.logits[..., :-1, :], shift_labels)
        ref_ptl[shift_cm == 0] = 0.0
        ref_logps = ref_ptl.sum(dim=1)
        ref_chosen_logps, ref_rejected_logps = ref_logps.chunk(2, dim=0)

        chosen_logratios = chosen_logps - ref_chosen_logps
        rejected_logratios = rejected_logps - ref_rejected_logps
        delta_score = chosen_logratios - rejected_logratios          # reverse_kl
        per_sequence_loss = -F.logsigmoid(self.beta * delta_score)   # sigmoid DPO

        if self._fork_weighted:
            # fork-normalizing weighted mean; sum(pair_weight) == #forks in the batch
            loss = (per_sequence_loss * pair_weight).sum() / pair_weight.sum()
        else:
            loss = per_sequence_loss.mean()

        # ---- metrics (pair-level, matching TRL semantics) ----
        chosen_rewards = (self.beta * chosen_logratios).detach()
        rejected_rewards = (self.beta * rejected_logratios).detach()
        met = self._metrics[mode]
        met["rewards/chosen"].append(chosen_rewards.mean().item())
        met["rewards/rejected"].append(rejected_rewards.mean().item())
        met["rewards/accuracies"].append((chosen_rewards > rejected_rewards).float().mean().item())
        met["rewards/margins"].append((chosen_rewards - rejected_rewards).mean().item())
        met["logps/chosen"].append(chosen_logps.detach().mean().item())
        met["logps/rejected"].append(rejected_logps.detach().mean().item())
        # fork-weighted reward accuracy (the metric that respects equal fork weight)
        fw_acc = (((chosen_rewards > rejected_rewards).float() * pair_weight).sum()
                  / pair_weight.sum()).item()
        met["rewards/accuracies_forkw"].append(fw_acc)

        return (loss, outputs) if return_outputs else loss
