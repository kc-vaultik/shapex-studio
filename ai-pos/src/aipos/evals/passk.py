"""pass^k math. The golden-set runner is a days 31–60 hook."""

from math import comb


def pass_at_k(successes: int, trials: int, k: int) -> float:
    """Unbiased pass^k: probability that k independent draws from `trials` are all successes.

    `successes` is the count of passing trials. A single pass^1 is not the gate.
    """
    if k < 1:
        raise ValueError("k must be >= 1")
    if trials < k:
        raise ValueError("trials must be >= k")
    if successes < 0 or successes > trials:
        raise ValueError("successes out of range")
    if successes < k:
        return 0.0
    return comb(successes, k) / comb(trials, k)
