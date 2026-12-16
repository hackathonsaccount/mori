"""JSON sanitisation helpers (non-finite floats never leak into API responses)."""

from __future__ import annotations

import math
from typing import Any


def sanitize_json(value: Any) -> Any:
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, bool) or value is None or isinstance(value, (int, str)):
        return value
    if isinstance(value, dict):
        return {str(k): sanitize_json(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [sanitize_json(v) for v in value]
    if isinstance(value, set):
        return [sanitize_json(v) for v in sorted(value, key=str)]
    # numpy scalars / arrays and other objects
    item = getattr(value, "item", None)
    if callable(item):
        try:
            return sanitize_json(item())
        except Exception:  # noqa: BLE001
            pass
    tolist = getattr(value, "tolist", None)
    if callable(tolist):
        try:
            return sanitize_json(tolist())
        except Exception:  # noqa: BLE001
            pass
    return str(value)
