"""Runtime identifier generation and OMSI path planning for HOF export.

This module provides immutable records for runtime stop identity and target paths,
and deterministic planner functions for generating OMSI-compatible HOF projects.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from app.kmb_hof.models import RouteView, StopRecord
from app.kmb_hof.naming import asset_stem, stop_identity, terminus_code, thank_you_name, trip_key, welcome_name
from app.kmb_hof.route_data import terminal_stop


# Asset family type for OMSI runtime paths
AssetFamily = Literal[
    "Sound",
    "Paper_Sign",
    "mon",
    "6mon",
    "8_words_chi",
    "3_stop_mon",
    "LONG_route",
    "LONG_5_stop",
    "LONG_base_color",
    "LONG_stop_list",
    "LONG_dot",
]


@dataclass(frozen=True)
class RuntimeAsset:
    """Immutable runtime stop identity record.
    
    Attributes:
        runtime_name: The encoded HOF name used by OMSI (e.g., "Central Ferry Pier" or "~31_SL")
        display_value: The EngDisplay text copied verbatim from workbook name_en
        stop_id: Original stop ID from workbook, or None for welcome/thank-you records
    """
    runtime_name: str
    display_value: str
    stop_id: str | None


@dataclass(frozen=True)
class RouteExportPlan:
    """Export plan for a single route variant.
    
    Attributes:
        route_id: Route identifier (e.g., "31")
        bound: Route bound (e.g., "O", "I")
        route_type: Route type (e.g., "bus")
        assets: Tuple of RuntimeAsset records for this route
        unresolved: Tuple of unresolved item descriptions
    """
    route_id: str
    bound: str
    route_type: str
    assets: tuple[RuntimeAsset, ...]
    unresolved: tuple[str, ...]


@dataclass(frozen=True)
class ProjectExportPlan:
    """Export plan for all routes in the project.
    
    Attributes:
        route_plans: Tuple of RouteExportPlan records
        families: Frozenset of asset families to generate
        project_root: Project output root directory
        unresolved: Tuple of project-level unresolved items
    """
    route_plans: tuple[RouteExportPlan, ...]
    families: frozenset[str]
    project_root: Path
    unresolved: tuple[str, ...]


def build_project_export_plan(
    route_views: tuple[RouteView, ...],
    families: set[str] | frozenset[str],
    project_root: Path,
) -> ProjectExportPlan:
    """Build a complete export plan for the project.
    
    Args:
        route_views: Tuple of RouteView records to export
        families: Set of asset families to generate
        project_root: Project output root directory
    
    Returns:
        ProjectExportPlan containing all route plans and unresolved items
    """
    route_plans: list[RouteExportPlan] = []
    project_unresolved: list[str] = []
    
    for route_view in route_views:
        assets: list[RuntimeAsset] = []
        route_unresolved: list[str] = []
        
        # Build stop assets from sequences
        for seq in route_view.sequences:
            # Find the stop record
            stop = next(
                (s for s in route_view.stops if s.stop_id == seq.stop_id),
                None
            )
            
            if not stop:
                route_unresolved.append(
                    f"Stop {seq.stop_id} in sequence but not found in stops"
                )
                continue
            
            # Validate name_en is present
            if not stop.name_en or stop.name_en.strip() == "":
                route_unresolved.append(
                    f"Missing name_en for stop {seq.stop_id}"
                )
                continue
            
            # RuntimeAsset.runtime_name is the asset path stem (filesystem-safe)
            identity = stop_identity(stop.name_en, stop.name_tc, fallback_id=stop.stop_id)
            asset = RuntimeAsset(
                runtime_name=identity.asset_stem,
                display_value=stop.name_en,
                stop_id=stop.stop_id,
            )
            assets.append(asset)
        
        # Build welcome and thank-you assets from termini
        for terminus in route_view.termini:
            # Welcome record: ~<route>_<terminus-code>
            welcome_id = asset_stem(welcome_name(terminus.route, terminus.code))
            if terminus.welcome_display and terminus.welcome_display.strip():
                welcome_asset = RuntimeAsset(
                    runtime_name=welcome_id,
                    display_value=terminus.welcome_display,
                    stop_id=None,
                )
                assets.append(welcome_asset)
            else:
                route_unresolved.append(
                    f"Missing welcome_display for terminus {terminus.code} (runtime name: {welcome_id})"
                )
            
            # Thank-you record: #<route>_<terminus-code>
            thank_you_id = asset_stem(thank_you_name(terminus.route, terminus.code))
            if terminus.thank_you_display and terminus.thank_you_display.strip():
                thank_you_asset = RuntimeAsset(
                    runtime_name=thank_you_id,
                    display_value=terminus.thank_you_display,
                    stop_id=None,
                )
                assets.append(thank_you_asset)
            else:
                route_unresolved.append(
                    f"Missing thank_you_display for terminus {terminus.code} (runtime name: {thank_you_id})"
                )
        
        route_plan = RouteExportPlan(
            route_id=route_view.selection.route,
            bound=route_view.selection.bound,
            route_type=route_view.selection.route_type,
            assets=tuple(assets),
            unresolved=tuple(route_unresolved),
        )
        route_plans.append(route_plan)
        
        # Aggregate unresolved items to project level
        project_unresolved.extend(route_unresolved)
    
    return ProjectExportPlan(
        route_plans=tuple(route_plans),
        families=frozenset(families),
        project_root=project_root,
        unresolved=tuple(project_unresolved),
    )


def get_terminal_stop(route_view: RouteView) -> StopRecord | None:
    """The view's terminal stop (``route_data.terminal_stop`` over the view's own stops)."""
    return terminal_stop(route_view.sequences, {s.stop_id: s for s in route_view.stops})


def get_trip_key(route_view: RouteView) -> str | None:
    """Per-trip key ``<route>_<route_code(terminal name_en)>``, or None without a terminal stop.

    When ``disambiguate_termini`` gave the view's terminus a numeric suffix
    (``31M-KFS`` -> ``31M-KFS1``) the key carries it too, so trip assets follow the HOF names.
    """
    terminal = get_terminal_stop(route_view)
    if terminal is None or not terminal.name_en:
        return None
    route = route_view.selection.route
    code = terminus_code(route, terminal.name_en)
    for terminus in route_view.termini:
        if terminus.code.startswith(code) and terminus.code[len(code):].isdigit():
            code = terminus.code
            break
    return trip_key(route, code)


def get_dpip_stop_name(route_view: RouteView) -> str | None:
    """Get the per-trip DPIP_stop_name used as the 3_stop_mon/LONG_* key.

    This is ``get_trip_key``. Views without a terminal stop use the first
    ordinary stop's asset stem.

    Args:
        route_view: RouteView containing sequences and stops

    Returns:
        Trip identity key, or None if unavailable
    """
    key = get_trip_key(route_view)
    if key:
        return asset_stem(key) or None

    first_stop_seq = next(
        (seq for seq in route_view.sequences if seq.record_kind == "stop"),
        None
    )
    if not first_stop_seq:
        return None

    first_stop = next(
        (s for s in route_view.stops if s.stop_id == first_stop_seq.stop_id),
        None
    )
    if not first_stop or not first_stop.name_en:
        return None

    return stop_identity(first_stop.name_en, first_stop.name_tc, fallback_id=first_stop.stop_id).asset_stem


def _announcement_base_stop_id(stop_id: str) -> str | None:
    """Return the 10-character stop ID behind a W/G announcement ID."""
    if len(stop_id) > 10 and stop_id[-1] in {"W", "G"}:
        base_id = stop_id[:-1]
        if len(base_id) > 10 and base_id[-4:-1].isdigit():
            return base_id[:-3]
        return base_id
    return None


def get_welcome_stop(route_view: RouteView) -> tuple[str, str] | None:
    """Return the workbook names for the route's seq=0 welcome stop."""
    welcome = next(
        (seq for seq in route_view.sequences if seq.sequence == 0 and seq.stop_id.endswith("W")),
        None,
    )
    if not welcome:
        return None
    stop = next((s for s in route_view.stops if s.stop_id == welcome.stop_id), None)
    if stop is None:
        base_id = welcome.start or _announcement_base_stop_id(welcome.stop_id)
        candidates = [base_id] if base_id else []
        if welcome.stop_id.endswith(("W", "G")):
            candidates.append(welcome.stop_id[:-(len(route_view.selection.route) + 1)])
        stop = next((s for s in route_view.stops if s.stop_id in candidates), None)
    if not stop:
        return None
    return stop.name_tc, stop.name_en


