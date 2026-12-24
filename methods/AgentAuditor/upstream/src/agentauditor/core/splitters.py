"""Step splitters: rule-based (v1 / structured math) and model-based (OpenAI-style)."""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from typing import Any, Dict, List, Optional


@dataclass
class OpenAISplitConfig:
    # OpenAI call
    max_new_tokens: int = 400
    temperature: float = 0.0

    # step shaping (post-processing)
    max_steps: int = 30
    min_step_chars: int = 8
    short_char_thresh: int = 28
    normalize_whitespace: bool = True

    # input truncation safety (avoid extremely long reasoning)
    max_input_chars: int = 8000

    # LLM instructions
    target_step_range: str = "6-15"
    keep_equations_atomic: bool = True

    debug: bool = False


class OpenAIStepSplitter:
    """
    OpenAI-based step splitter.

    Usage:
        splitter = OpenAIStepSplitter(wrapper, cfg=OpenAISplitConfig(), fallback_splitter=rule_splitter)
        steps = splitter.split(reasoning_text)

    wrapper must provide:
        - generate(prompt, max_new_tokens, temperature, desc=None) -> str
        - generate_batch(prompts, max_new_tokens, temperature, desc=None) -> List[str]  (optional but recommended)
    """

    _JSON_RE = re.compile(r"\[.*\]", re.S)  # capture a JSON array
    _BULLET_RE = re.compile(r"^\s*(?:[-*•]+|\d+\s*[\.\)]|Step\s*\d+[:\.\)])\s+", re.I)

    def __init__(
        self,
        wrapper: Any,
        cfg: Optional[OpenAISplitConfig] = None,
        fallback_splitter: Optional[Any] = None,
    ):
        self.wrapper = wrapper
        self.cfg = cfg or OpenAISplitConfig()
        self.fallback = fallback_splitter
        self._cache: Dict[str, List[str]] = {}
        
    # ----------------------------
    # Public API
    # ----------------------------
    def split(self, text: str) -> List[str]:
        
        if not text or not text.strip():
            return []
        
        key = self._hash(text)
        if key in self._cache:
            return self._cache[key]
        
        prompt = self._build_prompt(text)
        out = ""
        try:
            out = self.wrapper.generate(
                prompt,
                max_new_tokens=self.cfg.max_new_tokens,
                temperature=self.cfg.temperature,
                desc="OpenAI Step Split" if self.cfg.debug else None,
            )
        except Exception as e:
            if self.cfg.debug:
                print(f"[OpenAIStepSplitter] generation failed: {type(e).__name__}: {e}")
            steps = self._postprocess_steps(self._fallback(text))
            self._cache[key] = steps
            return steps

        steps = self._parse_steps(out)
        if not steps:
            if self.cfg.debug:
                print("[OpenAIStepSplitter] Parse failed, fallback.")
                print("Raw output (head):", (out or "")[:400])
            steps = self._fallback(text)
        
        steps = self._postprocess_steps(steps)
        self._cache[key] = steps
        return steps

    def split_batch(self, texts: List[str], desc: Optional[str] = None) -> List[List[str]]:
        """Optional batch API for speed; falls back per item if parsing fails."""
        if not texts:
            return []

        results: List[List[str]] = [[] for _ in texts]
        prompts: List[str] = []
        idx_map: List[int] = []

        # cache hits first
        for i, t in enumerate(texts):
            if not t or not t.strip():
                results[i] = []
                continue
            key = self._hash(t)
            if key in self._cache:
                results[i] = self._cache[key]
            else:
                prompts.append(self._build_prompt(t))
                idx_map.append(i)

        if not prompts:
            return results

        # if wrapper supports batch, use it; else call split() one by one
        if hasattr(self.wrapper, "generate_batch"):
            outs = self.wrapper.generate_batch(
                prompts,
                max_new_tokens=self.cfg.max_new_tokens,
                temperature=self.cfg.temperature,
                desc=desc or "OpenAI Step Split (batch)",
            )
            for i_out, raw in enumerate(outs):
                i = idx_map[i_out]
                t = texts[i]
                steps = self._parse_steps(raw)
                if not steps:
                    steps = self._fallback(t)
                steps = self._postprocess_steps(steps)
                self._cache[self._hash(t)] = steps
                results[i] = steps
        else:
            # slow fallback
            for i in idx_map:
                results[i] = self.split(texts[i])
        
        return results 

    # ----------------------------
    # Prompt / Parsing
    # ----------------------------
    def _build_prompt(self, text: str) -> str:
        cfg = self.cfg
        t = text.strip()
        if len(t) > cfg.max_input_chars:
            t = t[: cfg.max_input_chars] + "\n\n[TRUNCATED]\n"

        instructions = f"""
You are a step segmenter for math reasoning traces.

Task:
- Split the given reasoning text into a list of coherent steps.
- Each step should be a meaningful semantic chunk (not too tiny, not too long).
- Prefer {cfg.target_step_range} steps when possible.
- Preserve equation lines / transformations as atomic steps when possible.
- Merge trivial filler lines into neighboring steps.
- Do NOT add new content; ONLY reorganize.

Output format (STRICT):
Return ONLY a JSON array of strings, like:
["step 1 ...", "step 2 ...", ...]
No markdown, no extra keys, no commentary.

Rules:
- Keep LaTeX and math symbols as-is.
- If the text includes "\\boxed{{...}}", keep it within the step where it appears (do not delete it).
- If you cannot split well, return a single-element list with the original text.
""".strip()

        return f"{instructions}\n\n=== REASONING TEXT ===\n{t}\n"

    def _parse_steps(self, model_output: str) -> List[str]:
        if not model_output:
            return []
        s = model_output.strip()

        # If wrapper returns error string, treat as failure
        if s.startswith("[ERROR]"):
            return []

        # Try strict json loads first
        try:
            data = json.loads(s)
            if isinstance(data, list) and all(isinstance(x, str) for x in data):
                return data
        except Exception:
            pass

        # Try extracting first JSON array substring
        m = self._JSON_RE.search(s)
        if not m:
            return []
        try:
            data = json.loads(m.group(0))
            if isinstance(data, list) and all(isinstance(x, str) for x in data):
                return data
        except Exception:
            return []

        return []

    def _postprocess_steps(self, steps: List[str]) -> List[str]:
        cfg = self.cfg
        if not steps:
            return []

        out: List[str] = []
        for st in steps:
            if not st:
                continue
            s = st.strip()
            if cfg.normalize_whitespace:
                s = re.sub(r"\s+", " ", s).strip()
            if s:
                out.append(s)

        if not out:
            return []

        # Merge ultra-short fragments into previous step
        merged: List[str] = []
        for s in out:
            if not merged:
                merged.append(s)
                continue
            if len(s) < cfg.short_char_thresh:
                merged[-1] = (merged[-1] + " " + s).strip()
            else:
                merged.append(s)

        # Enforce min_step_chars by merging small leftovers
        final: List[str] = []
        buf = ""
        for s in merged:
            if len(s) < cfg.min_step_chars:
                buf = (buf + " " + s).strip()
                continue
            if buf:
                s = (buf + " " + s).strip()
                buf = ""
            final.append(s)
        if buf:
            if final:
                final[-1] = (final[-1] + " " + buf).strip()
            else:
                final = [buf]

        # Cap
        if cfg.max_steps > 0 and len(final) > cfg.max_steps:
            final = final[: cfg.max_steps]

        return final

    # ----------------------------
    # Fallback
    # ----------------------------
    def _fallback(self, text: str) -> List[str]:
        if self.fallback is not None and hasattr(self.fallback, "split"):
            try:
                return self.fallback.split(text)
            except Exception:
                pass

        # minimal emergency splitter: blank lines + bullet lines
        t = text.strip().replace("\r\n", "\n").replace("\r", "\n")
        blocks = [b.strip() for b in t.split("\n\n") if b.strip()]
        steps: List[str] = []
        for blk in blocks:
            lines = [ln.strip() for ln in blk.split("\n") if ln.strip()]
            cur: List[str] = []
            for ln in lines:
                if self._BULLET_RE.match(ln) and cur:
                    steps.append(" ".join(cur).strip())
                    cur = [ln]
                else:
                    cur.append(ln)
            if cur:
                steps.append(" ".join(cur).strip())

        # shape
        return self._postprocess_steps(steps) if steps else [text.strip()]

    @staticmethod
    def _hash(text: str) -> str:
        return hashlib.sha1(text.encode("utf-8", errors="ignore")).hexdigest()


