"""Generation orchestration and manifest publishing.

Runs independent family jobs, isolates failures, stages files, publishes valid items,
and writes atomic manifest with run metadata, input hashes, output paths, and warnings.
"""

import hashlib
import json
import tempfile
import uuid
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Literal

from .audio import AudioAssemblyResult, assemble_audio
from .fare_data import fare_route_matches, find_route_fare
from .export_plan import get_route_dpip_name, get_dpip_stop_name, get_welcome_stop, runtime_asset_path
from .hof_builder import UnresolvedHOFResult, build_hof_from_route
from .models import (
    FareDataset,
    GenerationItemResult,
    GenerationOptions,
    GenerationReport,
    RouteFareList,
    RouteView,
    StopRecord,
)
from .textures.common import (
    AssetValidationError,
    FontAssets,
    TemplateAssets,
    check_font_assets,
    check_template_assets,
    normalize_output_name,
    safe_normalize_output_name,
)
from .textures.dpip_basic import (
    DPIPItemResult,
    generate_dpip_3stop_item,
    generate_dpip_5stop_item,
    generate_dpip_8word_item,
)
from .textures.dpip_long import (
    DPIPLongItemResult,
    generate_dpip_long_color,
    generate_dpip_long_dot,
    generate_dpip_long_route,
    generate_dpip_long_stop_list,
)
from .textures.led import LEDItemResult, generate_led6_item, generate_led8_item


class GenerationError(Exception):
    """Base exception for generation operations."""


def _hof_asset_stem(runtime_name: str, fallback_id: str) -> str:
    """Normalize the complete runtime identity for filesystem output."""
    return safe_normalize_output_name(runtime_name, fallback_id)


def _served_hof_stop_names(
    route_view: RouteView, include_controls: bool = False
) -> list[tuple[StopRecord, str]]:
    """Return each served stop with the ordinary and autoskip HOF identities."""
    stops = {stop.stop_id: stop for stop in route_view.stops}
    kinds = ("stop",)
    if include_controls:
        stops.update({stop.stop_id: stop for stop in route_view.control_stops})
        kinds = ("stop", "annotation")
    result = []
    seen = set()
    for sequence in route_view.sequences:
        if sequence.record_kind not in kinds:
            continue
        stop = stops.get(sequence.stop_id)
        if stop is None:
            continue
        runtime_name = stop.name_en or stop.stop_id
        for name in (f"_{runtime_name}", runtime_name):
            key = (stop.stop_id, name)
            if key not in seen:
                seen.add(key)
                result.append((stop, name))
    return result


@dataclass(frozen=True)
class ManifestMetadata:
    """Manifest metadata for a generation run."""

    run_id: str
    route: str
    bound: str
    route_type: str
    workbook_id: str
    workbook_sha256: str
    workbook_cache_status: str
    fare_source_url: str
    fare_source_sha256: str
    fare_cache_status: str
    full_fare: str
    resolved_section_fares: tuple[dict, ...]
    unresolved_section_fares: tuple[dict, ...]
    enabled_families: tuple[str, ...]
    display_system: str
    audio_root: str
    asset_root: str
    project_root: str
    reviewed_hof_values: dict
    input_asset_hashes: dict
    output_items: tuple[dict, ...]
    warnings: tuple[str, ...]


def _compute_file_hash(path: Path) -> str:
    """Compute SHA-256 hash of file."""
    if not path.exists():
        return ""
    sha256 = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            sha256.update(chunk)
    return sha256.hexdigest()


def _run_audio_family(
    route_view: RouteView,
    audio_root: Path,
    staging_dir: Path,
) -> list[GenerationItemResult]:
    """Run audio generation family.
    
    Args:
        route_view: Route view with stops
        audio_root: Audio root directory
        staging_dir: Staging directory for outputs
        
    Returns:
        List of GenerationItemResult
    """
    results = []
    
    for stop, runtime_name in _served_hof_stop_names(route_view, include_controls=True):
        output_stem = _hof_asset_stem(runtime_name, stop.stop_id)
        
        try:
            # Route through runtime_asset_path for correct OMSI structure
            target_path = runtime_asset_path("Sound", output_stem, staging_dir)
            
            audio_result = assemble_audio(
                cantonese_file=stop.audio_tc,
                english_file=stop.audio_en,
                mandarin_file=stop.audio_pth,
                audio_root=audio_root,
                target_path=target_path,
            )
            
            results.append(
                GenerationItemResult(
                    family="audio",
                    item_key=f"{stop.stop_id}:{runtime_name}",
                    status=audio_result.status,
                    output_paths=(audio_result.output_path,),
                    warnings=audio_result.warnings,
                )
            )
        except Exception as exc:
            results.append(
                GenerationItemResult(
                    family="audio",
                    item_key=stop.stop_id,
                    status="failed",
                    output_paths=(),
                    warnings=(f"Audio assembly failed: {exc}",),
                )
            )
    
    return results


def _run_led8_family(
    route_view: RouteView,
    fonts: FontAssets,
    templates: TemplateAssets,
    staging_dir: Path,
) -> list[GenerationItemResult]:
    """Run LED8 generation family.
    
    Args:
        route_view: Route view with stops
        fonts: Font assets
        templates: Template assets
        staging_dir: Staging directory for outputs
        
    Returns:
        List of GenerationItemResult
    """
    results = []
    
    for stop, runtime_name in _served_hof_stop_names(route_view):
        output_stem = _hof_asset_stem(runtime_name, stop.stop_id)
        
        try:
            # Route through runtime_asset_path for correct OMSI structure
            target_path = runtime_asset_path("mon", output_stem, staging_dir)
            
            led_results = generate_led8_item(
                stop_name=stop.name_tc,
                # eng_text=stop.name_en,
                chi_text=stop.name_tc.replace("~",""),
                output_stem=output_stem,
                target_path=target_path,
                fonts=fonts,
                templates=templates,
            )
            
            output_paths = tuple(r.output_path for r in led_results)
            warnings = tuple(w for r in led_results for w in r.warnings)
            status = "complete" if all(r.status == "complete" for r in led_results) else "partial"
            
            results.append(
                GenerationItemResult(
                    family="led8",
                    item_key=f"{stop.stop_id}:{runtime_name}",
                    status=status,
                    output_paths=output_paths,
                    warnings=warnings,
                )
            )
        except Exception as exc:
            results.append(
                GenerationItemResult(
                    family="led8",
                    item_key=stop.stop_id,
                    status="failed",
                    output_paths=(),
                    warnings=(f"LED8 generation failed: {exc}",),
                )
            )
    
    return results


def _run_led6_family(
    route_view: RouteView,
    fonts: FontAssets,
    templates: TemplateAssets,
    staging_dir: Path,
) -> list[GenerationItemResult]:
    """Run LED6 generation family.
    
    Args:
        route_view: Route view with stops
        fonts: Font assets
        templates: Template assets
        staging_dir: Staging directory for outputs
        
    Returns:
        List of GenerationItemResult
    """
    results = []
    
    for stop, runtime_name in _served_hof_stop_names(route_view):
        output_stem = _hof_asset_stem(runtime_name, stop.stop_id)
        
        try:
            # Route through runtime_asset_path for correct OMSI structure
            target_path = runtime_asset_path("6mon", output_stem, staging_dir)
            
            led_results = generate_led6_item(
                stop_name=stop.name_tc,
                chi_text=stop.name_tc.replace("~","@"),
                output_stem=output_stem,
                target_path=target_path,
                fonts=fonts,
                templates=templates,
            )
            
            output_paths = tuple(r.output_path for r in led_results)
            warnings = tuple(w for r in led_results for w in r.warnings)
            status = "complete" if all(r.status == "complete" for r in led_results) else "partial"
            
            results.append(
                GenerationItemResult(
                    family="led6",
                    item_key=f"{stop.stop_id}:{runtime_name}",
                    status=status,
                    output_paths=output_paths,
                    warnings=warnings,
                )
            )
        except Exception as exc:
            results.append(
                GenerationItemResult(
                    family="led6",
                    item_key=stop.stop_id,
                    status="failed",
                    output_paths=(),
                    warnings=(f"LED6 generation failed: {exc}",),
                )
            )
    
    return results


