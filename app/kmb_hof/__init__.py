"""Canonical domain and generation services for KMB HOF Creator."""

from .models import (
    Dataset,
    FareDataset,
    FareRecord,
    GenerationItemResult,
    GenerationOptions,
    GenerationReport,
    RouteFareRecord,
    RouteSelection,
    RouteView,
    SequenceRecord,
    StopRecord,
    TerminusRecord,
)
from .hof_builder import (
    HOFBuilderError,
    UnresolvedField,
    UnresolvedHOFResult,
    build_hof_from_route,
)
from .termini import TerminusError, load_termini

__all__ = [
    "Dataset",
    "FareDataset",
    "FareRecord",
    "GenerationItemResult",
    "GenerationOptions",
    "GenerationReport",
    "HOFBuilderError",
    "RouteFareRecord",
    "RouteSelection",
    "RouteView",
    "SequenceRecord",
    "StopRecord",
    "TerminusError",
    "TerminusRecord",
    "UnresolvedField",
    "UnresolvedHOFResult",
    "build_hof_from_route",
    "load_termini",
]
