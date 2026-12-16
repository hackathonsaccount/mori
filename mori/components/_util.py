from __future__ import annotations

from typing import Any

from ..core import PreconditionError


def require(condition: bool, message: str) -> None:
    if not condition:
        raise PreconditionError(message)


def ensure_dict(value: Any, label: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise PreconditionError(f"{label} must be an object, got {type(value).__name__}")
    return value


def ensure_number(value: Any, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise PreconditionError(f"{label} must be numeric")
    return float(value)


def jsonable(value: Any) -> Any:
    """Convert numpy scalars/arrays and nested containers to plain JSON types."""
    try:
        import numpy as np

        if isinstance(value, np.generic):
            return value.item()
        if isinstance(value, np.ndarray):
            return value.tolist()
    except Exception:  # pragma: no cover - numpy is a declared dependency
        pass
    if isinstance(value, dict):
        return {k: jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [jsonable(v) for v in value]
    return value