def _run_dpip_8word_family(
    route_view: RouteView,
    fonts: FontAssets,
    templates: TemplateAssets,
    staging_dir: Path,
) -> list[GenerationItemResult]:
    """Run DPIP 8-word generation family.
    
    Args:
        route_view: Route view with stops
        fonts: Font assets
        templates: Template assets
        staging_dir: Staging directory for outputs
        
    Returns:
        List of GenerationItemResult
    """
    results = []
    welcome = get_welcome_stop(route_view)
    if welcome:
        welcome_tc, welcome_en = welcome
        welcome_stem = normalize_output_name(f"~{route_view.selection.route}_{welcome_en}")
        try:
            generated = generate_dpip_8word_item(
                stop_name=f"~{route_view.selection.route}W",
                eng_text=welcome_en,
                chi_text=welcome_tc.replace("~",""),
                output_stem=welcome_stem,
                target_path=runtime_asset_path("8_words_chi", welcome_stem, staging_dir),
                fonts=fonts,
                templates=templates,
            )
            results.extend(
                GenerationItemResult("dpip_8word", f"{route_view.selection.route}:welcome", item.status,
                                     (item.output_path,), item.warnings)
                for item in generated
            )
        except Exception as exc:
            results.append(GenerationItemResult("dpip_8word", f"{route_view.selection.route}:welcome", "failed", (), (str(exc),)))
    
    for stop in route_view.stops:
        # Use safe normalization with stop_id fallback
        output_stem = safe_normalize_output_name(stop.name_en or stop.stop_id, stop.stop_id)
        
        try:
            dpip_result = generate_dpip_8word_item(
                stop_name=stop.name_en or stop.stop_id,
                eng_text=stop.name_en,
                chi_text=stop.name_tc.replace("~",""),
                output_stem=output_stem,
                target_path=runtime_asset_path(
                    "8_words_chi", output_stem, staging_dir
                ),
                fonts=fonts,
                templates=templates,
            )
            
            output_paths = tuple(result.output_path for result in dpip_result)
            warnings = tuple(
                warning for result in dpip_result for warning in result.warnings
            )
            status = (
                "complete"
                if all(result.status == "complete" for result in dpip_result)
                else "partial"
            )
            results.append(
                GenerationItemResult(
                    family="dpip_8word",
                    item_key=stop.stop_id,
                    status=status,
                    output_paths=output_paths,
                    warnings=warnings,
                )
            )
        except Exception as exc:
            results.append(
                GenerationItemResult(
                    family="dpip_8word",
                    item_key=stop.stop_id,
                    status="failed",
                    output_paths=(),
                    warnings=(f"DPIP 8-word generation failed: {exc}",),
                )
            )
    
    return results


def _run_dpip_3stop_family(
    route_view: RouteView,
    fonts: FontAssets,
    templates: TemplateAssets,
    staging_dir: Path,
) -> list[GenerationItemResult]:
    """Run DPIP 3-stop generation family.
    
    Generates the complete ordered route bus-stop list under a single directory
    named after DPIP_stop_name (first bus-stop-list entry), with numbered pages
    (01.png, 02.png, etc.) matching the route sequence order.
    
    Only generates assets for sequences with record_kind == 'stop', skipping
    section and annotation records so output indices map to DPIP_busstop.
    
    Args:
        route_view: Route view with sequences and stops
        fonts: Font assets
        templates: Template assets
        staging_dir: Staging directory for outputs
        
    Returns:
        List of GenerationItemResult (one per stop in sequence order)
    """
    results = []
    
    # Get DPIP_stop_name from first sequence entry
    dpip_stop_name = get_dpip_stop_name(route_view)
    if not dpip_stop_name:
        return [
            GenerationItemResult(
                family="dpip_3stop",
                item_key="route",
                status="failed",
                output_paths=(),
                warnings=("Cannot determine DPIP_stop_name: no stop sequences or first stop unavailable",),
            )
        ]
    
    # Target directory: DPIP_data_Microsoft_JhengHei/3_stop_mon/<DPIP_stop_name>/
    target_dir = runtime_asset_path(
        "3_stop_mon", dpip_stop_name, staging_dir, page_index=1
    ).parent
    
    # Generate assets for each stop in sequence order (skip non-stop records)
    # page_idx corresponds to DPIP_busstop (1-based position among actual stops)
    page_idx = 1
    for seq in route_view.sequences:
        # Skip section and annotation records
        if seq.record_kind != "stop" or seq.sequence == 0 or seq.stop_id.endswith("G"):
            continue
        
        # Find corresponding stop record
        stop = next(
            (s for s in route_view.stops if s.stop_id == seq.stop_id),
            None
        )
        
        if not stop:
            results.append(
                GenerationItemResult(
                    family="dpip_3stop",
                    item_key=seq.stop_id,
                    status="failed",
                    output_paths=(),
                    warnings=(f"Stop {seq.stop_id} not found in route_view.stops",),
                )
            )
            page_idx += 1
            continue
        
        try:
            dpip_result = generate_dpip_3stop_item(
                chi_text=stop.name_tc.replace("~",""),
                eng_text=stop.name_en,
                output_stem="",  # Not used in target_dir mode
                target_dir=target_dir,
                page_index=page_idx,
                fonts=fonts,
                templates=templates,
            )
            
            results.append(
                GenerationItemResult(
                    family="dpip_3stop",
                    item_key=stop.stop_id,
                    status=dpip_result.status,
                    output_paths=(dpip_result.output_path,),
                    warnings=dpip_result.warnings,
                )
            )
        except Exception as exc:
            results.append(
                GenerationItemResult(
                    family="dpip_3stop",
                    item_key=stop.stop_id,
                    status="failed",
                    output_paths=(),
                    warnings=(f"DPIP 3-stop generation failed: {exc}",),
                )
            )
        
        page_idx += 1
    
    return results


def _run_dpip_5stop_family(
    route_view: RouteView,
    fonts: FontAssets,
    templates: TemplateAssets,
    staging_dir: Path,
) -> list[GenerationItemResult]:
    """Run DPIP 5-stop generation family (LONG_5_stop).
    
    Generates the complete ordered route bus-stop list under a single directory
    named after DPIP_stop_name (first bus-stop-list entry), with numbered pages
    (01.png, 02.png, etc.) matching the route sequence order.
    
    Only generates assets for sequences with record_kind == 'stop', skipping
    section and annotation records so output indices map to DPIP_busstop.
    
    Args:
        route_view: Route view with sequences and stops
        fonts: Font assets
        templates: Template assets
        staging_dir: Staging directory for outputs
        
    Returns:
        List of GenerationItemResult (one per stop in sequence order)
    """
    results = []
    
    # Get DPIP_stop_name from first sequence entry
    dpip_stop_name = get_dpip_stop_name(route_view)
    if not dpip_stop_name:
        return [
            GenerationItemResult(
                family="dpip_5stop",
                item_key="route",
                status="failed",
                output_paths=(),
                warnings=("Cannot determine DPIP_stop_name: no stop sequences or first stop unavailable",),
            )
        ]
    
    # Generate assets for each stop in sequence order (skip non-stop records)
    # page_idx corresponds to DPIP_busstop (1-based position among actual stops)
    page_idx = 1
    for seq in route_view.sequences:
        # Skip section and annotation records
        if seq.record_kind != "stop" or seq.sequence == 0 or seq.stop_id.endswith("G"):
            continue
        
        # Find corresponding stop record
        stop = next(
            (s for s in route_view.stops if s.stop_id == seq.stop_id),
            None
        )
        
        if not stop:
            results.append(
                GenerationItemResult(
                    family="dpip_5stop",
                    item_key=seq.stop_id,
                    status="failed",
                    output_paths=(),
                    warnings=(f"Stop {seq.stop_id} not found in route_view.stops",),
                )
            )
            page_idx += 1
            continue
        
        try:
            # Target path: DPIP_data_Microsoft_JhengHei/LONG_5_stop/<DPIP_stop_name>/<page_idx:02d>.png
            target_path = runtime_asset_path(
                "LONG_5_stop", dpip_stop_name, staging_dir, page_index=page_idx
            )
            
            dpip_result = generate_dpip_5stop_item(
                chi_text=stop.name_tc.replace("~",""),
                eng_text=stop.name_en,
                output_stem="",  # Not used in target_path mode
                target_path=target_path,
                fonts=fonts,
                templates=templates,
            )
            
            results.append(
                GenerationItemResult(
                    family="dpip_5stop",
                    item_key=stop.stop_id,
                    status=dpip_result.status,
                    output_paths=(dpip_result.output_path,),
                    warnings=dpip_result.warnings,
                )
            )
        except Exception as exc:
            results.append(
                GenerationItemResult(
                    family="dpip_5stop",
                    item_key=stop.stop_id,
                    status="failed",
                    output_paths=(),
                    warnings=(f"DPIP 5-stop generation failed: {exc}",),
                )
            )
        
        page_idx += 1
    
    return results


