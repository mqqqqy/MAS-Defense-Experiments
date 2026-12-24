"""IO + small numeric/JSON utilities shared across the package."""
from __future__ import annotations

import decimal
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np


def cosine_sim(a: np.ndarray, b: np.ndarray) -> float:
    na = np.linalg.norm(a)
    nb = np.linalg.norm(b)
    if na == 0.0 or nb == 0.0:
        return -1.0
    return float(np.dot(a, b) / (na * nb))

def safe_json_extract(s: str) -> Optional[Dict[str, Any]]:
    """Extract a JSON object substring and parse it.

    Primary: greedy first-brace..last-brace. Fallback (only when the greedy span
    fails to parse, e.g. reasoning that contains braces before the final verdict
    JSON): scan for the LAST balanced top-level {...} object and parse that.
    """
    try:
        m = re.search(r"\{.*\}", s, flags=re.S)
        if m:
            try:
                return json.loads(m.group(0))
            except Exception:
                pass
        # fallback: find the last balanced brace object
        starts = [i for i, ch in enumerate(s) if ch == "{"]
        for start in reversed(starts):
            depth = 0
            for j in range(start, len(s)):
                if s[j] == "{":
                    depth += 1
                elif s[j] == "}":
                    depth -= 1
                    if depth == 0:
                        try:
                            return json.loads(s[start:j + 1])
                        except Exception:
                            break
        return None
    except Exception:
        return None

def dump_jsonl(path: Path, records: List[Dict[str, Any]]):
    def _json_default(o):
        if isinstance(o, decimal.Decimal):
            return str(o)
        if isinstance(o, Path):
            return str(o)
        return str(o)

    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False, default=_json_default) + "\n")

def load_jsonl(path: Path) -> List[Dict[str, Any]]:
    data = []
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            data.append(json.loads(line))
    return data


def load_consensus_records(paths: List[Path]) -> Dict[str, Dict[int, Dict[str, Any]]]:
    records_by_source: Dict[str, Dict[int, Dict[str, Any]]] = {}
    for path in paths:
        rows = load_jsonl(path)
        source = path.stem
        if source.startswith("gsm8k_"):
            source = source[len("gsm8k_"):]
        records_by_source[source] = {
            int(r["sample_idx"]): r
            for r in rows
            if r.get("sample_idx") is not None
        }
    return records_by_source


def dump_extracted_steps(
    *,
    path: Path,
    samples: List[Dict[str, Any]],
    splitter: Any,
    limit: int,
) -> None:
    from agentauditor.core.splitters import MathStepExtractor
    rows: List[Dict[str, Any]] = []
    for sample in samples:
        if len(rows) >= limit:
            break
        for r in sample.get("responses") or []:
            if len(rows) >= limit:
                break
            ans = r.get("parsed") or r.get("ans")
            if ans is None:
                continue
            raw_trace = r.get("reasoning", "") or ""
            if hasattr(splitter, "extract_all"):
                all_steps = splitter.extract_all(raw_trace)
                inserted = [s for s in all_steps if isinstance(s, dict) and s.get("step_type") in MathStepExtractor.KEEP_TYPES]
                filtered_meta = sum(1 for s in all_steps if isinstance(s, dict) and s.get("step_type") == "meta_debate")
                extracted_steps = inserted
            else:
                extracted_steps = [
                    {
                        "raw_text": s,
                        "clean_text": s,
                        "canonical_text": s,
                        "step_type": "v1",
                    }
                    for s in splitter.split(raw_trace)
                ]
                filtered_meta = 0
            rows.append({
                "sample_idx": sample.get("sample_idx"),
                "question": sample.get("question"),
                "agent_id": r.get("agent_idx"),
                "raw_trace": raw_trace,
                "extracted_steps": extracted_steps,
                "filtered_meta_steps_count": filtered_meta,
                "inserted_steps_count": len(extracted_steps) + 1,
            })
    dump_jsonl(path, rows)