def runtime_asset_path(
    family: AssetFamily,
    runtime_name: str,
    project_root: Path,
    page_index: int | None = None,
) -> Path:
    """Generate OMSI runtime asset path for a given family and runtime name.
    
    All paths follow the GX7767_GPSHoilun structure used by GPShoilun.osc.
    Never generates paths under old generic led8/ or dpip_3stop/ folders.
    
    For 3_stop_mon and LONG_5_stop families, runtime_name should be the DPIP_stop_name
    (first bus-stop-list entry) which serves as the directory key, and page_index
    represents the 1-based position in the route sequence.
    
    For LONG_* route-level families (LONG_route, LONG_base_color, LONG_stop_list, LONG_dot),
    runtime_name should also be the DPIP_stop_name to match GPShoilun runtime expectations.
    
    Args:
        family: Asset family (e.g., "Sound", "mon", "8_words_chi")
        runtime_name: Runtime identifier (for route-level LONG families and 3_stop_mon/LONG_5_stop:
                     DPIP_stop_name; for other families: per-stop runtime name)
        project_root: Project output root directory
        page_index: For 3_stop_mon/LONG_5_stop: 1-based route sequence position;
                   For multi-page route assets: page number (e.g., 2 for _2.png suffix)
    
    Returns:
        Absolute Path object for the asset file
    """
    base = project_root / "GX7767Electronics" / "GX7767_GPSHoilun"
    
    if family == "Sound":
        return base / "Sound" / f"{runtime_name}.wav"
    
    elif family == "Paper_Sign":
        return base / "Paper_Sign" / f"{runtime_name}.png"
    
    elif family == "mon":
        return base / "mon" / f"{runtime_name}.bmp"
    
    elif family == "6mon":
        return base / "6mon" / f"{runtime_name}.bmp"
    
    elif family == "8_words_chi":
        dpip_base = base / "DPIP_data_Microsoft_JhengHei"
        return dpip_base / "8_words_chi" / f"{runtime_name}.png"
    
    elif family == "3_stop_mon":
        dpip_base = base / "DPIP_data_Microsoft_JhengHei"
        if page_index is None:
            raise ValueError("page_index required for 3_stop_mon family")
        return dpip_base / "3_stop_mon" / runtime_name / f"{page_index:02d}.png"
    
    elif family == "LONG_route":
        dpip_base = base / "DPIP_data_Microsoft_JhengHei"
        return dpip_base / "LONG_route" / f"{runtime_name}.png"
    
    elif family == "LONG_5_stop":
        dpip_base = base / "DPIP_data_Microsoft_JhengHei"
        if page_index is None:
            raise ValueError("page_index required for LONG_5_stop family")
        return dpip_base / "LONG_5_stop" / runtime_name / f"{page_index:02d}.png"
    
    elif family == "LONG_base_color":
        dpip_base = base / "DPIP_data_Microsoft_JhengHei"
        if page_index is not None and page_index > 1:
            return dpip_base / "LONG_base_color" / f"{runtime_name}_{page_index}.png"
        return dpip_base / "LONG_base_color" / f"{runtime_name}.png"
    
    elif family == "LONG_stop_list":
        dpip_base = base / "DPIP_data_Microsoft_JhengHei"
        if page_index is not None and page_index > 1:
            return dpip_base / "LONG_stop_list" / f"{runtime_name}_{page_index}.png"
        return dpip_base / "LONG_stop_list" / f"{runtime_name}.png"
    
    elif family == "LONG_dot":
        dpip_base = base / "DPIP_data_Microsoft_JhengHei"
        if page_index is not None and page_index > 1:
            return dpip_base / "LONG_dot" / f"{runtime_name}_{page_index}.png"
        return dpip_base / "LONG_dot" / f"{runtime_name}.png"
    
    else:
        raise ValueError(f"Unknown asset family: {family}")