def _run_dpip_long_route_family(
    route_view: RouteView,
    fonts: FontAssets,
    templates: TemplateAssets,
    staging_dir: Path,
) -> list[GenerationItemResult]:
    """Run DPIP long-route generation family.
    
    Generates route banner using DPIP_stop_name (first bus-stop-list entry) as the
    filename, matching GPShoilun runtime expectations.
    
    Args:
        route_view: Route view
        fonts: Font assets
        templates: Template assets
        staging_dir: Staging directory for outputs
        
    Returns:
        List of GenerationItemResult (single item for route)
    """
    route_text = route_view.selection.route
    
    # Get DPIP_stop_name from first sequence entry
    dpip_stop_name = get_dpip_stop_name(route_view)
    if not dpip_stop_name:
        return [
            GenerationItemResult(
                family="dpip_long_route",
                item_key=route_text,
                status="failed",
                output_paths=(),
                warnings=("Cannot determine DPIP_stop_name: no sequences or first stop unavailable",),
            )
        ]
    
    # Get terminus destination (use first terminus if available)
    destination_tc = ""
    destination_en = ""
    if route_view.termini:
        destination_tc = route_view.termini[0].destination
        destination_en = route_view.termini[0].destination
    
    try:
        dpip_result = generate_dpip_long_route(
            route_text=route_text,
            destination_tc=destination_tc,
            destination_en=destination_en,
            output_stem=dpip_stop_name,
            target_path=runtime_asset_path(
                "LONG_route", dpip_stop_name, staging_dir
            ),
            fonts=fonts,
            templates=templates,
        )
        
        return [
            GenerationItemResult(
                family="dpip_long_route",
                item_key=route_text,
                status=dpip_result.status,
                output_paths=(dpip_result.output_path,),
                warnings=dpip_result.warnings,
            )
        ]
    except Exception as exc:
        return [
            GenerationItemResult(
                family="dpip_long_route",
                item_key=route_text,
                status="failed",
                output_paths=(),
                warnings=(f"DPIP long-route generation failed: {exc}",),
            )
        ]


def _run_dpip_long_color_family(
    route_view: RouteView,
    fonts: FontAssets,
    templates: TemplateAssets,
    staging_dir: Path,
) -> list[GenerationItemResult]:
    """Run DPIP long-color generation family.
    
    Generates route progress bar using DPIP_stop_name (first bus-stop-list entry) as the
    filename base, matching GPShoilun runtime expectations. Supports multi-page output
    with _2, _3 suffixes for routes with >41 and >82 stops.
    
    Only includes stops from sequences with record_kind == 'stop', skipping
    section and annotation records.
    
    Args:
        route_view: Route view
        fonts: Font assets
        templates: Template assets
        staging_dir: Staging directory for outputs
        
    Returns:
        List of GenerationItemResult (single item for route, may have multiple pages)
    """
    route_text = route_view.selection.route
    
    # Get DPIP_stop_name from first sequence entry
    dpip_stop_name = get_dpip_stop_name(route_view)
    if not dpip_stop_name:
        return [
            GenerationItemResult(
                family="dpip_long_color",
                item_key=route_text,
                status="failed",
                output_paths=(),
                warnings=("Cannot determine DPIP_stop_name: no stop sequences or first stop unavailable",),
            )
        ]
    
    # Get served stops from sequences (skip non-stop records)
    served_stops = []
    seen_stop_ids = set()
    for stop, _ in _served_hof_stop_names(route_view):
        if stop.stop_id not in seen_stop_ids:
            seen_stop_ids.add(stop.stop_id)
            served_stops.append(stop)
    
    try:
        # Generate with DPIP_stop_name as output_stem
        # The generator will create pages with _2, _3 suffixes as needed
        # We need to construct the output directory path that matches runtime_asset_path structure
        base_path = runtime_asset_path("LONG_base_color", dpip_stop_name, staging_dir)
        output_dir = base_path.parent
        
        dpip_results = generate_dpip_long_color(
            served_stops=tuple(served_stops),
            output_stem=dpip_stop_name,
            output_dir=output_dir,
            fonts=fonts,
            templates=templates,
        )
        
        # Handle list result
        if isinstance(dpip_results, list):
            output_paths = tuple(r.output_path for r in dpip_results)
            warnings = tuple(w for r in dpip_results for w in r.warnings)
            status = "complete" if all(r.status == "complete" for r in dpip_results) else "failed"
        else:
            output_paths = (dpip_results.output_path,)
            warnings = dpip_results.warnings
            status = dpip_results.status
        
        return [
            GenerationItemResult(
                family="dpip_long_color",
                item_key=route_text,
                status=status,
                output_paths=output_paths,
                warnings=warnings,
            )
        ]
    except Exception as exc:
        return [
            GenerationItemResult(
                family="dpip_long_color",
                item_key=route_text,
                status="failed",
                output_paths=(),
                warnings=(f"DPIP long-color generation failed: {exc}",),
            )
        ]


def _run_dpip_long_dot_family(
    route_view: RouteView,
    fonts: FontAssets,
    templates: TemplateAssets,
    staging_dir: Path,
) -> list[GenerationItemResult]:
    """Run DPIP long-dot generation family.
    
    Generates stop position dots using DPIP_stop_name (first bus-stop-list entry) as the
    filename base, matching GPShoilun runtime expectations. Supports multi-page output
    with _2, _3 suffixes for routes with >41 and >82 stops.
    
    Only includes stops from sequences with record_kind == 'stop', skipping
    section and annotation records.
    
    Args:
        route_view: Route view
        fonts: Font assets
        templates: Template assets
        staging_dir: Staging directory for outputs
        
    Returns:
        List of GenerationItemResult (single item for route, may have multiple pages)
    """
    route_text = route_view.selection.route
    
    # Get DPIP_stop_name from first sequence entry
    dpip_stop_name = get_route_dpip_name(route_view)
    if not dpip_stop_name:
        return [
            GenerationItemResult(
                family="dpip_long_dot",
                item_key=route_text,
                status="failed",
                output_paths=(),
                warnings=("Cannot determine DPIP_stop_name: no stop sequences or first stop unavailable",),
            )
        ]
    
    # Get served stops from sequences (skip non-stop records)
    served_stops = []
    for seq in route_view.sequences:
        if seq.record_kind != "stop" or seq.sequence == 0 or seq.stop_id.endswith("G"):
            continue
        stop = next((s for s in route_view.stops if s.stop_id == seq.stop_id), None)
        if stop:
            served_stops.append(stop)
    
    try:
        # Generate with DPIP_stop_name as output_stem
        base_path = runtime_asset_path("LONG_dot", dpip_stop_name, staging_dir)
        output_dir = base_path.parent
        
        dpip_results = generate_dpip_long_dot(
            served_stops=tuple(served_stops),
            output_stem=dpip_stop_name,
            output_dir=output_dir,
            fonts=fonts,
            templates=templates,
        )
        
        # Handle list result
        if isinstance(dpip_results, list):
            output_paths = tuple(r.output_path for r in dpip_results)
            warnings = tuple(w for r in dpip_results for w in r.warnings)
            status = "complete" if all(r.status == "complete" for r in dpip_results) else "failed"
        else:
            output_paths = (dpip_results.output_path,)
            warnings = dpip_results.warnings
            status = dpip_results.status
        
        return [
            GenerationItemResult(
                family="dpip_long_dot",
                item_key=route_text,
                status=status,
                output_paths=output_paths,
                warnings=warnings,
            )
        ]
    except Exception as exc:
        return [
            GenerationItemResult(
                family="dpip_long_dot",
                item_key=route_text,
                status="failed",
                output_paths=(),
                warnings=(f"DPIP long-dot generation failed: {exc}",),
            )
        ]


