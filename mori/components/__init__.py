"""Importing this package registers the complete component library."""

from . import algorithms as _algorithms  # noqa: F401
from . import audit as _audit  # noqa: F401
from . import data as _data  # noqa: F401
from . import energy as _energy  # noqa: F401
from . import features as _features  # noqa: F401
from . import sensors as _sensors  # noqa: F401
from . import stats as _stats  # noqa: F401
from ..core import REGISTRY

__all__ = ["REGISTRY"]
