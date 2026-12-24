"""Evaluation layer: per-kind scorers, significance metrics, and the demo runner.

One scorer registry keyed by dataset kind, one McNemar, and one
load->adapt->run->score pipeline (`demo.run`).
"""
from .scorers import make_scorer, num_norm
from .metrics import mcnemar

__all__ = ["make_scorer", "num_norm", "mcnemar"]