def _run_dpip_long_stop_list_family(
    route_view: RouteView,
    fonts: FontAssets,
    templates: TemplateAssets,
    staging_dir: Path,
) -> list[GenerationItemResult]:
    """Run DPIP long-stop-list generation family.
    
    Generates full stop list with DPIP_stop_name (first bus-stop-list entry) as the
    filename base, matching GPShoilun runtime expectations. Supports multi-page output
    with _2, _3 suffixes for routes with >41 and >82 stops.
    
    Only includes stops from sequences with record_kind == 'stop', skipping
    section and annotation records.
    
    Args:
        route_view: Route view
        fonts: Font assets
        templates: Template assets
        staging_dir: Staging directory for outputs
        
    Returns:
        List of GenerationItemResult (single item for route, may have multiple pages)
    """
    route_text = route_view.selection.route
    
    # Get DPIP_stop_name from first sequence entry
    dpip_stop_name = get_route_dpip_name(route_view)
    if not dpip_stop_name:
        return [
            GenerationItemResult(
                family="dpip_long_stop_list",
                item_key=route_text,
                status="failed",
                output_paths=(),
                warnings=("Cannot determine DPIP_stop_name: no stop sequences or first stop unavailable",),
            )
        ]
    
    # Get served stops from sequences (skip non-stop records)
    served_stops = []
    for seq in route_view.sequences:
        if seq.record_kind != "stop" or seq.sequence == 0 or seq.stop_id.endswith("G"):
            continue
        stop = next((s for s in route_view.stops if s.stop_id == seq.stop_id), None)
        if stop:
            served_stops.append(stop)
    
    try:
        # Generate with DPIP_stop_name as output_stem
        # For LONG_stop_list, use the directory structure (no numbered pages in this version)
        base_path = runtime_asset_path("LONG_stop_list", dpip_stop_name, staging_dir)
        output_dir = base_path.parent
        
        dpip_results = generate_dpip_long_stop_list(
            served_stops=tuple(served_stops),
            output_stem=dpip_stop_name,
            output_dir=output_dir,
            fonts=fonts,
            templates=templates,
        )
        
        # Handle list result
        if isinstance(dpip_results, list):
            output_paths = tuple(r.output_path for r in dpip_results)
            warnings = tuple(w for r in dpip_results for w in r.warnings)
            status = "complete" if all(r.status == "complete" for r in dpip_results) else "failed"
        else:
            output_paths = (dpip_results.output_path,)
            warnings = dpip_results.warnings
            status = dpip_results.status
        
        return [
            GenerationItemResult(
                family="dpip_long_stop_list",
                item_key=route_text,
                status=status,
                output_paths=output_paths,
                warnings=warnings,
            )
        ]
    except Exception as exc:
        return [
            GenerationItemResult(
                family="dpip_long_stop_list",
                item_key=route_text,
                status="failed",
                output_paths=(),
                warnings=(f"DPIP long-stop-list generation failed: {exc}",),
            )
        ]
    except Exception as exc:
        return [
            GenerationItemResult(
                family="dpip_long_stop_list",
                item_key=route_text,
                status="failed",
                output_paths=(),
                warnings=(f"DPIP long-stop-list generation failed: {exc}",),
            )
        ]


def _run_hof_family(
    route_view: RouteView,
    fare_dataset: FareDataset,
    options: GenerationOptions,
    staging_dir: Path,
    route_fare_list: RouteFareList | None = None,
) -> list[GenerationItemResult]:
    """Run HOF generation family.
    
    Args:
        route_view: Route view with stops, sequences, termini
        fare_dataset: Fare dataset with routes and section fares
        options: Generation options with display system and reviewed HOF values
        staging_dir: Staging directory for outputs
        
    Returns:
        List of GenerationItemResult (single item for route)
    """
    route_text = route_view.selection.route
    bound_text = route_view.selection.bound
    route_type = route_view.selection.route_type
    
    try:
        output_stem = f"{route_text}_{bound_text}_{route_type}_hof"
    except Exception as exc:
        return [
            GenerationItemResult(
                family="hof",
                item_key=route_text,
                status="failed",
                output_paths=(),
                warnings=(f"Failed to create output stem: {exc}",),
            )
        ]
    
    try:
        # Build HOF from route
        hof_result = build_hof_from_route(
            route_view=route_view,
            fare_dataset=fare_dataset,
            termini=route_view.termini,
            display_system=options.display_system,
            audio_root=options.audio_root,
            route_fare_list=route_fare_list,
            reviewed_hof_values=dict(options.reviewed_hof_values) if hasattr(options, 'reviewed_hof_values') else {}
        )
        
        # Create output directory
        output_dir = staging_dir / "hof"
        output_dir.mkdir(parents=True, exist_ok=True)
        
        # Export v1, v2, and SQLite formats through HOF.py public APIs
        output_path_v1 = output_dir / f"{output_stem}_v1.hof"
        output_path_v2 = output_dir / f"{output_stem}_v2.hof"
        output_path_db = output_dir / f"{output_stem}.db"
        
        hof_result.hof.export_hof(str(output_path_v1))
        hof_result.hof.export_hof_v2(str(output_path_v2))
        hof_result.hof.save_to_db(str(output_path_db))
        
        # Collect warnings from unresolved fields
        warnings = list(hof_result.warnings)
        for unresolved in hof_result.unresolved:
            warnings.append(
                f"Unresolved HOF field: {unresolved.field_name} "
                f"({unresolved.context}): {unresolved.reason}"
            )
        
        status = "complete" if not hof_result.unresolved else "partial"
        
        return [
            GenerationItemResult(
                family="hof",
                item_key=route_text,
                status=status,
                output_paths=(output_path_v1, output_path_v2, output_path_db),
                warnings=tuple(warnings),
            )
        ]
    except Exception as exc:
        return [
            GenerationItemResult(
                family="hof",
                item_key=route_text,
                status="failed",
                output_paths=(),
                warnings=(f"HOF generation failed: {exc}",),
            )
        ]


