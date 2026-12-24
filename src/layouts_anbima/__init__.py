"""Read the ANBIMA position file (XML 4.01 and 5.0) into one position model and a DataFrame."""

from importlib.metadata import PackageNotFoundError, version

from layouts_anbima.portfolio import Portfolio
from layouts_anbima.position import (
    TUPLE_DERIVATIVE_TYPES,
    TUPLE_LOAN_LEGS,
    TUPLE_PRICE_TYPES,
    TUPLE_SIDES,
    Position,
)
from layouts_anbima.quota import Quota
from layouts_anbima.reader import Source, positions_frame, read_portfolios, read_positions
from layouts_anbima.writer import write_50, write_401


try:
    __version__ = version("layouts-anbima")
except PackageNotFoundError:  # pragma: no cover - source tree without an installed dist
    __version__ = "0.0.0"


__all__ = [
    "__version__",
    "Portfolio",
    "Position",
    "positions_frame",
    "Quota",
    "read_portfolios",
    "read_positions",
    "Source",
    "TUPLE_DERIVATIVE_TYPES",
    "TUPLE_LOAN_LEGS",
    "TUPLE_PRICE_TYPES",
    "TUPLE_SIDES",
    "write_401",
    "write_50",
]