@dataclass
class StepSplitConfig:
    # length controls
    min_step_chars: int = 8
    short_char_thresh: int = 28
    max_step_chars: int = 600
    max_steps: int = 40

    # sentence boundary fallback
    enable_sentence_fallback: bool = True
    sentence_split_min_chars: int = 220

    # conclusion/transition triggers
    keep_leading_connectors: bool = True
    connector_as_boundary: bool = True

    # normalization
    normalize_whitespace: bool = True
    canonicalize_numbers: bool = False    # replace numbers with <NUM>

    # noise filtering
    drop_fillers: bool = True
    filler_min_len: int = 80


class StepSplitter:
    """
    Rule-based step splitter for math reasoning traces.

    Design goals:
    - Prefer strong structural boundaries: blank lines, bullets/enumerations, step markers.
    - Preserve math/equation lines as atomic blocks when possible.
    - Merge overly-short fragments to avoid noisy trees.
    """

    _RE_CODEBLOCK = re.compile(r"```.*?```", re.S)

    # bullets / enumerations / step markers
    _RE_BULLET = re.compile(
        r"^\s*(?:[-*•]+|\d+\s*[\.\)]|[A-Za-z]\s*[\.\)]|Step\s*\d+[:\.\)]|Round\s*\d+[:\.\)])\s+",
        re.I,
    )

    # headings-like markers
    _RE_HEADING = re.compile(r"^\s*(?:###|##|#)\s+", re.I)

    # equation-like line (very common in math traces)
    _RE_EQUATION_LINE = re.compile(
        r"^\s*(?:\\\[|\\\(|\$\$|\$)?\s*[^=\n]{0,80}\s*=\s*.+", re.I
    )

    # latex fraction / math heavy
    _RE_MATH_HEAVY = re.compile(r"(\\frac|\\cdot|\\times|\\sum|\\prod|\\left|\\right|\$)")

    # connectors that often indicate a new reasoning chunk
    _RE_CONNECTOR = re.compile(
        r"^\s*(Therefore|Thus|So|Hence|Finally|In conclusion|As a result|Now|Next|Then)\b[:,]?\s*",
        re.I,
    )

    # weak sentence boundary (fallback only)
    _RE_SENT_BOUND = re.compile(r"(?<=[\.\?!;:])\s+(?=[A-Z\(\[])", re.M)

    # numbers (optional canonicalization)
    _RE_NUMBER = re.compile(r"[-+]?\d+(?:,\d{3})*(?:\.\d+)?")

    # filler/noise patterns (tuned for LLM traces)
    _FILLER_PATTERNS = [
        r"^I (will|can) (re-)?(evaluate|recheck|recalculate|solve|try)\b",
        r"^Let('?s)? (solve|compute|calculate|work)\b",
        r"^Comparing my previous reasoning\b",
        r"^Based on the previous responses\b",
        r"^It seems that\b",
        r"^We (see|have|need)\b.*(step by step)\b",
        r"^I'll (now|then)\b",
        r"^In summary\b",
    ]
    _RE_FILLER = re.compile("|".join(_FILLER_PATTERNS), re.I)

    def __init__(self, cfg: Optional[StepSplitConfig] = None):
        self.cfg = cfg or StepSplitConfig()

    def split(self, text: str) -> List[str]:
        if not text:
            return []

        t = text

        # 0) remove fenced code blocks
        t = re.sub(self._RE_CODEBLOCK, " ", t)

        # 1) normalize
        if self.cfg.normalize_whitespace:
            t = t.replace("\r\n", "\n").replace("\r", "\n")
            t = re.sub(r"\n{3,}", "\n\n", t)
            t = "\n".join(line.rstrip() for line in t.split("\n"))

        if self.cfg.canonicalize_numbers:
            t = self._RE_NUMBER.sub("<NUM>", t)

        # 2) initial strong split into "blocks" by blank line
        blocks = [b.strip() for b in t.split("\n\n") if b.strip()]

        # 3) inside each block, do line-level parsing:
        #    - if bullet/enum/heading/equation line => force boundary
        raw_steps: List[str] = []
        for blk in blocks:
            lines = [ln.strip() for ln in blk.split("\n") if ln.strip()]
            if not lines:
                continue

            cur: List[str] = []
            for ln in lines:
                is_boundary = (
                    bool(self._RE_BULLET.match(ln))
                    or bool(self._RE_HEADING.match(ln))
                    or bool(self._RE_EQUATION_LINE.match(ln))
                    or (self.cfg.connector_as_boundary and bool(self._RE_CONNECTOR.match(ln)))
                )

                if is_boundary and cur:
                    raw_steps.append(" ".join(cur).strip())
                    cur = [ln]
                else:
                    cur.append(ln)

            if cur:
                raw_steps.append(" ".join(cur).strip())

        # 4) optional: sentence fallback split for overly-long steps
        steps: List[str] = []
        for s in raw_steps:
            s = s.strip()
            if not s:
                continue
            if (
                self.cfg.enable_sentence_fallback
                and len(s) >= self.cfg.sentence_split_min_chars
                and not self._RE_MATH_HEAVY.search(s)  # avoid splitting math-heavy paragraphs too much
            ):
                parts = [p.strip() for p in self._RE_SENT_BOUND.split(s) if p.strip()]
                if len(parts) > 1:
                    steps.extend(parts)
                else:
                    steps.append(s)
            else:
                steps.append(s)

        # 5) cleanup + drop/merge noise
        steps = self._cleanup_and_merge(steps)

        # 6) cap
        if len(steps) > self.cfg.max_steps:
            steps = steps[: self.cfg.max_steps]

        return steps

    def _cleanup_and_merge(self, steps: List[str]) -> List[str]:
        cfg = self.cfg

        # a) strip + drop short filler lines
        cleaned: List[str] = []
        for s in steps:
            s = re.sub(r"\s+", " ", s).strip()
            if not s:
                continue
            if cfg.drop_fillers and len(s) <= cfg.filler_min_len and self._RE_FILLER.search(s):
                continue
            cleaned.append(s)

        if not cleaned:
            return []

        # b) merge overly short fragments into the previous step
        merged: List[str] = []
        for s in cleaned:
            if not merged:
                merged.append(s)
                continue
            if len(s) < cfg.short_char_thresh:
                merged[-1] = (merged[-1] + " " + s).strip()
            else:
                merged.append(s)

        # c) ensure min_step_chars by merging forward/backward
        final: List[str] = []
        buf = ""
        for s in merged:
            if len(s) < cfg.min_step_chars:
                buf = (buf + " " + s).strip()
                continue
            if buf:
                s = (buf + " " + s).strip()
                buf = ""
            final.append(s)

        if buf:
            if final:
                final[-1] = (final[-1] + " " + buf).strip()
            else:
                final = [buf]

        # d) split very long steps
        if cfg.max_step_chars > 0:
            final = self._split_very_long(final, cfg.max_step_chars)

        # e) keep leading connectors as separate steps
        if cfg.keep_leading_connectors:
            final = self._separate_leading_connectors(final)

        return [s.strip() for s in final if s.strip()]

    def _split_very_long(self, steps: List[str], max_chars: int) -> List[str]:
        out: List[str] = []
        for s in steps:
            if len(s) <= max_chars:
                out.append(s)
                continue

            # try splitting by "Therefore/Thus/So/Next/Then" occurrences
            chunks = self._split_by_connectors(s)
            if len(chunks) == 1:
                out.append(s)
            else:
                out.extend(chunks)
        return out

    def _split_by_connectors(self, s: str) -> List[str]:
        # split when connector appears in middle (keep connector with the new chunk)
        parts: List[str] = []
        cur = []
        tokens = s.split(" ")
        for w in tokens:
            if self._RE_CONNECTOR.match(w) and cur:
                parts.append(" ".join(cur).strip())
                cur = [w]
            else:
                cur.append(w)
        if cur:
            parts.append(" ".join(cur).strip())
        # only accept if it actually reduced size meaningfully
        if len(parts) >= 2 and max(len(p) for p in parts) < len(s):
            return parts
        return [s]

    def _separate_leading_connectors(self, steps: List[str]) -> List[str]:
        out: List[str] = []
        for s in steps:
            m = self._RE_CONNECTOR.match(s)
            if m and len(s) > 30:
                # if connector leads a long sentence, keep as-is (usually fine)
                out.append(s)
            else:
                out.append(s)
        return out