def run_generation(
    route_view: RouteView,
    fare_dataset: FareDataset,
    options: GenerationOptions,
    workbook_metadata: dict,
    route_fare_list: RouteFareList | None = None,
) -> GenerationReport:
    """Orchestrate generation families and publish manifest.
    
    Runs independent family jobs in isolation, stages files, publishes valid items
    to stable subfolders, and writes atomic manifest with comprehensive metadata.
    
    Args:
        route_view: Route view with stops, sequences, termini
        fare_dataset: Fare dataset with routes and section fares
        options: Generation options with families, paths, display system
        workbook_metadata: Workbook metadata (id, sha256, cache_status)
        
    Returns:
        GenerationReport with run ID, items, and manifest path
        
    Raises:
        GenerationError: If generation setup fails
    """
    run_id = str(uuid.uuid4())
    
    # Create staging directory
    staging_dir = options.project_root / f".staging_{run_id}"
    staging_dir.mkdir(parents=True, exist_ok=True)
    
    try:
        # Preflight asset checks
        fonts = None
        templates = None
        
        texture_families = {
            "led8",
            "led6",
            "dpip_8word",
            "dpip_3stop",
            "dpip_5stop",
            "dpip_long_route",
            "dpip_long_stop_list",
        }
        
        if options.families & texture_families:
            try:
                fonts = check_font_assets(options.asset_root)
                templates = check_template_assets(options.asset_root)
            except AssetValidationError as exc:
                # If assets fail, disable texture families
                all_results = []
                for family in sorted(options.families & texture_families):
                    all_results.append(
                        GenerationItemResult(
                            family=family,
                            item_key="preflight",
                            status="failed",
                            output_paths=(),
                            warnings=(f"Asset validation failed: {exc}",),
                        )
                    )
                
                # Continue non-texture families; preflight must not suppress HOF.
                preflight_results = all_results
            else:
                preflight_results = []
        else:
            preflight_results = []
        
        # Run families
        all_results = list(preflight_results)
        
        # Audio family
        if "audio" in options.families:
            try:
                audio_results = _run_audio_family(route_view, options.audio_root, staging_dir)
                all_results.extend(audio_results)
            except Exception as exc:
                all_results.append(
                    GenerationItemResult(
                        family="audio",
                        item_key="family",
                        status="failed",
                        output_paths=(),
                        warnings=(f"Audio family failed: {exc}",),
                    )
                )
        
        # LED8 family
        if "led8" in options.families and fonts and templates:
            try:
                led8_results = _run_led8_family(route_view, fonts, templates, staging_dir)
                all_results.extend(led8_results)
            except Exception as exc:
                all_results.append(
                    GenerationItemResult(
                        family="led8",
                        item_key="family",
                        status="failed",
                        output_paths=(),
                        warnings=(f"LED8 family failed: {exc}",),
                    )
                )
        
        # LED6 family
        if "led6" in options.families and fonts and templates:
            try:
                led6_results = _run_led6_family(route_view, fonts, templates, staging_dir)
                all_results.extend(led6_results)
            except Exception as exc:
                all_results.append(
                    GenerationItemResult(
                        family="led6",
                        item_key="family",
                        status="failed",
                        output_paths=(),
                        warnings=(f"LED6 family failed: {exc}",),
                    )
                )
        
        # DPIP 8-word family
        if "dpip_8word" in options.families and fonts and templates:
            try:
                dpip_8word_results = _run_dpip_8word_family(route_view, fonts, templates, staging_dir)
                all_results.extend(dpip_8word_results)
            except Exception as exc:
                all_results.append(
                    GenerationItemResult(
                        family="dpip_8word",
                        item_key="family",
                        status="failed",
                        output_paths=(),
                        warnings=(f"DPIP 8-word family failed: {exc}",),
                    )
                )
        
        # DPIP 3-stop family
        if "dpip_3stop" in options.families and fonts and templates:
            try:
                dpip_3stop_results = _run_dpip_3stop_family(route_view, fonts, templates, staging_dir)
                all_results.extend(dpip_3stop_results)
            except Exception as exc:
                all_results.append(
                    GenerationItemResult(
                        family="dpip_3stop",
                        item_key="family",
                        status="failed",
                        output_paths=(),
                        warnings=(f"DPIP 3-stop family failed: {exc}",),
                    )
                )
        
        # DPIP 5-stop family
        if "dpip_5stop" in options.families and fonts and templates:
            try:
                dpip_5stop_results = _run_dpip_5stop_family(route_view, fonts, templates, staging_dir)
                all_results.extend(dpip_5stop_results)
            except Exception as exc:
                all_results.append(
                    GenerationItemResult(
                        family="dpip_5stop",
                        item_key="family",
                        status="failed",
                        output_paths=(),
                        warnings=(f"DPIP 5-stop family failed: {exc}",),
                    )
                )
        
        # DPIP long-route family
        if "dpip_long_route" in options.families and fonts and templates:
            try:
                dpip_long_route_results = _run_dpip_long_route_family(route_view, fonts, templates, staging_dir)
                all_results.extend(dpip_long_route_results)
            except Exception as exc:
                all_results.append(
                    GenerationItemResult(
                        family="dpip_long_route",
                        item_key="family",
                        status="failed",
                        output_paths=(),
                        warnings=(f"DPIP long-route family failed: {exc}",),
                    )
                )
        
        # DPIP long-color family
        if "dpip_long_color" in options.families:
            try:
                dpip_long_color_results = _run_dpip_long_color_family(route_view, fonts, templates, staging_dir)
                all_results.extend(dpip_long_color_results)
            except Exception as exc:
                all_results.append(
                    GenerationItemResult(
                        family="dpip_long_color",
                        item_key="family",
                        status="failed",
                        output_paths=(),
                        warnings=(f"DPIP long-color family failed: {exc}",),
                    )
                )
        
        # DPIP long-dot family
        if "dpip_long_dot" in options.families:
            try:
                dpip_long_dot_results = _run_dpip_long_dot_family(route_view, fonts, templates, staging_dir)
                all_results.extend(dpip_long_dot_results)
            except Exception as exc:
                all_results.append(
                    GenerationItemResult(
                        family="dpip_long_dot",
                        item_key="family",
                        status="failed",
                        output_paths=(),
                        warnings=(f"DPIP long-dot family failed: {exc}",),
                    )
                )
        
        # DPIP long-stop-list family
        if "dpip_long_stop_list" in options.families and fonts and templates:
            try:
                dpip_long_stop_list_results = _run_dpip_long_stop_list_family(route_view, fonts, templates, staging_dir)
                all_results.extend(dpip_long_stop_list_results)
            except Exception as exc:
                all_results.append(
                    GenerationItemResult(
                        family="dpip_long_stop_list",
                        item_key="family",
                        status="failed",
                        output_paths=(),
                        warnings=(f"DPIP long-stop-list family failed: {exc}",),
                    )
                )
        
        # HOF family
        if "hof" in options.families:
            try:
                hof_results = _run_hof_family(route_view, fare_dataset, options, staging_dir, route_fare_list)
                all_results.extend(hof_results)
            except Exception as exc:
                all_results.append(
                    GenerationItemResult(
                        family="hof",
                        item_key="family",
                        status="failed",
                        output_paths=(),
                        warnings=(f"HOF family failed: {exc}",),
                    )
                )
        
        # Publish valid items to stable folders and get updated paths
        published_results = _publish_valid_items(staging_dir, options.project_root, all_results)
        
        # Write manifest
        manifest_path = options.project_root / "manifest.json"
        _write_manifest(
            manifest_path=manifest_path,
            run_id=run_id,
            route_view=route_view,
            fare_dataset=fare_dataset,
            options=options,
            workbook_metadata=workbook_metadata,
            items=tuple(published_results),
        )
        
        return GenerationReport(
            run_id=run_id,
            selections=(route_view.selection,),
            items=tuple(published_results),
            manifest_path=manifest_path,
        )
    
    finally:
        # Clean up staging directory
        import shutil
        if staging_dir.exists():
            shutil.rmtree(staging_dir, ignore_errors=True)


