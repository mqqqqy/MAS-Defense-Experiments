"""LLM fork-judge (Auditor) + async OpenAI batch wrapper."""
from __future__ import annotations

import asyncio
import os
import re
from typing import Any, Dict, List, Optional, Tuple

from openai import AsyncOpenAI
from openai.types.chat import ChatCompletion
from tqdm import tqdm

from agentauditor.utils.io import safe_json_extract


class OpenAIWrapper:
    """
    • generate(prompt, …)        —— single call
    • generate_batch(prompts, …) —— high-concurrency batch call + tqdm progress
    """

    def __init__(
        self,
        model_name: str = "gpt-4o-mini",
        api_key: str | None = None,
        request_timeout: int = 60,
        max_concurrency: int = 32,
    ):
        if api_key:
            os.environ["OPENAI_API_KEY"] = api_key
        if not os.getenv("OPENAI_API_KEY"):
            raise RuntimeError("OPENAI_API_KEY not set (env var or ctor arg)")

        self.model_name = model_name
        self.request_timeout = request_timeout
        self.max_conc = max_concurrency

    def generate(
        self,
        prompt: str,
        max_new_tokens: int = 256,
        temperature: float = 0.3,
        desc: Optional[str] = None,
    ) -> str:
        return self.generate_batch([prompt], max_new_tokens, temperature, desc=desc)[0]

    def generate_batch(
        self,
        prompts: List[str],
        max_new_tokens: int = 256,
        temperature: float = 0.3,
        desc: Optional[str] = None,
    ) -> List[str]:
        async def _runner() -> List[str]:
            sem = asyncio.Semaphore(self.max_conc)
            outs = [""] * len(prompts)
            pbar = tqdm(total=len(prompts), desc=desc or f"{self.model_name}", ncols=100)

            async with AsyncOpenAI() as client:
                async def _worker(p: str, idx: int):
                    async with sem:
                        try:
                            r: ChatCompletion = await client.chat.completions.create(
                                model=self.model_name,
                                messages=[{"role": "user", "content": p}],
                                max_tokens=max_new_tokens,
                                temperature=temperature,
                                timeout=self.request_timeout,
                            )
                            outs[idx] = (r.choices[0].message.content or "").strip()
                        except Exception as e:
                            outs[idx] = f"[ERROR] {type(e).__name__}: {e}"
                        finally:
                            pbar.update(1)

                tasks = [asyncio.create_task(_worker(p, i)) for i, p in enumerate(prompts)]
                await asyncio.gather(*tasks, return_exceptions=False)

            pbar.close()
            return outs

        return asyncio.run(_runner())



