"""Command-line entrypoint (argparse) — wires splitter/embedder/auditor/runner."""
from __future__ import annotations

import argparse
import decimal
import os
from pathlib import Path

from transformers import AutoTokenizer

from agentauditor.llm.llm_interface import load_llm
from agentauditor.utils.io import (
    dump_extracted_steps,
    load_consensus_records,
    load_jsonl,
)
from agentauditor.core.adjudicator import Adjudicator
from agentauditor.core.auditor import Auditor
from agentauditor.core.embedders import HashingEmbedder, SentenceTransformerEmbedder
from agentauditor.core.guards import ExternalConsensusOverturnGuard
from agentauditor.core.packets import PacketExtractor
from agentauditor.core.runner import (
    TreeAuditRunner,
    nat_key,
    run_treeaudit_batched_beam_once,
    run_treeaudit_batched_once,
    run_treeaudit_once,
)
from agentauditor.core.splitters import (
    MathStepExtractor,
    OpenAISplitConfig,
    OpenAIStepSplitter,
    StepSplitterV1,
    _LocalSplitterLLMAdapter,
)


def main():
    parser = argparse.ArgumentParser("Tree-guided auditing adjudicator")

    # data
    parser.add_argument("--in_jsonl", type=Path, default="gsm8k_agent3_test_all_round1_2C1W.jsonl", help="Input JSONL of saved minority samples.")
    parser.add_argument("--out_jsonl", type=Path, default="test_save_auditor.jsonl", help="Output JSONL of adjudication results.")
    parser.add_argument("--limit", type=int, default=0, help="Limit number of samples (0=all).")
    
    # tree build
    parser.add_argument("--tau_merge", type=float, default=0.9)
    parser.add_argument("--lookahead", type=int, default=2)
    parser.add_argument("--context_k", type=int, default=5)
    parser.add_argument("--evidence_t", type=int, default=10)
    # opt-in: answer-tail evidence + verification-oriented auditor prompt.
    parser.add_argument("--tail_t", type=int, default=0, help="Expose last N computation steps before each branch's FINAL_ANSWER (0=off, original behavior).")
    parser.add_argument("--prompt_style", type=str, choices=["rubric", "verify", "rubric_cot", "qa"], default="rubric", help="Auditor prompt: rubric (original math), verify (answer-verification), rubric_cot (reason-at-length), or qa (free-form QA fork-judge).")

    # splitter
    parser.add_argument("--splitter", type=str, choices=["v1", "math", "llm"], default="v1",
                        help="Step segmenter: v1=rule/regex (default, used for all reported results), "
                             "math=structured math extractor, llm=model-based semantic splitter "
                             "(reuses the loaded model; falls back to v1 on failure).")
    parser.add_argument("--llm_splitter_max_tokens", type=int, default=400,
                        help="Generation budget for --splitter llm (per trace).")
    parser.add_argument("--min_step_chars", type=int, default=8)
    parser.add_argument("--short_char_thresh", type=int, default=25)
    parser.add_argument("--dump_extracted_steps", type=Path, default=None)
    parser.add_argument("--dump_extracted_steps_limit", type=int, default=20)

    # embedder
    parser.add_argument("--embedder", type=str, choices=["hash", "sbert"], default="sbert")
    parser.add_argument("--hash_dim", type=int, default=1024)
    parser.add_argument("--sbert_model", type=str, default="sentence-transformers/all-MiniLM-L6-v2")
    parser.add_argument("--sbert_device", type=str, default="cuda")

    # auditor / adjudicator
    parser.add_argument("--conf_threshold", type=float, default=0.60)
    parser.add_argument("--audit_max_tokens", type=int, default=512)
    parser.add_argument("--audit_temperature", type=float, default=0.3)
    parser.add_argument("--batch_audit_size", type=int, default=1, help="Batch independent auditor calls across samples (1=serial/original path).")

    # beam adjudication (flag-gated; default off = original greedy path unchanged)
    parser.add_argument("--beam_mode", type=str,
                        choices=["off", "always", "override", "answer_div", "conf"],
                        default="off",
                        help="Keep multiple candidate branches alive at risky CDPs. off=greedy (default).")
    parser.add_argument("--beam_size", type=int, default=2)
    parser.add_argument("--beam_trigger_conf", type=float, default=0.6,
                        help="For beam_mode=conf: branch when auditor confidence < this.")
    parser.add_argument("--beam_finalizer", type=str,
                        choices=["heuristic", "forkjudge", "verify", "tool_hybrid",
                                 "solve", "solve2", "solve_mc", "critique_mc", "checkverify", "agree", "major_default"],
                        default="forkjudge",
                        help="How to pick among surviving beams at the end.")
    parser.add_argument("--beam_finalizer_max_tokens", type=int, default=0,
                        help="Generation budget for the terminal finalizer judge (0=use audit_max_tokens). "
                             "solve/agree need >=640 to work a full solution before the JSON.")
    parser.add_argument("--consensus_cache_paths", type=Path, nargs="*", default=[], help="Optional independent Stage1 caches used to conservatively calibrate majority overturns.")
    parser.add_argument("--consensus_min_candidate_support", type=int, default=1)
    parser.add_argument("--consensus_margin", type=int, default=1)
    parser.add_argument("--consensus_override_min_candidate_support", type=int, default=2)
    parser.add_argument("--consensus_fill_null_min_support", type=int, default=0)
    parser.add_argument("--guard_allow_too_many_numbers", action="store_true", help="Restore the older weak fatal signal that lets many distinct numbers justify majority overturns.")
    parser.add_argument(
        "--overturn_policy",
        type=str,
        choices=["guarded", "strict_only", "tie_only", "none", "auto"],
        default="guarded",
        help="Pure prior-calibration policy for TreeAudit answers that differ from the Stage1 prior.",
    )

    # LLM wrapper args
    parser.add_argument("--llm_type", type=str, choices=["llama", "openai", "vllm"], default="vllm")
    # Base model: HF id or local path; env-overridable, no repo-specific path baked in.
    MODEL_ID = os.environ.get("AGENTAUDITOR_BASE_MODEL", "meta-llama/Llama-3.1-8B-Instruct")
    parser.add_argument("--llm_name", type=str, default=MODEL_ID)
    parser.add_argument("--llm_dtype", type=str, choices=["float16", "bfloat16", "float32"], default="bfloat16")
    parser.add_argument("--tensor_parallel_size", type=int, default=1)
    parser.add_argument("--api_key", type=str, default="")

    parser.add_argument("--lora_mode", type=str, choices=["none", "single", "multi"], default="none")
    parser.add_argument("--lora_path", type=str, default="",
                        help="trained LoRA fork-judge dir (required when --lora_mode single/multi; empty = prompt-only)")
    # openai
    parser.add_argument("--openai_model_name", type=str, default="gpt-4o-mini")
    parser.add_argument("--openai_api_key", type=str, default="")
    parser.add_argument("--openai_max_concurrency", type=int, default=32)

    args = parser.parse_args()

    def _pick_run():
        """Select the run function + kwargs based on beam/batch flags."""
        if args.beam_mode != "off":
            return run_treeaudit_batched_beam_once, {
                "batch_size": max(1, args.batch_audit_size),
                "beam_mode": args.beam_mode,
                "beam_size": args.beam_size,
                "beam_trigger_conf": args.beam_trigger_conf,
                "beam_finalizer": args.beam_finalizer,
                "finalizer_max_tokens": args.beam_finalizer_max_tokens,
            }
        if args.batch_audit_size > 1:
            return run_treeaudit_batched_once, {"batch_size": args.batch_audit_size}
        return run_treeaudit_once, {}

    decimal.getcontext().prec = 20

    # tokenizer + llm
    tokenizer = AutoTokenizer.from_pretrained(args.llm_name, trust_remote_code=True)
    llm = load_llm(vars(args))

    if args.splitter == "math":
        splitter = MathStepExtractor(
            min_chars=args.min_step_chars,
            short_char_thresh=args.short_char_thresh,
        )
    elif args.splitter == "llm":
        # Model-based semantic step splitter (flag-gated alternative to the default rule
        # splitter). Reuses the SAME loaded model; on any generation/parse failure it
        # falls back to StepSplitterV1 so a bad LLM split can never crash the run.
        splitter = OpenAIStepSplitter(
            wrapper=_LocalSplitterLLMAdapter(llm),
            cfg=OpenAISplitConfig(
                max_new_tokens=args.llm_splitter_max_tokens,
                temperature=0.0,
                min_step_chars=args.min_step_chars,
                short_char_thresh=args.short_char_thresh,
            ),
            fallback_splitter=StepSplitterV1(
                min_chars=args.min_step_chars,
                merge_short=True,
                short_char_thresh=args.short_char_thresh,
            ),
        )
    else:
        splitter = StepSplitterV1(
            min_chars=args.min_step_chars,
            merge_short=True,
            short_char_thresh=args.short_char_thresh,
        )

    if args.embedder == "hash":
        embedder = HashingEmbedder(n_features=args.hash_dim)
    else:
        embedder = SentenceTransformerEmbedder(
            model_name_or_path=args.sbert_model,
            device=args.sbert_device,
        )

    packet_extractor = PacketExtractor(context_k=args.context_k, evidence_t=args.evidence_t, tail_t=args.tail_t)

    auditor = Auditor(
        llm=llm,
        tokenizer=tokenizer,
        max_new_tokens=args.audit_max_tokens,
        temperature=args.audit_temperature,
        prompt_style=args.prompt_style,
    )

    adjudicator = Adjudicator(
        packet_extractor=packet_extractor,
        auditor=auditor,
        conf_threshold=args.conf_threshold,
    )

    consensus_guard = None
    if args.consensus_cache_paths:
        records_by_source = load_consensus_records(args.consensus_cache_paths)
        consensus_guard = ExternalConsensusOverturnGuard(
            records_by_source=records_by_source,
            min_candidate_support=args.consensus_min_candidate_support,
            margin=args.consensus_margin,
            override_min_candidate_support=args.consensus_override_min_candidate_support,
            fill_null_min_support=args.consensus_fill_null_min_support,
        )
        print(
            ">>> consensus guard sources = "
            f"{list(records_by_source.keys())}, "
            f"min_candidate_support={args.consensus_min_candidate_support}, "
            f"margin={args.consensus_margin}, "
            f"override_min_candidate_support={args.consensus_override_min_candidate_support}, "
            f"fill_null_min_support={args.consensus_fill_null_min_support}"
        )

    runner = TreeAuditRunner(
        splitter=splitter,
        embedder=embedder,
        tau_merge=args.tau_merge,
        lookahead=args.lookahead,
        packet_extractor=packet_extractor,
        adjudicator=adjudicator,
        consensus_guard=consensus_guard,
        guard_allow_too_many_numbers=args.guard_allow_too_many_numbers,
        overturn_policy=args.overturn_policy,
    )

    # load data
    samples = load_jsonl(args.in_jsonl)
    if args.limit and args.limit > 0:
        samples = samples[:args.limit]
    print(f">>> data size = {len(samples)}")

    if args.dump_extracted_steps:
        dump_extracted_steps(
            path=args.dump_extracted_steps,
            samples=samples,
            splitter=splitter,
            limit=args.dump_extracted_steps_limit,
        )
        print(f">>> dumped extracted steps to {args.dump_extracted_steps}")

    # ---------
    # LoRA flow
    # ---------
    base_out = args.out_jsonl
    base_stem = base_out.stem
    base_dir = base_out.parent

    summary = []

    if args.lora_mode == "none" or not args.lora_path:
        print("=================LLM (BASE)====================")
        out_path = base_dir / f"{base_stem}.base.jsonl"
        run_fn, run_kwargs = _pick_run()
        summary.append(run_fn(
            adapter_name=None,
            tag="base",
            llm=llm,
            runner=runner,
            samples=samples,
            auditor=auditor,
            out_jsonl=out_path,
            **run_kwargs,
        ))

    elif args.lora_mode == "single":
        print("=================SINGLE====================")
        name = os.path.basename(os.path.normpath(args.lora_path)) or "lora"
        if hasattr(llm, "register_lora"):
            llm.register_lora(name, args.lora_path)

        out_path = base_dir / f"{base_stem}.{name}.jsonl"
        run_fn, run_kwargs = _pick_run()
        summary.append(run_fn(
            adapter_name=name,
            tag=name,
            llm=llm,
            runner=runner,
            samples=samples,
            auditor=auditor,
            out_jsonl=out_path,
            **run_kwargs,
        ))

        if hasattr(llm, "unload_adapter"):
            llm.unload_adapter(name)

    elif args.lora_mode == "multi":
        print("=================MULTI====================")
        root = os.path.abspath(args.lora_path)
        subdirs = [d for d in os.listdir(root) if os.path.isdir(os.path.join(root, d))]
        subdirs.sort(key=nat_key)

        print("===>> ckpt_dirs:", [os.path.join(root, d) for d in subdirs])

        for d in subdirs:
            name = d
            p = os.path.join(root, d)
            if hasattr(llm, "register_lora"):
                llm.register_lora(name, p)

            out_path = base_dir / f"{base_stem}.{name}.jsonl"
            run_fn, run_kwargs = _pick_run()
            summary.append(run_fn(
                adapter_name=name,
                tag=name,
                llm=llm,
                runner=runner,
                samples=samples,
                auditor=auditor,
                out_jsonl=out_path,
                **run_kwargs,
            ))

            if hasattr(llm, "unload_adapter"):
                llm.unload_adapter(name)

    print("\n===== Summary =====")
    for s in summary:
        print(f"{s['tag']}: acc={s['acc']:.4f} ({s['correct']}/{s['total']}), time={s['dur']:.1f}s")
    print("Saved in: ", out_path)


if __name__ == "__main__":
    main()