def run_generation_multi(
    route_views: tuple[RouteView, ...],
    fare_dataset: FareDataset,
    options: GenerationOptions,
    workbook_metadata: dict,
    route_fare_list: RouteFareList | None = None,
) -> GenerationReport:
    """Orchestrate generation families for multiple routes and publish manifest.
    
    Runs independent family jobs in isolation across multiple routes, stages files,
    publishes valid items to stable subfolders, and writes atomic manifest with
    comprehensive metadata.
    
    Args:
        route_views: Tuple of route views to generate
        fare_dataset: Fare dataset with routes and section fares
        options: Generation options with families, paths, display system
        workbook_metadata: Workbook metadata (id, sha256, cache_status)
        
    Returns:
        GenerationReport with run ID, selections, items, and manifest path
        
    Raises:
        GenerationError: If generation setup fails
    """
    if not route_views:
        raise GenerationError("No route views provided")
    
    run_id = str(uuid.uuid4())
    
    # Create staging directory
    staging_dir = options.project_root / f".staging_{run_id}"
    staging_dir.mkdir(parents=True, exist_ok=True)
    
    try:
        # Preflight asset checks
        fonts = None
        templates = None
        
        texture_families = {
            "led8",
            "led6",
            "dpip_8word",
            "dpip_3stop",
            "dpip_5stop",
            "dpip_long_route",
            "dpip_long_stop_list",
        }
        
        all_results = []
        
        if options.families & texture_families:
            try:
                fonts = check_font_assets(options.asset_root)
                templates = check_template_assets(options.asset_root)
            except AssetValidationError as exc:
                # If assets fail, disable texture families
                for family in sorted(options.families & texture_families):
                    all_results.append(
                        GenerationItemResult(
                            family=family,
                            item_key="preflight",
                            status="failed",
                            output_paths=(),
                            warnings=(f"Asset validation failed: {exc}",),
                        )
                    )
        
        # Process each route view
        accumulated_hof = None  # For project-level HOF accumulation
        hof_warnings = []
        hof_unresolved = []
        
        # Build pairing lookup: (route, route_type, bound) -> RouteView
        view_lookup = {}
        for rv in route_views:
            key = (rv.selection.route, rv.selection.route_type, rv.selection.bound)
            view_lookup[key] = rv

        # Track which routes have been processed for HOF (to avoid duplicate pairing)
        hof_processed_views = set()

        for route_view in route_views:
            route_prefix = f"{route_view.selection.route}_{route_view.selection.bound}_{route_view.selection.route_type}"
            
            # Audio family
            if "audio" in options.families:
                try:
                    audio_results = _run_audio_family(route_view, options.audio_root, staging_dir)
                    all_results.extend(audio_results)
                except Exception as exc:
                    all_results.append(
                        GenerationItemResult(
                            family="audio",
                            item_key=f"{route_prefix}_all",
                            status="failed",
                            output_paths=(),
                            warnings=(f"Audio family failed for {route_prefix}: {exc}",),
                        )
                    )
            
            # LED families (only if assets validated)
            if fonts and templates:
                if "led8" in options.families:
                    try:
                        led8_results = _run_led8_family(route_view, fonts, templates, staging_dir)
                        all_results.extend(led8_results)
                    except Exception as exc:
                        all_results.append(
                            GenerationItemResult(
                                family="led8",
                                item_key=f"{route_prefix}_all",
                                status="failed",
                                output_paths=(),
                                warnings=(f"LED8 family failed for {route_prefix}: {exc}",),
                            )
                        )
                
                if "led6" in options.families:
                    try:
                        led6_results = _run_led6_family(route_view, fonts, templates, staging_dir)
                        all_results.extend(led6_results)
                    except Exception as exc:
                        all_results.append(
                            GenerationItemResult(
                                family="led6",
                                item_key=f"{route_prefix}_all",
                                status="failed",
                                output_paths=(),
                                warnings=(f"LED6 family failed for {route_prefix}: {exc}",),
                            )
                        )
                
                # DPIP families
                if "dpip_8word" in options.families:
                    try:
                        dpip_8word_results = _run_dpip_8word_family(route_view, fonts, templates, staging_dir)
                        all_results.extend(dpip_8word_results)
                    except Exception as exc:
                        all_results.append(
                            GenerationItemResult(
                                family="dpip_8word",
                                item_key=f"{route_prefix}_all",
                                status="failed",
                                output_paths=(),
                                warnings=(f"DPIP 8-word family failed for {route_prefix}: {exc}",),
                            )
                        )
                
                if "dpip_3stop" in options.families:
                    try:
                        dpip_3stop_results = _run_dpip_3stop_family(route_view, fonts, templates, staging_dir)
                        all_results.extend(dpip_3stop_results)
                    except Exception as exc:
                        all_results.append(
                            GenerationItemResult(
                                family="dpip_3stop",
                                item_key=f"{route_prefix}_all",
                                status="failed",
                                output_paths=(),
                                warnings=(f"DPIP 3-stop family failed for {route_prefix}: {exc}",),
                            )
                        )
                
                if "dpip_5stop" in options.families:
                    try:
                        dpip_5stop_results = _run_dpip_5stop_family(route_view, fonts, templates, staging_dir)
                        all_results.extend(dpip_5stop_results)
                    except Exception as exc:
                        all_results.append(
                            GenerationItemResult(
                                family="dpip_5stop",
                                item_key=f"{route_prefix}_all",
                                status="failed",
                                output_paths=(),
                                warnings=(f"DPIP 5-stop family failed for {route_prefix}: {exc}",),
                            )
                        )
                
                if "dpip_long_route" in options.families:
                    try:
                        dpip_long_route_results = _run_dpip_long_route_family(route_view, fonts, templates, staging_dir)
                        all_results.extend(dpip_long_route_results)
                    except Exception as exc:
                        all_results.append(
                            GenerationItemResult(
                                family="dpip_long_route",
                                item_key=f"{route_prefix}_all",
                                status="failed",
                                output_paths=(),
                                warnings=(f"DPIP long-route family failed for {route_prefix}: {exc}",),
                            )
                        )
                
                if "dpip_long_stop_list" in options.families:
                    try:
                        dpip_long_stop_list_results = _run_dpip_long_stop_list_family(route_view, fonts, templates, staging_dir)
                        all_results.extend(dpip_long_stop_list_results)
                    except Exception as exc:
                        all_results.append(
                            GenerationItemResult(
                                family="dpip_long_stop_list",
                                item_key=f"{route_prefix}_all",
                                status="failed",
                                output_paths=(),
                                warnings=(f"DPIP long-stop-list family failed for {route_prefix}: {exc}",),
                            )
                        )
            
            # DPIP long families
            if "dpip_long_color" in options.families:
                try:
                    dpip_long_color_results = _run_dpip_long_color_family(route_view, fonts, templates, staging_dir)
                    all_results.extend(dpip_long_color_results)
                except Exception as exc:
                    all_results.append(
                        GenerationItemResult(
                            family="dpip_long_color",
                            item_key=f"{route_prefix}_all",
                            status="failed",
                            output_paths=(),
                            warnings=(f"DPIP long-color family failed for {route_prefix}: {exc}",),
                        )
                    )
            
            if "dpip_long_dot" in options.families:
                try:
                    dpip_long_dot_results = _run_dpip_long_dot_family(route_view, fonts, templates, staging_dir)
                    all_results.extend(dpip_long_dot_results)
                except Exception as exc:
                    all_results.append(
                        GenerationItemResult(
                            family="dpip_long_dot",
                            item_key=f"{route_prefix}_all",
                            status="failed",
                            output_paths=(),
                            warnings=(f"DPIP long-dot family failed for {route_prefix}: {exc}",),
                        )
                    )
            
            # HOF family - accumulate into project-level HOF
            # For paired routes, process only once (on the first route of the pair)
            if "hof" in options.families:
                # Check if this view was already processed as part of a pair
                view_key = (route_view.selection.route, route_view.selection.route_type, route_view.selection.bound)
                if view_key in hof_processed_views:
                    # Skip HOF processing - already handled as opposite_view
                    continue

                try:
                    # Find opposite direction view for pairing
                    opposite_view = None
                    opposite_key = None
                    candidates = []
                    for key, view in view_lookup.items():
                        if (key[0] == route_view.selection.route and
                            key[1] == route_view.selection.route_type and
                            key[2] != route_view.selection.bound):
                            candidates.append((key, view))

                    # Only pair if exactly one opposite bound exists
                    if len(candidates) == 1:
                        opposite_key, opposite_view = candidates[0]
                        # Mark opposite as processed so we don't process it again
                        hof_processed_views.add(opposite_key)

                    # Collect all termini from both directions for paired routes
                    all_termini = route_view.termini
                    if opposite_view is not None:
                        all_termini = route_view.termini + opposite_view.termini

                    hof_result = build_hof_from_route(
                        route_view=route_view,
                        fare_dataset=fare_dataset,
                        route_fare_list=route_fare_list,
                        termini=all_termini,  # Pass all termini for paired routes
                        display_system=options.display_system,
                        audio_root=options.audio_root,
                        hof=accumulated_hof,  # Pass accumulated HOF
                        name="Project HOF" if accumulated_hof is None else None,
                        reviewed_hof_values=dict(options.reviewed_hof_values) if hasattr(options, 'reviewed_hof_values') else {},
                        opposite_view=opposite_view,
                    )

                    # Mark this view as processed
                    hof_processed_views.add(view_key)

                    # Store accumulated HOF for next route
                    accumulated_hof = hof_result.hof

                    # Collect warnings and unresolved fields
                    hof_warnings.extend(hof_result.warnings)
                    hof_unresolved.extend(hof_result.unresolved)

                except Exception as exc:
                    all_results.append(
                        GenerationItemResult(
                            family="hof",
                            item_key=f"{route_prefix}_all",
                            status="failed",
                            output_paths=(),
                            warnings=(f"HOF accumulation failed for {route_prefix}: {exc}",),
                        )
                    )
        
        # Export accumulated project-level HOF
        if "hof" in options.families and accumulated_hof is not None:
            try:
                output_dir = staging_dir / "hof"
                output_dir.mkdir(parents=True, exist_ok=True)
                
                output_stem = "project_hof"
                output_path_v1 = output_dir / f"{output_stem}_v1.hof"
                output_path_v2 = output_dir / f"{output_stem}_v2.hof"
                output_path_db = output_dir / f"{output_stem}.db"
                
                accumulated_hof.export_hof(str(output_path_v1))
                accumulated_hof.export_hof_v2(str(output_path_v2))
                accumulated_hof.save_to_db(str(output_path_db))
                
                # Collect all warnings
                warnings = list(hof_warnings)
                for unresolved in hof_unresolved:
                    warnings.append(
                        f"Unresolved HOF field: {unresolved.field_name} "
                        f"({unresolved.context}): {unresolved.reason}"
                    )
                
                status = "complete" if not hof_unresolved else "partial"
                
                all_results.append(
                    GenerationItemResult(
                        family="hof",
                        item_key="project",
                        status=status,
                        output_paths=(output_path_v1, output_path_v2, output_path_db),
                        warnings=tuple(warnings),
                    )
                )
            except Exception as exc:
                all_results.append(
                    GenerationItemResult(
                        family="hof",
                        item_key="project",
                        status="failed",
                        output_paths=(),
                        warnings=(f"HOF export failed: {exc}",),
                    )
                )
        
        # Publish valid items and get updated paths
        published_results = _publish_valid_items(staging_dir, options.project_root, all_results)
        
        # Write manifest (use first route for now, will be updated to include all)
        manifest_path = options.project_root / "manifest.json"
        _write_manifest_multi(
            manifest_path=manifest_path,
            run_id=run_id,
            route_views=route_views,
            fare_dataset=fare_dataset,
            options=options,
            workbook_metadata=workbook_metadata,
            items=tuple(published_results),
        )
        
        return GenerationReport(
            run_id=run_id,
            selections=tuple(rv.selection for rv in route_views),
            items=tuple(published_results),
            manifest_path=manifest_path,
        )
    
    finally:
        # Clean up staging directory
        import shutil
        if staging_dir.exists():
            shutil.rmtree(staging_dir, ignore_errors=True)


