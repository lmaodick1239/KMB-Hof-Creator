"""Immutable records shared by workbook, fare, route, and generation services."""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal, Mapping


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
    record_kind: Literal["stop", "section", "annotation"] = "stop"


@dataclass(frozen=True)
class TerminusRecord:
    code: str
    route: str
    destination: str
    busfull: str = ""
    flip_pages: tuple[str, ...] = ()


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


@dataclass(frozen=True)
class GenerationOptions:
    display_system: Literal["Hanover", "Gorba"]
    families: frozenset[str]
    audio_root: Path
    asset_root: Path
    project_root: Path
    reviewed_hof_values: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class GenerationItemResult:
    family: str
    item_key: str
    status: Literal["complete", "partial", "failed", "skipped"]
    output_paths: tuple[Path, ...] = ()
    warnings: tuple[str, ...] = ()


@dataclass(frozen=True)
class GenerationReport:
    run_id: str
    selection: RouteSelection
    items: tuple[GenerationItemResult, ...]
    manifest_path: Path