class _LocalSplitterLLMAdapter:
    """Adapts an already-loaded generation wrapper (vLLM / Llama / OpenAI) to the tiny
    interface the LLM step-splitter expects: generate()/generate_batch() that accept
    (and ignore) a `desc` kwarg. This lets `--splitter llm` reuse the SAME model that is
    already loaded for adjudication, instead of requiring a separate OpenAI endpoint."""

    def __init__(self, llm):
        self.llm = llm

    def generate(self, prompt, max_new_tokens=400, temperature=0.0, desc=None):
        return self.llm.generate(prompt, max_new_tokens=max_new_tokens, temperature=temperature)

    def generate_batch(self, prompts, max_new_tokens=400, temperature=0.0, desc=None):
        return self.llm.generate_batch(prompts, max_new_tokens=max_new_tokens, temperature=temperature)


class StepSplitterV1:
    """
    Rule-based step splitter:
    - split by blank lines / newlines
    - split by bullets / numbering
    - fallback split by ". " for long segments
    - merge tiny fragments
    """

    BULLET_RE = re.compile(
        r"(^\s*(?:\d+\.\s+|\d+\)\s+|[-•]\s+|Step\s*\d+\s*:\s+))",
        re.IGNORECASE | re.MULTILINE
    )

    def __init__(self, min_chars: int = 8, merge_short: bool = True, short_char_thresh: int = 25):
        self.min_chars = min_chars
        self.merge_short = merge_short
        self.short_char_thresh = short_char_thresh

    def split(self, reasoning: str) -> List[str]:
        txt = (reasoning or "").strip()
        if not txt:
            return []

        # 1) primary split by blank lines/newlines
        parts = []
        for block in re.split(r"\n\s*\n", txt):
            block = block.strip()
            if not block:
                continue
            # further split by newline (keeps robustness)
            for line in block.split("\n"):
                line = line.strip()
                if line:
                    parts.append(line)

        # 2) if bullet patterns exist, re-segment accordingly
        parts2 = []
        buf = ""
        for p in parts:
            if self.BULLET_RE.search(p) and buf:
                parts2.append(buf.strip())
                buf = p
            else:
                if buf:
                    buf += " " + p
                else:
                    buf = p
        if buf:
            parts2.append(buf.strip())

        # 3) fallback: split very long chunks by ". "
        parts3 = []
        for p in parts2:
            if len(p) > 350 and ". " in p:
                segs = [s.strip() for s in p.split(". ") if s.strip()]
                # put back period information lightly
                for i, s in enumerate(segs):
                    if i < len(segs) - 1 and not s.endswith("."):
                        s = s + "."
                    parts3.append(s)
            else:
                parts3.append(p)

        # 4) clean + filter too short
        cleaned = [self._clean(x) for x in parts3]
        cleaned = [x for x in cleaned if len(x) >= self.min_chars]

        # 5) merge consecutive short pieces
        if self.merge_short:
            merged = []
            buf = ""
            for s in cleaned:
                if len(s) < self.short_char_thresh:
                    buf = (buf + " " + s).strip() if buf else s
                else:
                    if buf:
                        merged.append(buf.strip())
                        buf = ""
                    merged.append(s)
            if buf:
                merged.append(buf.strip())
            cleaned = merged

        return cleaned

    @staticmethod
    def _clean(s: str) -> str:
        s = re.sub(r"\s+", " ", s).strip()
        return s