def _publish_valid_items(
    staging_dir: Path,
    project_root: Path,
    items: list[GenerationItemResult],
) -> list[GenerationItemResult]:
    """Publish valid items from staging to stable folders and return updated items.
    
    Args:
        staging_dir: Staging directory
        project_root: Project root directory
        items: Generation items with staging paths
        
    Returns:
        List of GenerationItemResult with published paths
    """
    import shutil
    
    published_items = []
    
    for item in items:
        if item.status in ("complete", "partial") and item.output_paths:
            published_paths = []
            for output_path in item.output_paths:
                if output_path.exists():
                    # Determine target folder
                    relative_path = output_path.relative_to(staging_dir)
                    target_path = project_root / relative_path
                    target_path.parent.mkdir(parents=True, exist_ok=True)
                    
                    # Copy to target
                    shutil.copy2(output_path, target_path)
                    published_paths.append(target_path)
                else:
                    # Keep original path if file doesn't exist
                    published_paths.append(output_path)
            
            # Create new item with published paths
            published_items.append(
                GenerationItemResult(
                    family=item.family,
                    item_key=item.item_key,
                    status=item.status,
                    output_paths=tuple(published_paths),
                    warnings=item.warnings,
                )
            )
        else:
            # Keep items with no outputs or failed status as-is
            published_items.append(item)
    
    return published_items


def _write_manifest(
    manifest_path: Path,
    run_id: str,
    route_view: RouteView,
    fare_dataset: FareDataset,
    options: GenerationOptions,
    workbook_metadata: dict,
    items: tuple[GenerationItemResult, ...],
) -> None:
    """Write manifest atomically.
    
    Args:
        manifest_path: Manifest path
        run_id: Run ID
        route_view: Route view
        fare_dataset: Fare dataset
        options: Generation options
        workbook_metadata: Workbook metadata
        items: Generation items
    """
    # Compute input asset hashes
    input_hashes = {}
    if (options.asset_root / "fonts" / "MicrosoftJhengHei-Bold.ttf").exists():
        input_hashes["MicrosoftJhengHei-Bold.ttf"] = _compute_file_hash(
            options.asset_root / "fonts" / "MicrosoftJhengHei-Bold.ttf"
        )
    if (options.asset_root / "fonts" / "NewKailun_MingLiU.ttf").exists():
        input_hashes["NewKailun_MingLiU.ttf"] = _compute_file_hash(
            options.asset_root / "fonts" / "NewKailun_MingLiU.ttf"
        )
    
    # Get full fare
    route_id = f"{route_view.selection.route}-{route_view.selection.bound}"
    full_fare = ""
    route_fare_record = find_route_fare(
        fare_dataset, route_view.selection.route, route_view.selection.bound
    )
    if route_fare_record is not None:
        full_fare = route_fare_record.full_fare
    
    # Get resolved section fares
    resolved_fares = []
    unresolved_fares = []
    
    # Find matching route fare record
    route_fare_record = find_route_fare(
        fare_dataset, route_view.selection.route, route_view.selection.bound
    )
    
    # Build served stop sequence map (sequence -> position)
    served_stop_sequences = []
    for seq in route_view.sequences:
        if seq.record_kind == "stop":
            served_stop_sequences.append(seq.sequence)
    
    # Process section markers
    for seq in route_view.sequences:
        if seq.record_kind == "section":
            section_seq = seq.sequence
            
            # Find on_seq (last served stop before section)
            on_seq = None
            for served_seq in reversed(served_stop_sequences):
                if served_seq < section_seq:
                    on_seq = served_seq
                    break
            
            # Find off_seq (first served stop after section)
            off_seq = None
            for served_seq in served_stop_sequences:
                if served_seq > section_seq:
                    off_seq = served_seq
                    break
            
            # If we have both on_seq and off_seq, look up fare
            if on_seq is not None and off_seq is not None:
                if route_fare_record is None:
                    unresolved_fares.append(
                        {
                            "route_id": route_id,
                            "section_seq": section_seq,
                            "on_seq": on_seq,
                            "off_seq": off_seq,
                            "reason": f"Route {route_id} not found in FareDataset",
                        }
                    )
                else:
                    # Search section_fares for exact match
                    matched_fares = []
                    for fare in route_fare_record.section_fares:
                        if (
                            fare_route_matches(
                                fare,
                                route_view.selection.route,
                                route_fare_record.route_seq,
                                route_fare_record.route_id,
                            )
                            and fare.route_seq == route_fare_record.route_seq
                            and fare.on_seq == on_seq
                            and fare.off_seq == off_seq
                        ):
                            matched_fares.append(fare)
                    
                    if len(matched_fares) == 0:
                        unresolved_fares.append(
                            {
                                "route_id": route_id,
                                "route_seq": route_fare_record.route_seq,
                                "section_seq": section_seq,
                                "on_seq": on_seq,
                                "off_seq": off_seq,
                                "reason": "No matching fare record found",
                            }
                        )
                    elif len(matched_fares) == 1:
                        resolved_fares.append(
                            {
                                "route_id": route_id,
                                "route_seq": route_fare_record.route_seq,
                                "section_seq": section_seq,
                                "on_seq": on_seq,
                                "off_seq": off_seq,
                                "day_code": matched_fares[0].day_code,
                                "price": matched_fares[0].price,
                                "last_update_date": matched_fares[0].last_update_date,
                            }
                        )
                    else:
                        # Multiple conflicting matches
                        unresolved_fares.append(
                            {
                                "route_id": route_id,
                                "route_seq": route_fare_record.route_seq,
                                "section_seq": section_seq,
                                "on_seq": on_seq,
                                "off_seq": off_seq,
                                "reason": f"Conflicting fares: {len(matched_fares)} records with different day_code/price",
                                "conflicting_fares": [
                                    {
                                        "day_code": fare.day_code,
                                        "price": fare.price,
                                        "last_update_date": fare.last_update_date,
                                    }
                                    for fare in matched_fares
                                ],
                            }
                        )
            else:
                # Missing on_seq or off_seq
                # Determine specific reason for clarity
                if on_seq is None and off_seq is None:
                    reason = "Section marker before first stop (no on_seq or off_seq available)"
                elif off_seq is None:
                    reason = "Section marker at terminus (no subsequent stop for off_seq)"
                elif on_seq is None:
                    reason = "Section marker before first stop (no preceding stop for on_seq)"
                else:
                    reason = f"Cannot determine fare boundary: on_seq={on_seq}, off_seq={off_seq}"
                
                unresolved_fares.append(
                    {
                        "route_id": route_id,
                        "section_seq": section_seq,
                        "on_seq": on_seq,
                        "off_seq": off_seq,
                        "reason": reason,
                    }
                )
    
    # Convert items to dict
    output_items = []
    for item in sorted(items, key=lambda x: (x.family, x.item_key)):
        output_hashes = {}
        for output_path in item.output_paths:
            if output_path.exists():
                output_hashes[str(output_path.relative_to(options.project_root))] = _compute_file_hash(output_path)
        
        output_items.append(
            {
                "family": item.family,
                "item_key": item.item_key,
                "status": item.status,
                "output_paths": [str(p.relative_to(options.project_root)) for p in item.output_paths],
                "output_hashes": output_hashes,
                "warnings": list(item.warnings),
            }
        )
    
    # Build manifest
    manifest = {
        "run_id": run_id,
        "route": route_view.selection.route,
        "bound": route_view.selection.bound,
        "route_type": route_view.selection.route_type,
        "workbook_id": workbook_metadata.get("source_id", ""),
        "workbook_sha256": workbook_metadata.get("sha256", ""),
        "workbook_cache_status": workbook_metadata.get("cache_status", ""),
        "fare_source_url": fare_dataset.source_url,
        "fare_source_sha256": fare_dataset.source_sha256,
        "fare_cache_status": fare_dataset.cache_status,
        "full_fare": full_fare,
        "resolved_section_fares": resolved_fares,
        "unresolved_section_fares": unresolved_fares,
        "enabled_families": sorted(options.families),
        "display_system": options.display_system,
        "audio_root": str(options.audio_root),
        "asset_root": str(options.asset_root),
        "project_root": str(options.project_root),
        "reviewed_hof_values": dict(options.reviewed_hof_values),
        "input_asset_hashes": input_hashes,
        "output_items": output_items,
        "warnings": [],
    }
    
    # Write atomically
    temp_path = manifest_path.with_suffix(".tmp")
    with open(temp_path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2, ensure_ascii=False)
    
    temp_path.replace(manifest_path)


