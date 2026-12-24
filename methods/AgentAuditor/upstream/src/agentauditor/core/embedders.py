"""Pluggable step embedders (hashing / sentence-transformers) + math-signature concat."""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, List, Union

import numpy as np


@dataclass
class ConcatEmbedConfig:
    sig_scale: float = 1.0
    max_sig_chars: int = 800
    max_nums: int = 12
    max_eqs: int = 6
    canonicalize_numbers: bool = True


class MathSignatureBuilder:
    _NUM_RE = re.compile(r"[-+]?\d+(?:,\d{3})*(?:\.\d+)?")
    _EQ_RE = re.compile(r"[^.\n]{0,120}=\s*[^.\n]{0,120}")
    _ARROW_RE = re.compile(r"[^.\n]{0,120}(?:->|⇒|→)\s*[^.\n]{0,120}")
    _UNITS_RE = re.compile(
        r"\b(dollar|dollars|cent|cents|mile|miles|hour|hours|min|minute|minutes|second|seconds|day|days|week|weeks|"
        r"year|years|ft|feet|inch|inches|cm|mm|meter|meters|kg|g|pound|pounds|percent|%)\b",
        re.I,
    )

    def __init__(self, cfg: ConcatEmbedConfig):
        self.cfg = cfg

    def build(self, step_text: str) -> str:
        t = (step_text or "").strip()

        nums = [x.replace(",", "") for x in self._NUM_RE.findall(t)]
        nums = self._uniq(nums)[: self.cfg.max_nums]

        eqs = self._uniq(self._EQ_RE.findall(t))[: self.cfg.max_eqs]
        arr = self._uniq(self._ARROW_RE.findall(t))[: self.cfg.max_eqs]
        units = self._uniq([u.lower() for u in self._UNITS_RE.findall(t)])[: 10]

        canon = t.lower()
        canon = re.sub(r"\s+", " ", canon).strip()
        if self.cfg.canonicalize_numbers:
            canon = self._NUM_RE.sub("<NUM>", canon)
        canon = canon[:400]

        parts = []
        if eqs or arr:
            parts.append("EQS: " + " | ".join((eqs + arr)[: self.cfg.max_eqs]))
        if nums:
            parts.append("NUMS: " + " ".join(nums))
        if units:
            parts.append("UNITS: " + " ".join(units))
        parts.append("CANON: " + canon)

        sig = " || ".join(parts).strip()
        return sig[: self.cfg.max_sig_chars]

    @staticmethod
    def _uniq(xs: List[str]) -> List[str]:
        seen = set()
        out = []
        for x in xs:
            x = (x or "").strip()
            if not x or x in seen:
                continue
            seen.add(x)
            out.append(x)
        return out


class ConcatStepEmbedder:
    """
    Drop-in wrapper that preserves your project's interface:
      - .embed(text) -> np.ndarray[D]
      - .embed(list_of_texts) -> np.ndarray[B, D]
    Internally calls base_embedder.embed(...).

    Output vector = concat([base_emb(step), sig_scale * base_emb(signature)]).
    """

    def __init__(self, base_embedder: Any, cfg: ConcatEmbedConfig | None = None):
        if not hasattr(base_embedder, "embed"):
            raise TypeError("base_embedder must provide .embed(text_or_list)")

        self.base = base_embedder
        self.cfg = cfg or ConcatEmbedConfig()
        self.sig_builder = MathSignatureBuilder(self.cfg)

    def embed(self, x: Union[str, List[str]]) -> np.ndarray:
        # unify to list
        if isinstance(x, str):
            texts = [x]
            single = True
        else:
            texts = x
            single = False

        # base semantic embeddings
        sem = np.asarray(self.base.embed(texts))  # [B, D] or [D]
        if sem.ndim == 1:
            sem = sem[None, :]

        # signature embeddings
        sig_texts = [self.sig_builder.build(t) for t in texts]
        sig = np.asarray(self.base.embed(sig_texts))
        if sig.ndim == 1:
            sig = sig[None, :]

        sig = sig * float(self.cfg.sig_scale)

        out = np.concatenate([sem, sig], axis=1)  # [B, 2D]
        return out[0] if single else out


class BaseEmbedder:
    def embed(self, texts: List[str]) -> np.ndarray:
        raise NotImplementedError

class HashingEmbedder(BaseEmbedder):
    """
    No-download embedder using sklearn HashingVectorizer.
    Good enough for MVP + robust deployment.
    """
    def __init__(self, n_features: int = 1024):
        self.n_features = n_features
        try:
            from sklearn.feature_extraction.text import HashingVectorizer
        except Exception as e:
            raise RuntimeError(
                "HashingEmbedder requires scikit-learn. Please install scikit-learn "
                "or use SentenceTransformerEmbedder."
            ) from e
        self.vec = HashingVectorizer(
            n_features=n_features,
            alternate_sign=False,
            norm=None,
            ngram_range=(1, 2),
            lowercase=True,
        )

    def embed(self, texts: List[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, self.n_features), dtype=np.float32)
        X = self.vec.transform(texts)  # sparse
        arr = X.astype(np.float32).toarray()
        # L2 normalize for cosine stability
        norms = np.linalg.norm(arr, axis=1, keepdims=True)
        norms[norms == 0] = 1.0
        return arr / norms

class SentenceTransformerEmbedder(BaseEmbedder):
    """
    Higher-quality embedder using sentence-transformers.
    Requires sentence-transformers installed and model available.
    """
    def __init__(self, model_name_or_path: str = "sentence-transformers/all-MiniLM-L6-v2", device: str = "cuda"):
        try:
            from sentence_transformers import SentenceTransformer
        except Exception as e:
            raise RuntimeError(
                "SentenceTransformerEmbedder requires sentence-transformers. "
                "Install it or use HashingEmbedder."
            ) from e
        self.model = SentenceTransformer(model_name_or_path, device=device)

    def embed(self, texts: List[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, 1), dtype=np.float32)
        emb = self.model.encode(texts, normalize_embeddings=True, show_progress_bar=False)
        return np.asarray(emb, dtype=np.float32)
