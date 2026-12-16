"""Measured benchmark: MORI against five baselines on the same hidden cases.

Every number written by this package comes from an actual run. Baselines
that cannot run in the current environment (for example, no local LLM
runtime) are recorded as unavailable together with the real error.
"""

from .baselines import METHOD_INFO, METHOD_ORDER
from .runner import run_benchmark

__all__ = ["METHOD_INFO", "METHOD_ORDER", "run_benchmark"]
