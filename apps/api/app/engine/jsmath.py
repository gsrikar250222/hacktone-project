"""Rounding helpers that reproduce JavaScript number behaviour exactly.

The DARE engine must give byte-for-byte the same numbers as apps/api/tests/fixtures/js_engine/engine.js,
so we cannot use Python's round() (banker's rounding) anywhere in the engine.
"""
import math
from decimal import ROUND_HALF_UP, Decimal


def js_round(x: float) -> int:
    """Math.round: halves round towards +infinity."""
    return math.floor(x + 0.5)


def to_fixed(x: float, digits: int) -> float:
    """+(x).toFixed(digits): decimal rounding of the exact binary value, halves away from zero."""
    q = Decimal(1).scaleb(-digits)
    return float(Decimal(x).quantize(q, rounding=ROUND_HALF_UP))
