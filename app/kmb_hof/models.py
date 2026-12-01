"""Immutable records shared by workbook, fare, route, and generation services."""

import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Literal, Mapping

if TYPE_CHECKING:
    from .human_review import EffectiveFares, ReviewDocument


@dataclass(frozen=True)
class StopRecord:
    stop_id: str
    name_tc: str = ""
    name_en: str = ""
    name_pth: str = ""
    audio_tc: str = ""
    audio_en: str = ""
    audio_pth: str = ""
    x: str = ""
    y: str = ""
    s1: str = ""
    s2: str = ""
    autoskip: bool = False

    def __post_init__(self) -> None:
        if len(self.name_pth) > len(self.name_tc):
            object.__setattr__(self, "name_tc", self.name_pth)


@dataclass(frozen=True)
class FareRecord:
    route_id: str
    route_seq: int
    day_code: int
    on_seq: int
    off_seq: int
    price: str
    last_update_date: str = ""


@dataclass(frozen=True)
class RouteFareRecord:
    route_id: str
    company_code: str = ""
    route_name_en: str = ""
    full_fare: str = ""
    route_seq: int = 0
    last_update_date: str = ""
    section_fares: tuple[FareRecord, ...] = ()


@dataclass(frozen=True)
class SequenceRecord:
    route: str
    bound: str
    route_type: str
    sequence: int
    stop_id: str
    start: str | None = None
    record_kind: Literal["stop", "section", "annotation", "announcement"] = "stop"


@dataclass(frozen=True)
class SectionBoundary:
    """Section fare boundary marker extracted from sequences and fare data."""
    sect_id: str  # e.g., "SECT100010"
    sequence: int  # Sequence number where SECT appears (typically 998)
    next_stop_seq: int | None  # Sequence of the following regular stop
    fare_amount: str  # Section fare amount (e.g., "$5.5")
    route_id: str  # Route identifier
    next_stop_index: int | None = None  # Exact ordinary occurrence in the view


@dataclass(frozen=True)
class TerminusRecord:
    code: str
    route: str
    destination: str
    busfull: str = ""
    flip_pages: tuple[str, ...] = ()
    welcome_display: str = ""  # Workbook name_en for welcome record
    thank_you_display: str = ""  # Workbook name_en for thank-you record
    bound: str = ""  # Selection bound that owns this terminus; empty for JSON-loaded records


@dataclass(frozen=True)
class Dataset:
    stops: tuple[StopRecord, ...] = ()
    routes: tuple[str, ...] = ()
    sequences: tuple[SequenceRecord, ...] = ()


@dataclass(frozen=True)
class FareDataset:
    routes: tuple[RouteFareRecord, ...] = ()
    source_url: str = ""
    source_sha256: str = ""
    cache_status: str = "fresh"


@dataclass(frozen=True)
class RouteFareListEntry:
    route: str
    bound: str
    origin: str
    destination: str
    operator: str
    stop_ids: tuple[str, ...]
    fares: tuple[str, ...]
    origin_tc: str = ""
    destination_tc: str = ""


@dataclass(frozen=True)
class RouteFareList:
    entries: tuple[RouteFareListEntry, ...]
    source_url: str
    stop_metadata: Mapping[str, StopRecord] = field(default_factory=dict, compare=False, repr=False)


@dataclass(frozen=True)
class RouteSelection:
    route: str
    bound: str
    route_type: str


@dataclass(frozen=True)
class RouteView:
    selection: RouteSelection
    stops: tuple[StopRecord, ...] = ()
    sequences: tuple[SequenceRecord, ...] = ()
    termini: tuple[TerminusRecord, ...] = ()
    section_boundaries: tuple[SectionBoundary, ...] = ()
    control_stops: tuple[StopRecord, ...] = ()
    fare_review: "EffectiveFares | None" = None


@dataclass(frozen=True)
class GenerationOptions:
    display_system: Literal["Hanover", "Gorba"]
    families: frozenset[str]
    audio_root: Path
    asset_root: Path
    project_root: Path
    reviewed_hof_values: Mapping[str, str] = field(default_factory=dict)
    """Manually reviewed HOF values. A single-route run reads a plain ``full_fare``;
    multi-route runs read only ``full_fare@<route>_<type>_<sorted bounds>`` and ignore the plain key."""
    human_review: "ReviewDocument | None" = None


@dataclass(frozen=True)
class GenerationItemResult:
    family: str
    item_key: str
    status: Literal["complete", "partial", "failed", "skipped"]
    output_paths: tuple[Path, ...] = ()
    warnings: tuple[str, ...] = ()
    selection: RouteSelection | None = None


@dataclass(frozen=True)
class GenerationReport:
    run_id: str
    selections: tuple[RouteSelection, ...]  # Support multiple route selections
    items: tuple[GenerationItemResult, ...]
    manifest_path: Path
    
    @property
    def selection(self) -> RouteSelection:
        """The run's only selection; multi-route reports expose ``selections`` and per-item ``selection``."""
        if len(self.selections) > 1:
            raise ValueError("Report covers multiple routes; use selections or item.selection")
        return self.selections[0] if self.selections else RouteSelection("", "", "")


def generate_busstop_uuid(name: str, eng_display: str, salt: str = "") -> str:
    """Generate a deterministic UUID for a bus stop based on name and display.
    
    Args:
        name: Bus stop name identifier
        eng_display: English display text
        salt: Optional salt string for uniqueness (default: "")
    
    Returns:
        UUID string in standard format (36 characters with hyphens)
    
    Examples:
        >>> generate_busstop_uuid("Victoria Park", "VICTORIA PARK")
        '0be9ff1f-5b56-569b-aeb2-fa39649258eb'
        >>> generate_busstop_uuid("Tsing Yi Station", "TSING YI STATION") 
        'different-uuid-here...'
    
    Note:
        The UUID is deterministic - the same name, display, and salt will always
        produce the same UUID. This replaces the previous MD5 hash approach.
    """
    unique_str = f"{name}:{eng_display}:{salt}"
    return str(uuid.uuid5(uuid.NAMESPACE_DNS, unique_str))