class MathStepExtractor:
    """
    Rule-based math-focused step extractor.

    It labels raw trace fragments and keeps only math-useful steps for trie
    insertion. The merge embedding uses canonical_text, while audit packets keep
    readable raw/clean text as node text.
    """

    META_RE = re.compile(
        r"\b(agent\s*\d+|other agents?|previous (?:response|reasoning|answer)|"
        r"upon reviewing|comparing|i agree|made a mistake|was wrong|incorrect|"
        r"let'?s correct|my previous answer)\b",
        re.I,
    )
    FINAL_RE = re.compile(r"(\[FINAL_ANSWER\]|\\boxed|final answer|answer is|therefore)", re.I)
    EQUATION_RE = re.compile(r"-?\$?\d[\d,]*(?:\.\d+)?\s*[\+\-\*/×÷=]\s*-?\$?\d")
    NUMBER_RE = re.compile(r"-?\d[\d,]*(?:\.\d+)?")
    OP_RE = re.compile(r"[\+\-\*/×÷=]")
    UNIT_ENTITY_RE = re.compile(
        r"\b(eggs?|people|persons?|friends?|students?|dollars?|cents?|hours?|minutes?|"
        r"days?|weeks?|months?|years?|feet|miles?|pounds?|ounces?|items?|books?|pages?|"
        r"tickets?|apples?|oranges?|candies?|chairs?|tables?|pizzas?|loaves?|beans?|"
        r"percent|%)\b",
        re.I,
    )

    KEEP_TYPES = {"quantity_definition", "calculation", "constraint", "final_answer"}

    def __init__(self, min_chars: int = 8, short_char_thresh: int = 25):
        self.base = StepSplitterV1(
            min_chars=min_chars,
            merge_short=True,
            short_char_thresh=short_char_thresh,
        )

    def split(self, reasoning: str) -> List[Dict[str, Any]]:
        raw_parts = self._pre_split(reasoning or "")
        if not raw_parts:
            raw_parts = self.base.split(reasoning or "")

        steps = [self._build_step(p) for p in raw_parts]
        return [s for s in steps if s["step_type"] in self.KEEP_TYPES]

    def extract_all(self, reasoning: str) -> List[Dict[str, Any]]:
        raw_parts = self._pre_split(reasoning or "")
        if not raw_parts:
            raw_parts = self.base.split(reasoning or "")
        return [self._build_step(p) for p in raw_parts]

    def _pre_split(self, text: str) -> List[str]:
        text = (text or "").strip()
        if not text:
            return []
        parts: List[str] = []
        for line in re.split(r"\n+|(?<=[.;])\s+(?=(?:Step\s*\d+|\d+[\.\)]|[A-Z]))", text):
            line = line.strip()
            if not line:
                continue
            if len(line) > 260 and ". " in line:
                parts.extend([s.strip() + ("." if not s.strip().endswith(".") else "") for s in line.split(". ") if s.strip()])
            else:
                parts.append(line)
        cleaned = []
        for p in parts:
            p = re.sub(r"\s+", " ", p).strip()
            if len(p) >= 4:
                cleaned.append(p)
        return cleaned

    def _build_step(self, raw: str) -> Dict[str, Any]:
        from agentauditor.core.adjudicator import Adjudicator
        clean = re.sub(r"\s+", " ", raw or "").strip()
        numbers = [n.replace(",", "") for n in self.NUMBER_RE.findall(clean)]
        operators = self.OP_RE.findall(clean)
        entities = sorted(set(e.lower() for e in self.UNIT_ENTITY_RE.findall(clean)))
        has_equation = bool(self.EQUATION_RE.search(clean) or ("=" in clean and len(numbers) >= 2))
        has_arithmetic = has_equation or (len(numbers) >= 2 and bool(operators))
        is_meta = bool(self.META_RE.search(clean))
        result = self._extract_result(clean)
        is_final = (bool(self.FINAL_RE.search(clean)) or clean.startswith(Adjudicator.FINAL_PREFIX)) and bool(result or numbers)

        if is_final:
            step_type = "final_answer"
        elif has_arithmetic:
            step_type = "calculation"
        elif numbers and entities:
            step_type = "quantity_definition"
        elif self._looks_like_constraint(clean, numbers, entities):
            step_type = "constraint"
        elif is_meta:
            step_type = "meta_debate"
        else:
            step_type = "other"

        canonical = self._canonicalize(clean, step_type, numbers, operators, entities, result)
        return {
            "raw_text": raw,
            "clean_text": clean,
            "canonical_text": canonical,
            "step_type": step_type,
            "numbers": numbers,
            "operators": operators,
            "entities": entities,
            "result": result,
            "has_equation": has_equation,
            "has_arithmetic": has_arithmetic,
        }

    def _looks_like_constraint(self, clean: str, numbers: List[str], entities: List[str]) -> bool:
        if not entities:
            return False
        return bool(re.search(r"\b(each|every|per|total|remaining|left|more than|less than|twice|half|same as)\b", clean, re.I)) and bool(numbers)

    def _extract_result(self, clean: str) -> Optional[str]:
        eq = re.findall(r"=\s*(-?\$?\d[\d,]*(?:\.\d+)?)", clean)
        if eq:
            return eq[-1].replace("$", "").replace(",", "")
        boxed = re.findall(r"\\boxed\{?\s*(-?\$?\d[\d,]*(?:\.\d+)?)", clean)
        if boxed:
            return boxed[-1].replace("$", "").replace(",", "")
        final = re.findall(r"(?:final answer|answer is|\[FINAL_ANSWER\])\D*(-?\$?\d[\d,]*(?:\.\d+)?)", clean, re.I)
        if final:
            return final[-1].replace("$", "").replace(",", "")
        return None

    def _canonicalize(
        self,
        clean: str,
        step_type: str,
        numbers: List[str],
        operators: List[str],
        entities: List[str],
        result: Optional[str],
    ) -> str:
        expr = None
        m = re.search(r"(-?\d[\d,]*(?:\.\d+)?(?:\s*[\+\-\*/×÷]\s*-?\d[\d,]*(?:\.\d+)?)+\s*=\s*-?\d[\d,]*(?:\.\d+)?)", clean)
        if m:
            expr = m.group(1).replace(",", "")
        entity = "_".join(entities[:3]) if entities else "value"
        if step_type == "calculation" and expr:
            return f"{entity} = {expr}"
        if step_type == "final_answer":
            return f"final_answer = {result or (numbers[-1] if numbers else '')}".strip()
        if result:
            return f"{entity} = {result}"
        if numbers and entities:
            return f"{entity}: {' '.join(numbers[:6])}"
        text = re.sub(r"\b(agent\s*\d+|previous|response|reasoning|answer|reviewing|comparing)\b", "", clean, flags=re.I)
        return re.sub(r"\s+", " ", text).strip().lower()[:240]


def uses_structured_steps(splitter: Any) -> bool:
    return isinstance(splitter, MathStepExtractor)


def make_final_step(answer: str, structured: bool = False) -> Any:
    from agentauditor.core.adjudicator import Adjudicator
    text = Adjudicator.FINAL_PREFIX + answer
    if not structured:
        return text
    return {
        "raw_text": text,
        "clean_text": text,
        "canonical_text": f"final_answer = {answer}",
        "step_type": "final_answer",
        "numbers": re.findall(r"-?\d[\d,]*(?:\.\d+)?", str(answer)),
        "operators": ["="],
        "entities": [],
        "result": str(answer),
        "has_equation": True,
        "has_arithmetic": False,
    }


def step_display_text(step: Any) -> str:
    if isinstance(step, dict):
        return str(step.get("raw_text") or step.get("clean_text") or step.get("canonical_text") or "").strip()
    return str(step).strip()


def step_embed_text(step: Any) -> str:
    if isinstance(step, dict):
        return str(step.get("canonical_text") or step.get("clean_text") or step.get("raw_text") or "").strip()
    return str(step).strip()