def _write_manifest_multi(
    manifest_path: Path,
    run_id: str,
    route_views: tuple[RouteView, ...],
    fare_dataset: FareDataset,
    options: GenerationOptions,
    workbook_metadata: dict,
    items: tuple[GenerationItemResult, ...],
) -> None:
    """Write manifest atomically for multiple routes.
    
    Args:
        manifest_path: Manifest path
        run_id: Run ID
        route_views: Tuple of route views
        fare_dataset: Fare dataset
        options: Generation options
        workbook_metadata: Workbook metadata
        items: Generation items
    """
    # Compute input asset hashes
    input_hashes = {}
    if (options.asset_root / "fonts" / "MicrosoftJhengHei-Bold.ttf").exists():
        input_hashes["MicrosoftJhengHei-Bold.ttf"] = _compute_file_hash(
            options.asset_root / "fonts" / "MicrosoftJhengHei-Bold.ttf"
        )
    if (options.asset_root / "fonts" / "NewKailun_MingLiU.ttf").exists():
        input_hashes["NewKailun_MingLiU.ttf"] = _compute_file_hash(
            options.asset_root / "fonts" / "NewKailun_MingLiU.ttf"
        )
    
    # Process each route view to collect fares
    routes_info = []
    for route_view in route_views:
        route_id = f"{route_view.selection.route}-{route_view.selection.bound}"
        full_fare = ""
        route_fare_record = find_route_fare(
            fare_dataset, route_view.selection.route, route_view.selection.bound
        )
        if route_fare_record is not None:
            full_fare = route_fare_record.full_fare
        
        # Get resolved section fares for this route
        resolved_fares = []
        unresolved_fares = []
        
        # Find matching route fare record
        route_fare_record = find_route_fare(
            fare_dataset, route_view.selection.route, route_view.selection.bound
        )
        
        # Build served stop sequence map (sequence -> position)
        served_stop_sequences = []
        for seq in route_view.sequences:
            if seq.record_kind == "stop":
                served_stop_sequences.append(seq.sequence)
        
        # Process section markers
        for seq in route_view.sequences:
            if seq.record_kind == "section":
                section_seq = seq.sequence
                
                # Find on_seq (last served stop before section)
                on_seq = None
                for served_seq in reversed(served_stop_sequences):
                    if served_seq < section_seq:
                        on_seq = served_seq
                        break
                
                # Find off_seq (first served stop after section)
                off_seq = None
                for served_seq in served_stop_sequences:
                    if served_seq > section_seq:
                        off_seq = served_seq
                        break
                
                # If we have both on_seq and off_seq, look up fare
                if on_seq is not None and off_seq is not None:
                    if route_fare_record is None:
                        unresolved_fares.append(
                            {
                                "route_id": route_id,
                                "section_seq": section_seq,
                                "on_seq": on_seq,
                                "off_seq": off_seq,
                                "reason": f"Route {route_id} not found in FareDataset",
                            }
                        )
                    else:
                        # Search section_fares for exact match
                        matched_fares = []
                        for fare in route_fare_record.section_fares:
                            if (
                                fare_route_matches(
                                    fare,
                                    route_view.selection.route,
                                    route_fare_record.route_seq,
                                    route_fare_record.route_id,
                                )
                                and fare.route_seq == route_fare_record.route_seq
                                and fare.on_seq == on_seq
                                and fare.off_seq == off_seq
                            ):
                                matched_fares.append(fare)
                        
                        if not matched_fares:
                            unresolved_fares.append(
                                {
                                    "route_id": route_id,
                                    "route_seq": route_fare_record.route_seq,
                                    "section_seq": section_seq,
                                    "on_seq": on_seq,
                                    "off_seq": off_seq,
                                    "reason": "No matching fare record found",
                                }
                            )
                        elif len(matched_fares) == 1:
                            resolved_fares.append(
                                {
                                    "route_id": route_id,
                                    "route_seq": route_fare_record.route_seq,
                                    "section_seq": section_seq,
                                    "on_seq": on_seq,
                                    "off_seq": off_seq,
                                    "day_code": matched_fares[0].day_code,
                                    "price": matched_fares[0].price,
                                    "last_update_date": matched_fares[0].last_update_date,
                                }
                            )
                        else:
                            # Multiple conflicting matches
                            unresolved_fares.append(
                                {
                                    "route_id": route_id,
                                    "route_seq": route_fare_record.route_seq,
                                    "section_seq": section_seq,
                                    "on_seq": on_seq,
                                    "off_seq": off_seq,
                                    "reason": f"Conflicting fares: {len(matched_fares)} records with different day_code/price",
                                    "conflicting_fares": [
                                        {
                                            "day_code": fare.day_code,
                                            "price": fare.price,
                                            "last_update_date": fare.last_update_date,
                                        }
                                        for fare in matched_fares
                                    ],
                                }
                            )
                else:
                    # Missing on_seq or off_seq
                    # Determine specific reason for clarity
                    if on_seq is None and off_seq is None:
                        reason = "Section marker before first stop (no on_seq or off_seq available)"
                    elif off_seq is None:
                        reason = "Section marker at terminus (no subsequent stop for off_seq)"
                    elif on_seq is None:
                        reason = "Section marker before first stop (no preceding stop for on_seq)"
                    else:
                        reason = f"Cannot determine fare boundary: on_seq={on_seq}, off_seq={off_seq}"
                    
                    unresolved_fares.append(
                        {
                            "route_id": route_id,
                            "section_seq": section_seq,
                            "on_seq": on_seq,
                            "off_seq": off_seq,
                            "reason": reason,
                        }
                    )
        
        routes_info.append(
            {
                "route": route_view.selection.route,
                "bound": route_view.selection.bound,
                "route_type": route_view.selection.route_type,
                "full_fare": full_fare,
                "resolved_section_fares": resolved_fares,
                "unresolved_section_fares": unresolved_fares,
            }
        )
    
    # Convert items to dict
    output_items = []
    for item in sorted(items, key=lambda x: (x.family, x.item_key)):
        output_hashes = {}
        for output_path in item.output_paths:
            if output_path.exists():
                output_hashes[str(output_path.relative_to(options.project_root))] = _compute_file_hash(output_path)
        
        output_items.append(
            {
                "family": item.family,
                "item_key": item.item_key,
                "status": item.status,
                "output_paths": [str(p.relative_to(options.project_root)) for p in item.output_paths],
                "output_hashes": output_hashes,
                "warnings": list(item.warnings),
            }
        )
    
    # Build manifest
    manifest = {
        "run_id": run_id,
        "routes": routes_info,
        "workbook_id": workbook_metadata.get("source_id", ""),
        "workbook_sha256": workbook_metadata.get("sha256", ""),
        "workbook_cache_status": workbook_metadata.get("cache_status", ""),
        "fare_source_url": fare_dataset.source_url,
        "fare_source_sha256": fare_dataset.source_sha256,
        "fare_cache_status": fare_dataset.cache_status,
        "enabled_families": sorted(options.families),
        "display_system": options.display_system,
        "audio_root": str(options.audio_root),
        "asset_root": str(options.asset_root),
        "project_root": str(options.project_root),
        "reviewed_hof_values": dict(options.reviewed_hof_values),
        "input_asset_hashes": input_hashes,
        "output_items": output_items,
        "warnings": [],
    }
    
    # Write atomically
    temp_path = manifest_path.with_suffix(".tmp")
    with open(temp_path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2, ensure_ascii=False)
    
    temp_path.replace(manifest_path)