class Auditor:
    """
    Uses an LLM wrapper + tokenizer.apply_chat_template to select the best branch
    at a divergence node.

    Output JSON expected:
      {"winner_branch": int, "confidence": float, "reasons":[...], "fatal": bool}
    """

    def __init__(
        self,
        llm: Any,
        tokenizer: Any,
        max_new_tokens: int = 512,
        temperature: float = 0.3,
        prompt_style: str = "rubric",
    ):
        self.llm = llm
        self.tokenizer = tokenizer
        self.max_new_tokens = max_new_tokens
        self.temperature = temperature
        # "rubric" = generic process-quality rubric;
        # "verify" = answer-verification-oriented prompt (uses tail_steps/final_answers).
        self.prompt_style = prompt_style

        self._audit_in_tok = 0
        self._audit_out_tok = 0

    def count_tokens(self, txt: str) -> int:
        return len(self.tokenizer.encode(txt, add_special_tokens=False))

    def audit_tokens(self) -> Tuple[int, int]:
        return self._audit_in_tok, self._audit_out_tok

    def _generate_batch(self, prompts: List[str]) -> List[str]:
        if hasattr(self.llm, "generate_batch"):
            return self.llm.generate_batch(
                prompts,
                max_new_tokens=self.max_new_tokens,
                temperature=self.temperature,
            )
        outs = []
        for p in prompts:
            if hasattr(self.llm, "generate"):
                outs.append(self.llm.generate(p, max_new_tokens=self.max_new_tokens, temperature=self.temperature))
            else:
                raise RuntimeError("LLM wrapper must provide generate_batch() or generate().")
        return outs

    def build_chat_prompt(self, question: str, packets: List[Dict[str, Any]]) -> str:
        if self.prompt_style == "verify":
            content = self._build_prompt_verify(question, packets)
        elif self.prompt_style == "solve":
            content = self._build_prompt_solve(question, packets)
        elif self.prompt_style == "solve2":
            content = self._build_prompt_solve2(question, packets)
        elif self.prompt_style == "solve_mc":
            content = self._build_prompt_solve_mc(question, packets)
        elif self.prompt_style == "critique_mc":
            content = self._build_prompt_critique_mc(question, packets)
        elif self.prompt_style == "checkverify":
            content = self._build_prompt_checkverify(question, packets)
        elif self.prompt_style == "rubric_cot":
            content = self._build_prompt_rubric_cot(question, packets)
        elif self.prompt_style == "qa":
            content = self._build_prompt_qa(question, packets)
        else:
            content = self._build_prompt(question, packets)
        return self.tokenizer.apply_chat_template(
            [{"role": "user", "content": content}],
            tokenize=False,
            add_generation_prompt=True,
        )

    def parse_decision(self, out_txt: str) -> Dict[str, Any]:
        out_txt = out_txt or ""
        data = safe_json_extract(out_txt)
        if not data:
            # Truncated JSON -> salvage key fields by regex, but only for the long
            # solve/verify finalizer prompts (which emit my_answer/verified_answer);
            # the rubric path returns null -> fallback when JSON fails.
            salv = {}
            if "my_answer" in out_txt or "verified_answer" in out_txt:
                m = re.search(r'"(?:my_answer|verified_answer)"\s*:\s*"?([^",}\n]+)"?', out_txt)
                if m:
                    salv["verified_answer"] = m.group(1).strip()
                m = re.search(r'"winner_branch"\s*:\s*(-?\d+)', out_txt)
                if m:
                    salv["winner_branch"] = int(m.group(1))
                m = re.search(r'"confidence"\s*:\s*([0-9.]+)', out_txt)
                if m:
                    try:
                        salv["confidence"] = float(m.group(1))
                    except ValueError:
                        pass
            if salv:
                data = salv
            else:
                return {
                    "winner_branch": None,
                    "confidence": 0.0,
                    "reasons": ["JSON parse failed"],
                    "fatal": False,
                    "verified_answer": None,
                    "raw_text": out_txt,
                }

        winner = data.get("winner_branch", None)
        conf = data.get("confidence", 0.0)
        reasons = data.get("reasons", [])
        fatal = bool(data.get("fatal", False))
        # solve finalizer: the judge's own independently-derived answer (may be absent)
        verified = data.get("verified_answer", data.get("my_answer", None))

        if not isinstance(reasons, list):
            reasons = [str(reasons)]
        if not isinstance(conf, (int, float)):
            conf = 0.0
        if not isinstance(winner, int):
            winner = None

        return {
            "winner_branch": winner,
            "confidence": float(conf),
            "reasons": reasons,
            "fatal": fatal,
            "verified_answer": (None if verified is None else str(verified).strip()),
            "raw_text": out_txt,
        }

    def choose_branch_batch(
        self,
        questions: List[str],
        packets_list: List[List[Dict[str, Any]]],
        batch_size: int = 32,
    ) -> List[Dict[str, Any]]:
        prompts = [
            self.build_chat_prompt(question, packets)
            for question, packets in zip(questions, packets_list)
        ]
        self._audit_in_tok += sum(self.count_tokens(p) for p in prompts)

        outs: List[str] = []
        for start in range(0, len(prompts), max(1, batch_size)):
            chunk = prompts[start : start + max(1, batch_size)]
            outs.extend(self._generate_batch(chunk))

        self._audit_out_tok += sum(self.count_tokens(o or "") for o in outs)
        return [self.parse_decision(o or "") for o in outs]

    def choose_branch(self, question: str, packets: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        Returns dict with keys:
          winner_branch (int or None)
          confidence (float)
          reasons (list)
          fatal (bool)
          raw_text (str)
        """
        prompt = self.build_chat_prompt(question, packets)
        self._audit_in_tok += self.count_tokens(prompt)

        out_txt = self._generate_batch([prompt])[0] or ""
        self._audit_out_tok += self.count_tokens(out_txt)

        return self.parse_decision(out_txt)

    @staticmethod
    def _build_prompt(question: str, packets: List[Dict[str, Any]]) -> str:
        """
        Multi-way choice prompt at a divergence node.
        Important: we DO NOT force answer correctness by voting;
        we focus on reasoning quality and constraint adherence.
        """
        blocks = []
        for p in packets:
            b = p["branch_idx"]
            ctx = "\n".join(f"- {s}" for s in p["context_steps"])
            evd = "\n".join(f"- {s}" for s in p["evidence_steps"])
            ansd = p.get("answer_dist", {})
            ansd_str = ", ".join([f"{k}:{v}" for k, v in list(ansd.items())[:5]]) if ansd else "N/A"

            blocks.append(
                f"[Branch {b}]\n"
                f"Support: {p['support']}\n"
                f"Context (shared prefix, last steps):\n{ctx if ctx else '(none)'}\n\n"
                f"Branch evidence (next steps):\n{evd if evd else '(none)'}\n\n"
                f"Answer distribution among agents on this branch (hint only): {ansd_str}\n"
            )

        body = "\n\n".join(blocks)
        prompt = (
            "You are a Process Auditor for math reasoning.\n"
            "You will see multiple candidate BRANCHES that diverge from a shared reasoning prefix.\n"
            "Select the branch that is most reliable based on PROCESS QUALITY, not popularity.\n\n"
            "Evaluate branches using:\n"
            "1) Factual integrity: correct arithmetic/algebra, no obvious calculation errors.\n"
            "2) Logical coherence: steps follow, no leaps or contradictions.\n"
            "3) Constraint coverage: respects the question, units, bounds, required format.\n"
            "4) Assumption validity: assumptions explicit and reasonable.\n"
            "5) Trace hygiene: concise and evidence-dense.\n\n"
            "Return STRICT JSON only:\n"
            '{"winner_branch": int, "confidence": float, "fatal": bool, "reasons": [string, ...]}\n'
            "- winner_branch must be one of the shown branch indices.\n"
            "- confidence in [0,1].\n"
            "- fatal=true only if a branch has a clear fatal flaw (e.g., impossible constraint, wrong key computation).\n\n"
            f"Original Problem:\n{question}\n\n"
            "=== Candidate Branches ===\n"
            f"{body}\n"
        )
        return prompt

    @staticmethod
    def _build_prompt_qa(question: str, packets: List[Dict[str, Any]]) -> str:
        """Free-form QA divergence-choice prompt.

        Same non-voting fork-judgment as _build_prompt (rubric), but framed for
        open-ended factual / multi-hop QA rather than math: pick the branch whose
        reasoning chain most soundly and factually answers the question. The answer
        distribution is shown because in free-form QA the candidate ANSWER text is the
        object of judgment (unlike a shared numeric). Not popularity-based.
        """
        blocks = []
        for p in packets:
            b = p["branch_idx"]
            ctx = "\n".join(f"- {s}" for s in p["context_steps"])
            evd = "\n".join(f"- {s}" for s in p["evidence_steps"])
            ansd = p.get("answer_dist", {})
            ansd_str = ", ".join([f"{k}:{v}" for k, v in list(ansd.items())[:5]]) if ansd else "N/A"
            blocks.append(
                f"[Branch {b}]\n"
                f"Support: {p['support']}\n"
                f"Context (shared prefix, last steps):\n{ctx if ctx else '(none)'}\n\n"
                f"Branch evidence (next steps):\n{evd if evd else '(none)'}\n\n"
                f"Candidate answer(s) on this branch: {ansd_str}\n"
            )
        body = "\n\n".join(blocks)
        prompt = (
            "You are a careful fact-checker adjudicating a question-answering task.\n"
            "Several candidate BRANCHES diverge from a shared reasoning prefix; each reaches "
            "an answer to the question. Select the branch whose reasoning most soundly and "
            "FACTUALLY answers the exact question asked — judge by correctness of the "
            "reasoning, NOT by how many agents chose it.\n\n"
            "Evaluate branches using:\n"
            "1) Factual accuracy: the intermediate facts and the final answer are correct.\n"
            "2) Answers the exact question: resolves the specific entity/relation/quantity "
            "asked (watch for near-miss entities, wrong hop, or answering a related question).\n"
            "3) Logical coherence: each hop/step follows; no unsupported leaps or hallucinated "
            "entities.\n"
            "4) Specificity: the final answer is a concrete, correctly-named answer (not vague).\n\n"
            "Return STRICT JSON only:\n"
            '{"winner_branch": int, "confidence": float, "fatal": bool, "reasons": [string, ...]}\n'
            "- winner_branch must be one of the shown branch indices.\n"
            "- confidence in [0,1].\n"
            "- fatal=true only if a branch has a clear fatal flaw (wrong entity, broken hop, "
            "contradicts a stated fact).\n\n"
            f"Question:\n{question}\n\n"
            "=== Candidate Branches ===\n"
            f"{body}\n"
        )
        return prompt

    @staticmethod
    def _build_prompt_rubric_cot(question: str, packets: List[Dict[str, Any]]) -> str:
        """
        Same divergence-choice task as _build_prompt (rubric), but instructs the
        judge to REASON AT LENGTH first (per-branch analysis) before committing the
        verdict, giving it a larger token budget / explicit chain-of-thought. Meant to
        run prompt-only (the terse-ACPO LoRA emits empty reasons and ignores the budget).
        """
        blocks = []
        for p in packets:
            b = p["branch_idx"]
            ctx = "\n".join(f"- {s}" for s in p["context_steps"])
            evd = "\n".join(f"- {s}" for s in p["evidence_steps"])
            ansd = p.get("answer_dist", {})
            ansd_str = ", ".join([f"{k}:{v}" for k, v in list(ansd.items())[:5]]) if ansd else "N/A"
            blocks.append(
                f"[Branch {b}]\n"
                f"Support: {p['support']}\n"
                f"Context (shared prefix, last steps):\n{ctx if ctx else '(none)'}\n\n"
                f"Branch evidence (next steps):\n{evd if evd else '(none)'}\n\n"
                f"Answer distribution among agents on this branch (hint only): {ansd_str}\n"
            )
        body = "\n\n".join(blocks)
        prompt = (
            "You are a Process Auditor for math reasoning.\n"
            "You will see multiple candidate BRANCHES that diverge from a shared reasoning prefix.\n"
            "Select the branch that is most reliable based on PROCESS QUALITY, not popularity.\n\n"
            "Think carefully and SHOW YOUR WORK. For EACH branch, work through its next steps:\n"
            "  - Re-check every arithmetic/algebra operation the branch performs.\n"
            "  - Verify each step follows logically from the shared prefix and the question.\n"
            "  - Check units, bounds, and the required answer format.\n"
            "  - Flag the first step (if any) that is wrong, and say why.\n"
            "Reason at whatever length you need; do not rush to a verdict.\n\n"
            "After your analysis, return the verdict as STRICT JSON on the FINAL line:\n"
            '{"winner_branch": int, "confidence": float, "fatal": bool, "reasons": [string, ...]}\n'
            "- winner_branch must be one of the shown branch indices (the one whose process survives your checks).\n"
            "- confidence in [0,1].\n"
            "- fatal=true only if a branch has a clear fatal flaw.\n\n"
            f"Original Problem:\n{question}\n\n"
            "=== Candidate Branches ===\n"
            f"{body}\n"
        )
        return prompt

    @staticmethod
    def _build_prompt_verify(question: str, packets: List[Dict[str, Any]]) -> str:
        """
        Answer-verification prompt. Instead of judging debate rhetoric, the auditor is
        asked to (1) identify the target quantity, (2) for each branch check whether the branch's
        stated FINAL ANSWER is actually supported by its own computation chain, and (3) prefer the
        branch whose arithmetic it can verify. Requires reasons to cite a concrete number/step so
        confidence is grounded rather than generic. Uses tail_steps / final_answers when present.
        """
        blocks = []
        for p in packets:
            b = p["branch_idx"]
            ctx = "\n".join(f"- {s}" for s in p["context_steps"])
            evd = "\n".join(f"- {s}" for s in p["evidence_steps"])
            tail = "\n".join(f"- {s}" for s in p.get("tail_steps", []))
            fa = p.get("final_answers", {}) or p.get("answer_dist", {})
            fa_str = ", ".join([f"{k} (x{v})" for k, v in list(fa.items())[:5]]) if fa else "N/A"

            blocks.append(
                f"[Branch {b}]\n"
                f"Divergence point (where this branch departs):\n{evd if evd else '(none)'}\n\n"
                f"Computation chain just before this branch's answer:\n{tail if tail else '(none)'}\n\n"
                f"This branch's final answer(s): {fa_str}\n"
            )

        shared_ctx = "\n".join(f"- {s}" for s in (packets[0]["context_steps"] if packets else []))
        body = "\n\n".join(blocks)
        prompt = (
            "You are a math answer verifier. Several reasoning BRANCHES share the same prefix and\n"
            "then diverge, reaching possibly different final answers. Your job is to pick the branch\n"
            "whose FINAL ANSWER is actually correct for the problem.\n\n"
            "Method (do this silently, then output JSON):\n"
            "1) Read the problem and state the exact target quantity and its units.\n"
            "2) For EACH branch, check whether its 'computation chain' correctly and completely\n"
            "   produces its stated final answer for THAT target quantity. Recompute the key\n"
            "   arithmetic yourself where possible.\n"
            "3) Reject a branch if: its arithmetic is wrong, it answers a different quantity, it\n"
            "   drops a constraint, or it merely asserts another branch is wrong without a correct\n"
            "   computation of its own.\n"
            "4) Pick the branch you can VERIFY as correct. If two branches reach the same verified\n"
            "   answer, pick the clearer one. Do not pick a branch just because more agents took it.\n\n"
            "Return STRICT JSON only:\n"
            '{"target": string, "winner_branch": int, "verified_answer": string, "confidence": float, "fatal": bool, "reasons": [string, ...]}\n'
            "- winner_branch must be one of the shown branch indices.\n"
            "- verified_answer = the final answer you believe is correct.\n"
            "- Each reason MUST cite a concrete number or computed step (not generic praise).\n"
            "- confidence in [0,1]: high ONLY if you actually verified the winning branch's arithmetic;\n"
            "  use <=0.5 if the evidence is insufficient to verify.\n"
            "- fatal=true only if the winning branch fixes a clear arithmetic/constraint error in a rival.\n\n"
            f"Original Problem:\n{question}\n\n"
            f"Shared reasoning so far (prefix):\n{shared_ctx if shared_ctx else '(none)'}\n\n"
            "=== Candidate Branches ===\n"
            f"{body}\n"
        )
        return prompt

    @staticmethod
    def _build_prompt_solve(question: str, packets: List[Dict[str, Any]]) -> str:
        """
        Independent-solve finalizer prompt. Used ONLY at the terminal 2-survivor decision.

        Instead of judging which agent's rhetoric/critique is more convincing (which lets a
        confident but WRONG critique overturn a correct majority = the observed 'damage' mode),
        the judge is told to IGNORE the candidates while solving: read the problem, solve it
        from scratch itself, commit to its OWN final answer, and only THEN report which candidate
        answer (if any) its independent solution matches. Support counts are hidden so the judge
        is not anchored to popularity. The downstream code picks the candidate whose final answer
        equals `my_answer`; if it matches none, it falls back to the majority-support candidate.
        """
        blocks = []
        for p in packets:
            b = p["branch_idx"]
            fa = p.get("final_answers", {}) or p.get("answer_dist", {})
            ans_list = ", ".join(list(fa.keys())[:3]) if fa else "N/A"
            blocks.append(f"[Candidate {b}] final answer: {ans_list}")
        body = "\n".join(blocks)
        prompt = (
            "You are solving a math problem. Some other solvers have proposed candidate final\n"
            "answers (shown at the end), but they may be wrong and you must NOT trust them.\n\n"
            "Do this:\n"
            "1) Ignore the candidates for now. Read the problem and identify the exact target\n"
            "   quantity and its units.\n"
            "2) Solve the problem yourself, step by step, doing the arithmetic/algebra carefully.\n"
            "3) Commit to YOUR OWN final answer.\n"
            "4) Only now, compare your answer to the candidates and report which candidate index\n"
            "   your answer matches (or -1 if it matches none).\n\n"
            "Return STRICT JSON only:\n"
            '{"my_answer": string, "winner_branch": int, "confidence": float, "reasons": [string, ...]}\n'
            "- my_answer = your OWN independently-derived final answer (just the value).\n"
            "- winner_branch = the candidate index whose final answer equals my_answer, or -1 if none.\n"
            "- Do NOT pick a candidate just because more solvers chose it; pick based only on your\n"
            "  own solution.\n"
            "- confidence in [0,1]: how sure you are of YOUR OWN answer after solving.\n"
            "- Each reason MUST cite a concrete number or computed step from your own solution.\n\n"
            f"Problem:\n{question}\n\n"
            "=== Candidate final answers (do not trust) ===\n"
            f"{body}\n"
        )
        return prompt

    @staticmethod
    def _build_prompt_solve_mc(question: str, packets: List[Dict[str, Any]]) -> str:
        """Multiple-choice variant of the independent-solve finalizer (MMLU etc.).

        Identical mechanism to `_build_prompt_solve` (judge ignores candidates, answers
        the question itself, then matches its own choice to a surviving candidate; no
        popularity signal is shown) but the answer space is a single option LETTER, so
        `my_answer` must be exactly one of A/B/C/D. The full question text already contains
        the options. Support counts are hidden to avoid anchoring on the crowd.
        """
        blocks = []
        for p in packets:
            b = p["branch_idx"]
            fa = p.get("final_answers", {}) or p.get("answer_dist", {})
            ans_list = ", ".join(list(fa.keys())[:4]) if fa else "N/A"
            blocks.append(f"[Candidate {b}] chosen option: {ans_list}")
        body = "\n".join(blocks)
        prompt = (
            "You are answering a multiple-choice question. Some other solvers have proposed\n"
            "candidate options (shown at the end), but they may be wrong and you must NOT trust\n"
            "them.\n\n"
            "Do this:\n"
            "1) Ignore the candidates for now. Read the question and each option carefully.\n"
            "2) Reason it out yourself, step by step, checking each option against the facts.\n"
            "3) Commit to YOUR OWN single best option letter (A, B, C, or D).\n"
            "4) Only now, compare your letter to the candidates and report which candidate index\n"
            "   your letter matches (or -1 if it matches none).\n\n"
            "Return STRICT JSON only:\n"
            '{"my_answer": string, "winner_branch": int, "confidence": float, "reasons": [string, ...]}\n'
            "- my_answer = YOUR OWN chosen option, a single letter A, B, C, or D (nothing else).\n"
            "- winner_branch = the candidate index whose option equals my_answer, or -1 if none.\n"
            "- Do NOT pick a candidate just because more solvers chose it; pick based only on your\n"
            "  own reasoning.\n"
            "- confidence in [0,1]: how sure you are of YOUR OWN answer.\n"
            "- Each reason MUST cite a concrete fact or elimination from your own reasoning.\n\n"
            f"Question:\n{question}\n\n"
            "=== Candidate options (do not trust) ===\n"
            f"{body}\n"
        )
        return prompt

    @staticmethod
    def _build_prompt_critique_mc(question: str, packets: List[Dict[str, Any]]) -> str:
        """Discriminative MC finalizer (MMLU): critique each candidate's OWN reasoning.

        Unlike `solve_mc` (blind re-solve from scratch, which just re-hits the model's
        capability wall on a hard question), this shows the judge each candidate option
        TOGETHER WITH the reasoning chain that led to it, and asks the judge to audit those
        chains: find the flawed reasoning / factual error in the wrong ones and keep the
        option whose reasoning holds up. This uses the divergence structure rather than voting
        or recompute: the judge diagnoses the given solutions instead of re-deriving the answer
        blind. Output is a single option letter A/B/C/D.
        """
        # Strip the generator-facing answer-format instruction that is baked into the MMLU
        # question text (e.g. "Answer with the single option letter (A, B, C, or D) after
        # '####'."). It is noise for the judge and conflicts with the JSON output contract.
        q = re.sub(r"\n*\s*Answer with the single option letter[^\n]*", "", question).strip()

        blocks = []
        for p in packets:
            b = p["branch_idx"]
            fa = p.get("final_answers", {}) or p.get("answer_dist", {})
            opt = ", ".join(list(fa.keys())[:4]) if fa else "N/A"
            steps = p.get("context_steps", []) or p.get("evidence_steps", [])
            chain = "\n".join(f"    - {s}" for s in steps) if steps else "    (no reasoning recorded)"
            blocks.append(f"[Candidate {b}] option: {opt}\n  Its reasoning:\n{chain}")
        body = "\n\n".join(blocks)
        prompt = (
            "You are the adjudicator for a multiple-choice question. Several solvers reached\n"
            "DIFFERENT options, each shown with the reasoning that led there. The disagreement\n"
            "almost always traces to ONE flawed step in the losers: a wrong fact, an invalid\n"
            "inference, a miscalculation, or a misread option. Your job is to FIND THAT FLAW,\n"
            "not to re-answer blindly and not to count how many solvers chose each option.\n\n"
            "=== Worked example (how to reason) ===\n"
            "Q: The derivative of f(x)=x^2 at x=3 is?  (A) 3  (B) 6  (C) 9  (D) 2\n"
            "[Candidate 0] option: C\n  Its reasoning:\n    - f'(x)=x^2 so at x=3 it is 9.\n"
            "[Candidate 1] option: B\n  Its reasoning:\n    - f'(x)=2x, so at x=3 it is 6.\n"
            "Adjudication: Candidate 0's step 'f'(x)=x^2' is wrong — the power rule gives\n"
            "f'(x)=2x, not x^2. Candidate 1 applied the rule correctly. So the answer is B.\n"
            '{"my_answer": "B", "winner_branch": 1, "confidence": 0.95, "reasons": ["Candidate 0 misapplied the power rule (used x^2 instead of 2x); Candidate 1 correctly got f\'(x)=2x=6"]}\n\n'
            "=== Now do the same for the real question ===\n"
            "1) Read the question and every option carefully.\n"
            "2) For EACH candidate, audit its reasoning and name the FIRST concrete error, if any.\n"
            "3) Eliminate candidates whose reasoning contains an error. From what survives (or by\n"
            "   your own corrected reasoning if all are flawed) commit to ONE option letter.\n"
            "4) Report which candidate index matches your letter (or -1 if none).\n\n"
            "Return STRICT JSON only:\n"
            '{"my_answer": string, "winner_branch": int, "confidence": float, "reasons": [string, ...]}\n'
            "- my_answer = your chosen option, a single letter A, B, C, or D (nothing else).\n"
            "- winner_branch = the candidate index whose option equals my_answer, or -1 if none.\n"
            "- Each reason MUST cite a concrete fact-check or the specific flawed step you found.\n\n"
            f"Question:\n{q}\n\n"
            "=== Candidates and their reasoning ===\n"
            f"{body}\n"
        )
        return prompt

    @staticmethod
    def _build_prompt_checkverify(question: str, packets: List[Dict[str, Any]]) -> str:
        """
        Grounded-verification finalizer (NOT independent recompute, NOT vote).

        The two survivors reach different answers at a tied fork. Instead of solving the
        problem from scratch (the `solve` finalizer, which invites the "you just recomputed
        again" critique), the judge is given each candidate's FULL derivation and told to
        RE-EXECUTE it line by line: redo every calculation, confirm each step follows from
        the previous, and find the FIRST step that is wrong (if any). A candidate passes
        only if every step checks out; the judge then picks the candidate that survives
        verification. The check is anchored on the provided reasoning, so the decision is a
        diagnosis of the two existing solutions, not a fresh solve and not a majority count.
        Output may be long (write the per-candidate check out in full) before the JSON.
        """
        blocks = []
        for p in packets:
            b = p["branch_idx"]
            steps = p.get("context_steps", []) or p.get("evidence_steps", [])
            chain = "\n".join(f"  step {i+1}: {s}" for i, s in enumerate(steps)) if steps else "  (no steps recorded)"
            fa = p.get("final_answers", {}) or p.get("answer_dist", {})
            fa_str = ", ".join(list(fa.keys())[:3]) if fa else "N/A"
            blocks.append(
                f"[Candidate {b}] final answer: {fa_str}\n"
                f"Its full derivation:\n{chain}\n"
            )
        body = "\n\n".join(blocks)
        prompt = (
            "Two candidate solutions to a math problem reached DIFFERENT final answers. Exactly\n"
            "one line of reasoning is (usually) correct. Your job is to decide which candidate is\n"
            "correct by AUDITING their given derivations -- not by solving the problem from scratch\n"
            "and not by counting how many solvers chose each.\n\n"
            "Method (write it out in full; you have as much space as you need):\n"
            "1) State the exact target quantity and its units.\n"
            "2) For EACH candidate, re-execute its derivation step by step: redo every arithmetic\n"
            "   or algebraic operation yourself, and check that each step correctly follows from the\n"
            "   previous ones and from the problem. Explicitly recompute the numbers.\n"
            "3) For each candidate, report the FIRST step that is wrong (a miscalculation, a dropped\n"
            "   constraint, answering the wrong quantity), or state that all its steps check out.\n"
            "4) A candidate PASSES only if every step checks out and its final answer follows.\n"
            "5) Pick the candidate that passes verification. If exactly one passes, pick it. If both\n"
            "   pass (or both fail), pick the one whose steps you were able to verify most completely,\n"
            "   redoing the decisive computation to break the tie. Never pick on popularity.\n\n"
            "After the audit, return STRICT JSON on its own line:\n"
            '{"target": string, "check_0": string, "check_1": string, "winner_branch": int, '
            '"verified_answer": string, "confidence": float, "reasons": [string, ...]}\n'
            "- winner_branch = the index of the candidate that passed verification.\n"
            "- verified_answer = that candidate's final answer (the value).\n"
            "- check_0 / check_1 = one line each: 'valid' or the first wrong step you found.\n"
            "- Each reason MUST cite a concrete number you recomputed while auditing.\n"
            "- confidence in [0,1]: high ONLY if you actually re-executed the winning derivation.\n\n"
            f"Problem:\n{question}\n\n"
            "=== Candidate solutions to audit ===\n"
            f"{body}\n"
        )
        return prompt

    @staticmethod
    def _build_prompt_solve2(question: str, packets: List[Dict[str, Any]]) -> str:
        """
        Independent-solve finalizer with an explicit SELF-VERIFICATION step.

        Same as `solve` (ignore candidates, derive own answer, hide support counts), but
        the judge must re-check its own work before committing: recompute the key steps a
        second way and confirm the target quantity/units. The single-pass self-check is meant
        to raise solve precision at tied forks without resampling.
        """
        blocks = []
        for p in packets:
            b = p["branch_idx"]
            fa = p.get("final_answers", {}) or p.get("answer_dist", {})
            ans_list = ", ".join(list(fa.keys())[:3]) if fa else "N/A"
            blocks.append(f"[Candidate {b}] final answer: {ans_list}")
        body = "\n".join(blocks)
        prompt = (
            "You are solving a math problem. Some other solvers have proposed candidate final\n"
            "answers (shown at the end), but they may be wrong and you must NOT trust them.\n\n"
            "Do this:\n"
            "1) Ignore the candidates for now. Read the problem and identify the exact target\n"
            "   quantity and its units.\n"
            "2) Solve the problem yourself, step by step, doing the arithmetic/algebra carefully.\n"
            "3) VERIFY your work before committing: recompute the decisive step(s) a second,\n"
            "   independent way (e.g. re-add the terms in a different order, substitute your\n"
            "   answer back into the problem, or sanity-check the magnitude and units). If the\n"
            "   check disagrees with your first pass, find the mistake and redo the solution.\n"
            "4) Commit to YOUR OWN final answer only after it survives the check.\n"
            "5) Only now, compare your answer to the candidates and report which candidate index\n"
            "   your answer matches (or -1 if it matches none).\n\n"
            "Return STRICT JSON only:\n"
            '{"my_answer": string, "winner_branch": int, "confidence": float, "reasons": [string, ...]}\n'
            "- my_answer = your OWN independently-derived, self-verified final answer (just the value).\n"
            "- winner_branch = the candidate index whose final answer equals my_answer, or -1 if none.\n"
            "- Do NOT pick a candidate just because more solvers chose it; pick based only on your\n"
            "  own solution.\n"
            "- confidence in [0,1]: how sure you are of YOUR OWN answer after the verification.\n"
            "- At least one reason MUST state the verification check you ran and its result.\n\n"
            f"Problem:\n{question}\n\n"
            "=== Candidate final answers (do not trust) ===\n"
            f"{body}\n"
        )
        return prompt
