"""Significance metrics for paired accuracy comparisons."""
import math


def mcnemar(b: int, c: int) -> float:
    """Two-sided exact McNemar p-value for discordant pair counts (b, c).

    b = #(A correct, B wrong), c = #(A wrong, B correct). Returns the exact binomial
    two-sided p-value; 1.0 when there are no discordant pairs.
    """
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    p = sum(math.comb(n, i) for i in range(k + 1)) / (2 ** n)
    return min(1.0, 2 * p)
