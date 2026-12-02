"""Generation orchestration and manifest publishing.

Runs independent family jobs, isolates failures, stages files, publishes valid items,
and writes atomic manifest with run metadata, input hashes, output paths, and warnings.
"""

import hashlib
import json
import tempfile
import uuid
from contextvars import ContextVar
from functools import partial
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Callable, Literal, Sequence

from .asset_jobs import AssetJob, AssetJobs
from .audio import AudioAssemblyResult, assemble_audio
from .fare_data import fare_route_matches, find_route_fare, resolve_view_fares
from . import naming
from .export_plan import get_dpip_stop_name, get_terminal_stop, get_trip_key, get_welcome_stop, runtime_asset_path
from .hof_builder import UnresolvedHOFResult, build_hof_from_route
from .human_review import apply_reviews, review_manifest, stop_key, _boundary_index
from .route_data import TerminusIdentityError, disambiguate_termini
from .models import (
    FareDataset,
    GenerationItemResult,
    GenerationOptions,
    GenerationReport,
    RouteFareList,
    RouteView,
    SequenceRecord,
    StopRecord,
)
from .textures.common import (
    AssetValidationError,
    FontAssets,
    TemplateAssets,
    check_font_assets,
    check_template_assets,
)
from .textures.dpip_basic import (
    DPIPItemResult,
    generate_dpip_3stop_item,
    generate_dpip_5stop_item,
    dpip_8word_pages,
    generate_dpip_8word_item,
    FIRST_STOP_PAGE,
    seed_dpip_trip_pages,
)
from .textures.dpip_long import (
    DPIPLongItemResult,
    generate_dpip_long_color,
    generate_dpip_long_dot,
    generate_dpip_long_route,
    generate_dpip_long_stop_list,
)
from .textures.led import LEDItemResult, generate_led6_item, generate_led8_item, led_written_pages
from .textures.dpip_long_input import build_long_input


_ASSET_BINDINGS = ContextVar("hof_asset_bindings", default=())
_PLANNED_JOBS = ContextVar("hof_asset_jobs", default=None)


def _runtime_names(route_view, stop, source_name):
    names = tuple(dict.fromkeys(
        binding.runtime_name for binding in _ASSET_BINDINGS.get()
        if binding.selection == route_view.selection and binding.stop == stop
        and binding.source_name == source_name
    ))
    return names or (source_name,)


class GenerationError(Exception):
    """Base exception for generation operations."""


def _variant_output_routes(route_views: Sequence[RouteView]) -> dict[tuple[str, str], str]:
    """Keep normal labels; append positive suffixes to each selected special service."""
    normal_kinds = ("正常", "normal", "1", "bus", "default", "regular", "")
    reserved = {view.selection.route for view in route_views}
    aliases = {}
    for route in sorted(reserved):
        kinds = sorted({view.selection.route_type for view in route_views if view.selection.route == route})
        normal = next((kind for token in normal_kinds for kind in kinds if kind.casefold() == token), None)
        suffix = 1
        for kind in kinds:
            if kind == normal:
                aliases[(route, kind)] = route
                continue
            while f"{route}{suffix}" in reserved:
                suffix += 1
            alias = f"{route}{suffix}"
            aliases[(route, kind)] = alias
            reserved.add(alias)
            suffix += 1
    return aliases


def _ensure_safe_trip_codes(hof) -> None:
    """Preserve readable labels while keeping every numeric lookup exact in float32."""
    used = set()
    pending = []
    for info in sorted(getattr(hof, "infosystem", ()), key=lambda item: item.route):
        trips = (info.trip1_class, info.trip2_class)
        try:
            pair = tuple(int(trip.ericcode) for trip in trips)
        except (TypeError, ValueError):
            pair = (0, 0)
        if (pair[0] != pair[1] and all(0 < code < 2 ** 24 and code not in used for code in pair)):
            used.update(pair)
        else:
            pending.append(trips)
    stem = 1
    for trips in pending:
        while stem <= 9999:
            pair = (stem * 100 + 91, stem * 100 + 92)
            stem += 1
            if not any(code in used for code in pair):
                break
        else:
            raise GenerationError("No distinct OMSI trip lookup codes remain")
        used.update(pair)
        for trip, code in zip(trips, pair):
            trip.ericcode = str(code)


def _unique_opposite_view(
    route_view: RouteView, route_views: tuple[RouteView, ...]
) -> RouteView | None:
    """Return the only same-route, same-type view whose bound differs, else None."""
    selection = route_view.selection
    group = [
        view
        for view in route_views
        if (view.selection.route, view.selection.route_type) == (selection.route, selection.route_type)
    ]
    if len(group) != 2 or group[0].selection.bound == group[1].selection.bound:
        return None
    return group[1] if group[0] is route_view else group[0]


def _disambiguated_views(route_views: tuple[RouteView, ...]) -> tuple[RouteView, ...]:
    """Suffix the codes of termini that share a trip identity within a paired route (spec section 5).

    Pairs are the ones ``build_hof_from_route`` sees. A pair that cannot be
    disambiguated is left as is; the HOF builder reports it.
    Also disambiguates distinct route_types ending at the same terminus (Option B).
    """
    updated = list(route_views)
    done: set[int] = set()
    for index, view in enumerate(route_views):
        if index in done:
            continue
        opposite = _unique_opposite_view(view, route_views)
        members = [index]
        if opposite is not None:
            members.append(next(i for i, other in enumerate(route_views) if other is opposite))
        done.update(members)
        combined = tuple(t for i in members for t in route_views[i].termini)
        try:
            fixed = disambiguate_termini(combined)
        except TerminusIdentityError:
            continue
        start = 0
        for i in members:
            count = len(route_views[i].termini)
            updated[i] = replace(route_views[i], termini=fixed[start:start + count])
            start += count

    # Disambiguate distinct route_types sharing trip keys (Option B)
    by_route: dict[str, list[int]] = {}
    for i, v in enumerate(updated):
        by_route.setdefault(v.selection.route, []).append(i)

    for route, indices in by_route.items():
        distinct_types: list[str] = []
        for i in indices:
            rt = updated[i].selection.route_type
            if rt not in distinct_types:
                distinct_types.append(rt)

        if len(distinct_types) > 1:
            trip_keys_by_type: dict[str, set[str]] = {}
            for i in indices:
                v = updated[i]
                rt = v.selection.route_type
                tk = get_trip_key(v)
                if tk:
                    trip_keys_by_type.setdefault(rt, set()).add(tk)

            has_collision = False
            types_list = list(trip_keys_by_type.keys())
            for i_t, t1 in enumerate(types_list):
                for t2 in types_list[i_t + 1:]:
                    if trip_keys_by_type[t1] & trip_keys_by_type[t2]:
                        has_collision = True
                        break
                if has_collision:
                    break

            if has_collision:
                def sort_key(t):
                    if t in ("正常", "normal", "1"):
                        return (0, t)
                    return (1, t)

                distinct_types.sort(key=sort_key)
                type_to_suffix = {}
                for rank, t in enumerate(distinct_types):
                    type_to_suffix[t] = "" if rank == 0 else str(rank)

                for i in indices:
                    v = updated[i]
                    suffix = type_to_suffix.get(v.selection.route_type, "")
                    if suffix:
                        new_termini = []
                        for term in v.termini:
                            if not term.code.endswith(suffix):
                                new_termini.append(replace(term, code=f"{term.code}{suffix}"))
                            else:
                                new_termini.append(term)
                        updated[i] = replace(v, termini=tuple(new_termini))

    return tuple(updated)


def _served_hof_stop_names(
    route_view: RouteView, include_controls: bool = False, include_blank: bool = True
) -> list[tuple[StopRecord, str]]:
    """Return served-stop identities and optionally autoskip-only control identities."""
    stops = {stop.stop_id: stop for stop in route_view.stops}
    kinds = ("stop",)
    if include_controls:
        stops.update({stop.stop_id: stop for stop in route_view.control_stops})
        kinds = ("stop", "annotation", "section")
    result = []
    seen = set()
    for sequence in route_view.sequences:
        if sequence.record_kind not in kinds:
            continue
        stop = stops.get(sequence.stop_id)
        if stop is None:
            continue
        if sequence.record_kind == "annotation" and not include_blank:
            if stop.stop_id.startswith("BLANK") or not (stop.name_tc.strip() or stop.name_en.strip()):
                continue
        for _, identity in naming.stop_identities(stop, control=sequence.record_kind != "stop"):
            for name in _runtime_names(route_view, stop, identity.name):
                key = (stop, name)
                if key not in seen:
                    seen.add(key)
                    result.append((stop, name))
    return result


def _scan_asset_stems(route_view: RouteView, include_controls: bool = False, include_blank: bool = True):
    targets = []
    conflicts = []
    owners: dict[str, tuple[StopRecord, str]] = {}
    for stop, runtime_name in _served_hof_stop_names(route_view, include_controls, include_blank):
        stem = naming.asset_stem(runtime_name, stop.stop_id)
        owner = owners.get(stem)
        if owner is None:
            owners[stem] = (stop, runtime_name)
            targets.append((stop, runtime_name, stem))
        elif owner[1] != runtime_name:
            conflicts.append((stop, runtime_name, stem, owner))
        elif owner[0] != stop and _PLANNED_JOBS.get() is not None:
            targets.append((stop, runtime_name, stem))
    return targets, conflicts


def _unique_asset_targets(
    route_view: RouteView, include_controls: bool = False, include_blank: bool = True
) -> list[tuple[StopRecord, str, str]]:
    """Return one (stop, runtime name, asset stem) per distinct runtime name and stem."""
    return _scan_asset_stems(route_view, include_controls, include_blank)[0]


def _announcement_led_targets(
    route_view: RouteView,
) -> list[tuple[StopRecord, str, str]]:
    """Return welcome and thank-you records that need LED assets."""
    stops = {stop.stop_id: stop for stop in route_view.stops}
    targets = []
    for suffix, prefix in (("W", "~"), ("G", "#")):
        sequence = next(
            (
                seq
                for seq in route_view.sequences
                if seq.record_kind == "announcement"
                and seq.stop_id.endswith(suffix)
            ),
            None,
        )
        if sequence is None:
            continue
        stop = stops.get(sequence.stop_id)
        if stop is None:
            continue
        bound_names = tuple(dict.fromkeys(
            binding.runtime_name
            for binding in _ASSET_BINDINGS.get()
            if binding.selection == route_view.selection
            and binding.stop == stop
            and binding.source_name.startswith(prefix)
        ))
        runtime_names = bound_names or (
            prefix + (get_trip_key(route_view) or route_view.selection.route),
        )
        targets.extend(
            (stop, runtime_name, naming.asset_stem(runtime_name))
            for runtime_name in runtime_names
        )
    return targets


def _stem_conflicts(route_view: RouteView) -> list[GenerationItemResult]:
    """One failed item per distinct runtime identity whose asset stem is owned by another."""
    selection = route_view.selection
    prefix = f"{selection.route}_{selection.bound}_{selection.route_type}"
    results = []
    seen = set()
    for stop, runtime_name, stem, (owner_stop, owner_name) in _scan_asset_stems(route_view, True)[1]:
        identity = runtime_name.removeprefix("_")
        if identity in seen:
            continue
        seen.add(identity)
        results.append(GenerationItemResult(
            family="asset_stem",
            item_key=f"{prefix}:{stop.stop_id}:{identity}",
            status="failed",
            output_paths=(),
            warnings=(
                f"Asset stem '{stem}' for '{runtime_name}' (stop {stop.stop_id}) "
                f"collides with '{owner_name}' (stop {owner_stop.stop_id})",
            ),
            selection=selection,
        ))
    return results


def _trip_key_conflicts(route_views: tuple[RouteView, ...]) -> dict[int, GenerationItemResult]:
    """Reject later views that claim an existing trip key with different inputs."""
    seen = {}
    conflicts = {}
    for view in route_views:
        key = get_dpip_stop_name(view)
        if key is None:
            continue
        inputs = _trip_asset_inputs(view)
        if key in seen and seen[key] != inputs:
            selection = view.selection
            conflicts[id(view)] = GenerationItemResult(
                family="dpip_trip_key",
                item_key=f"{selection.route}_{selection.bound}_{selection.route_type}",
                status="failed",
                output_paths=(),
                warnings=(f"Trip key '{key}' is already used by another route view; its trip textures were skipped",),
                selection=selection,
            )
        else:
            seen[key] = inputs
    return conflicts


def _trip_asset_inputs(view):
    return (
        view.selection.route, view.stops, view.control_stops,
        tuple((seq.sequence, seq.stop_id, seq.record_kind) for seq in view.sequences),
        view.termini,
    )


def _welcome_stem(route_view: RouteView) -> str:
    """Asset stem of the 8-word welcome page: ``~<trip key>``, or ``~<route>`` without a terminal stop."""
    key = get_trip_key(route_view)
    return naming.asset_stem(f"~{key}" if key else f"~{route_view.selection.route}")


def _welcome_targets(route_view, include_welcome=True):
    bound = [binding for binding in _ASSET_BINDINGS.get()
             if binding.selection == route_view.selection and binding.source_name.startswith("~")]
    if bound:
        return list(dict.fromkeys((binding.stop, binding.runtime_name) for binding in bound))
    welcome = get_welcome_stop(route_view)
    if welcome and include_welcome:
        tc, en = welcome
        return [(StopRecord("welcome", name_tc=tc, name_en=en), _welcome_stem(route_view))]
    return []


def _seed_trip_result(
    family: str,
    trip_dir: Path,
    templates: TemplateAssets,
    leading_blanks: int,
    last_page: int,
    trailing_blanks: int,
    end_on_last: bool = False,
) -> list[GenerationItemResult]:
    """Write seed and trailing pages when the last stop page was generated."""
    if last_page < FIRST_STOP_PAGE:
        return []
    try:
        paths = seed_dpip_trip_pages(trip_dir, templates, leading_blanks, last_page, trailing_blanks, end_on_last)
        return [GenerationItemResult(family, "seed_end", "complete", tuple(paths), ())]
    except Exception as exc:
        return [GenerationItemResult(family, "seed_end", "failed", (), (f"Seed/end pages failed: {exc}",))]


def _led_pages(name_tc: str, six_word: bool) -> tuple[str, str]:
    """Return the page-count lead and @-separated Chinese text for an LED call."""
    text = name_tc.replace("|", "@").replace(">", "@")
    text = text.replace("~", "@" if six_word else "")
    return "!" * min(text.count("@"), 2), text


_TRIP_FAMILIES = frozenset({
    "dpip_3stop", "dpip_5stop", "dpip_long_route", "dpip_long_color", "dpip_long_dot", "dpip_long_stop_list",
})
_TEXTURE_FAMILIES = _TRIP_FAMILIES | {"led8", "led6", "dpip_8word"}


def _page_path(base: Path, page: int) -> Path:
    """Page ``n >= 2`` of a multi-page asset: ``<stem>_<n><ext>`` (spec section 3.4)."""
    return base if page == 1 else base.with_name(f"{base.stem}_{page}{base.suffix}")


def _trip_sequences(route_view: RouteView) -> list[SequenceRecord]:
    """Served-stop sequences numbered by the basic 3-stop and 5-stop families."""
    return [
        seq for seq in route_view.sequences
        if seq.record_kind == "stop" and seq.sequence != 0 and not seq.stop_id.endswith("G")
    ]


def _numbered_trip_stops(route_view: RouteView) -> list[tuple[int, StopRecord]]:
    """(page number, stop) for the 3-stop and 5-stop families, numbered as the generators do."""
    stops = {stop.stop_id: stop for stop in route_view.stops}
    return [
        (page, stops[seq.stop_id])
        for page, seq in enumerate(_trip_sequences(route_view), FIRST_STOP_PAGE)
        if seq.stop_id in stops
    ]


def _expected_assets(
    route_view: RouteView, families: frozenset[str], root: Path, include_welcome: bool
) -> list[tuple[str, str, Path]]:
    """(subject, asset family, path) for every file the enabled ``families`` must have written under ``root``.

    Derived from ``naming.stop_identities`` and the enabled family set, not from
    what the generators reported, so a skipped file cannot go unnoticed (spec I2).
    """
    expected = []

    def stop_files(asset_family: str, with_controls: bool, pages_of, with_blank: bool = True) -> None:
        for stop, name, stem in _unique_asset_targets(route_view, include_controls=with_controls, include_blank=with_blank):
            if asset_family == "Sound" and not name.startswith("_"):
                continue
            base = runtime_asset_path(asset_family, stem, root)
            for page in pages_of(stop, name):
                expected.append((f"stop {stop.stop_id} ({name})", asset_family, _page_path(base, page)))

    def led(six_word: bool):
        def pages_of(stop: StopRecord, name: str) -> list[int]:
            return led_written_pages(*_led_pages(stop.name_tc, six_word), six_word)
        return pages_of

    if "audio" in families:
        stop_files("Sound", True, lambda stop, name: [1], with_blank=True)
        for stop, name, stem in _announcement_audio_targets(route_view):
            expected.append((f"announcement {stop.stop_id} ({name})", "Sound",
                             runtime_asset_path("Sound", stem, root)))
    if "led8" in families:
        stop_files("mon", True, led(False), with_blank=False)
        for stop, name, stem in _announcement_led_targets(route_view):
            expected.append((f"announcement {stop.stop_id} ({name})", "mon",
                             runtime_asset_path("mon", stem, root)))
    if "led6" in families:
        stop_files("6mon", True, led(True), with_blank=False)
        for stop, name, stem in _announcement_led_targets(route_view):
            expected.append((f"announcement {stop.stop_id} ({name})", "6mon",
                             runtime_asset_path("6mon", stem, root)))
    if "dpip_8word" in families:
        stop_files(
            "8_words_chi", True,
            lambda stop, name: range(1, len(dpip_8word_pages(name, stop.name_tc.replace("~", ""))) + 1),
            with_blank=False,
        )
        for welcome, name in _welcome_targets(route_view, include_welcome):
            stem = naming.asset_stem(name)
            count = len(dpip_8word_pages(name, welcome.name_tc.replace("~", "")))
            for page in range(1, count + 1):
                expected.append((f"welcome {stem}", "8_words_chi",
                                 _page_path(runtime_asset_path("8_words_chi", stem, root), page)))

    key = get_dpip_stop_name(route_view)
    if key is None:
        return expected
    for family, asset_family in (("dpip_3stop", "3_stop_mon"), ("dpip_5stop", "LONG_5_stop")):
        if family in families:
            for page, stop in _numbered_trip_stops(route_view):
                name = naming.stop_identities(stop)[-1][1].name
                expected.append((f"stop {stop.stop_id} ({name})", asset_family,
                                 runtime_asset_path(asset_family, key, root, page_index=page)))
    if "dpip_long_route" in families:
        expected.append((f"trip {key}", "LONG_route", runtime_asset_path("LONG_route", key, root)))
    long_input = build_long_input(route_view)
    long_counts = (
        ("dpip_long_color", "LONG_base_color", "color"),
        ("dpip_long_dot", "LONG_dot", "dot"),
        ("dpip_long_stop_list", "LONG_stop_list", "stop_list"),
    )
    for family, asset_family, layout_family in long_counts:
        if family in families:
            for page in range(1, long_input.page_count(layout_family) + 1):
                expected.append((f"trip {key}", asset_family,
                                 runtime_asset_path(asset_family, key, root, page_index=page)))
    return expected


def check_asset_completeness(
    route_view: RouteView,
    families: frozenset[str] | set[str],
    staging_dir: Path,
    project_root: Path,
    *,
    assets_ok: bool = True,
    trip_ok: bool = True,
    reported: Sequence[GenerationItemResult] = (),
) -> list[GenerationItemResult]:
    """Spec I2: one failed item per file an enabled family should have written but did not.

    Files are looked up under ``staging_dir`` (before publishing) and reported at
    their ``project_root`` path, where the runtime will read them. ``assets_ok`` is
    False when font/template preflight failed (texture families did not run) and
    ``trip_ok`` is False for a view whose trip key another view already owns; both
    already carry their own failed item. A file that a failed or partial item in
    ``reported`` already names is not reported a second time; an item that claims
    "complete" without writing the file is still reported. The check only reads
    the filesystem, so it cannot disturb the HOF builder's rollback.
    """
    claimed = {path for item in reported if item.status in ("failed", "partial") for path in item.output_paths}
    ran = frozenset(families)
    if not assets_ok:
        ran -= _TEXTURE_FAMILIES
    if not trip_ok:
        ran -= _TRIP_FAMILIES
    selection = route_view.selection
    prefix = f"{selection.route}_{selection.bound}_{selection.route_type}"
    results = []
    for subject, asset_family, path in _expected_assets(route_view, ran, project_root, trip_ok):
        staged = staging_dir / path.relative_to(project_root)
        if staged.is_file() or staged in claimed:
            continue
        results.append(GenerationItemResult(
            family="asset_completeness",
            item_key=f"{prefix}:{asset_family}:{path.name}",
            status="failed",
            output_paths=(),
            warnings=(f"Missing {asset_family} file for {subject}: {path}",),
            selection=selection,
        ))
    return results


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


def _announcement_audio_targets(route_view: RouteView) -> list[tuple[StopRecord, str, str]]:
    key = get_trip_key(route_view)
    if key is None:
        return []
    stops = {stop.stop_id: stop for stop in route_view.stops}
    targets = []
    for suffix, prefix in (("W", "~"), ("G", "#")):
        sequence = next((seq for seq in route_view.sequences
                         if seq.record_kind == "announcement" and seq.stop_id.endswith(suffix)), None)
        if sequence is not None and sequence.stop_id in stops:
            stop = stops[sequence.stop_id]
            bound_names = tuple(dict.fromkeys(
                binding.runtime_name for binding in _ASSET_BINDINGS.get()
                if binding.selection == route_view.selection and binding.stop == stop
                and binding.source_name.startswith(prefix)
            ))
            for name in bound_names or _runtime_names(route_view, stop, prefix + key):
                targets.append((stop, name, naming.asset_stem(name)))
    return targets


def _planned_family(family):
    def decorate(runner):
        from functools import wraps

        @wraps(runner)
        def run(route_view, *args, **kwargs):
            if _PLANNED_JOBS.get() is None:
                return runner(route_view, *args, **kwargs)
            _collect_family(family, runner, route_view, args, kwargs)
            return []
        return run

    return decorate


@_planned_family("audio")
def _run_audio_family(
    route_view: RouteView,
    audio_root: Path,
    staging_dir: Path,
    progress_callback: Callable[[int, int], None] | None = None,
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
    
    targets = [target for target in _unique_asset_targets(route_view, include_controls=True)
               if target[1].startswith("_")]
    targets.extend(_announcement_audio_targets(route_view))
    for stop, runtime_name, output_stem in _progress_items(targets, progress_callback):
        target_path = runtime_asset_path("Sound", output_stem, staging_dir)
        try:
            audio_result = assemble_audio(
                cantonese_file=stop.audio_tc,
                english_file=stop.audio_en,
                mandarin_file=stop.audio_pth,
                audio_root=audio_root,
                target_path=target_path,
                is_blank=stop.stop_id.startswith("BLANK"),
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
                    output_paths=(target_path,),
                    warnings=(f"Audio assembly failed: {exc}",),
                )
            )
    
    return results


@_planned_family("led8")
def _run_led8_family(
    route_view: RouteView,
    fonts: FontAssets,
    templates: TemplateAssets,
    staging_dir: Path,
    progress_callback: Callable[[int, int], None] | None = None,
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
    
    targets = _unique_asset_targets(route_view, include_controls=True, include_blank=False)
    targets.extend(_announcement_led_targets(route_view))
    for stop, runtime_name, output_stem in _progress_items(targets, progress_callback):
        target_path = runtime_asset_path("mon", output_stem, staging_dir)
        try:
            
            lead, chi_text = _led_pages(stop.name_tc, six_word=False)
            led_results = generate_led8_item(
                stop_name=lead,
                chi_text=chi_text,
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
                    output_paths=(target_path,),
                    warnings=(f"LED8 generation failed: {exc}",),
                )
            )
    
    return results


@_planned_family("led6")
def _run_led6_family(
    route_view: RouteView,
    fonts: FontAssets,
    templates: TemplateAssets,
    staging_dir: Path,
    progress_callback: Callable[[int, int], None] | None = None,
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
    
    targets = _unique_asset_targets(route_view, include_controls=True, include_blank=False)
    targets.extend(_announcement_led_targets(route_view))
    for stop, runtime_name, output_stem in _progress_items(targets, progress_callback):
        target_path = runtime_asset_path("6mon", output_stem, staging_dir)
        try:
            
            lead, chi_text = _led_pages(stop.name_tc, six_word=True)
            led_results = generate_led6_item(
                stop_name=lead,
                chi_text=chi_text,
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
                    output_paths=(target_path,),
                    warnings=(f"LED6 generation failed: {exc}",),
                )
            )
    
    return results


@_planned_family("dpip_8word")
def _run_dpip_8word_family(
    route_view: RouteView,
    fonts: FontAssets,
    templates: TemplateAssets,
    staging_dir: Path,
    include_welcome: bool = True,
    progress_callback: Callable[[int, int], None] | None = None,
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
    if welcome and include_welcome:
        welcome_tc, welcome_en = welcome
        welcome_stem = _welcome_stem(route_view)
        welcome_path = runtime_asset_path("8_words_chi", welcome_stem, staging_dir)
        try:
            generated = generate_dpip_8word_item(
                stop_name=f"~{route_view.selection.route}W",
                eng_text=welcome_en,
                chi_text=welcome_tc.replace("~",""),
                output_stem=welcome_stem,
                target_path=welcome_path,
                fonts=fonts,
                templates=templates,
            )
            results.extend(
                GenerationItemResult("dpip_8word", f"{route_view.selection.route}:welcome", item.status,
                                     (item.output_path,), item.warnings)
                for item in generated
            )
        except Exception as exc:
            results.append(GenerationItemResult("dpip_8word", f"{route_view.selection.route}:welcome", "failed", (welcome_path,), (str(exc),)))
    
    for stop, runtime_name, output_stem in _progress_items(_unique_asset_targets(route_view, include_controls=True, include_blank=False), progress_callback):
        target_path = runtime_asset_path("8_words_chi", output_stem, staging_dir)
        try:
            dpip_result = generate_dpip_8word_item(
                stop_name=runtime_name,
                eng_text=stop.name_en,
                chi_text=stop.name_tc.replace("~",""),
                output_stem=output_stem,
                target_path=target_path,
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
                    item_key=f"{stop.stop_id}:{runtime_name}",
                    status=status,
                    output_paths=output_paths,
                    warnings=warnings,
                )
            )
        except Exception as exc:
            results.append(
                GenerationItemResult(
                    family="dpip_8word",
                    item_key=f"{stop.stop_id}:{runtime_name}",
                    status="failed",
                    output_paths=(target_path,),
                    warnings=(f"DPIP 8-word generation failed: {exc}",),
                )
            )
    
    return results


@_planned_family("dpip_3stop")
def _run_dpip_3stop_family(
    route_view: RouteView,
    fonts: FontAssets,
    templates: TemplateAssets,
    staging_dir: Path,
    progress_callback: Callable[[int, int], None] | None = None,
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
    page_idx = FIRST_STOP_PAGE
    last_page = 0
    for seq in _progress_items(_trip_sequences(route_view), progress_callback):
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
            last_page = 0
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
            
            last_page = page_idx if dpip_result.status != "failed" else 0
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
            last_page = 0
            results.append(
                GenerationItemResult(
                    family="dpip_3stop",
                    item_key=stop.stop_id,
                    status="failed",
                    output_paths=(target_dir / f"{page_idx:02d}.png",),
                    warnings=(f"DPIP 3-stop generation failed: {exc}",),
                )
            )
        
        page_idx += 1
    
    results.extend(_seed_trip_result("dpip_3stop", target_dir, templates, 2, last_page, 2))
    return results


@_planned_family("dpip_5stop")
def _run_dpip_5stop_family(
    route_view: RouteView,
    fonts: FontAssets,
    templates: TemplateAssets,
    staging_dir: Path,
    progress_callback: Callable[[int, int], None] | None = None,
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
    page_idx = FIRST_STOP_PAGE
    last_page = 0
    for seq in _progress_items(_trip_sequences(route_view), progress_callback):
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
            last_page = 0
            page_idx += 1
            continue
        
        # Target path: DPIP_data_Microsoft_JhengHei/LONG_5_stop/<DPIP_stop_name>/<page_idx:02d>.png
        target_path = runtime_asset_path("LONG_5_stop", dpip_stop_name, staging_dir, page_index=page_idx)
        try:
            dpip_result = generate_dpip_5stop_item(
                chi_text=stop.name_tc.replace("~",""),
                eng_text=stop.name_en,
                output_stem="",  # Not used in target_path mode
                target_path=target_path,
                fonts=fonts,
                templates=templates,
            )
            
            last_page = page_idx if dpip_result.status != "failed" else 0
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
            last_page = 0
            results.append(
                GenerationItemResult(
                    family="dpip_5stop",
                    item_key=stop.stop_id,
                    status="failed",
                    output_paths=(target_path,),
                    warnings=(f"DPIP 5-stop generation failed: {exc}",),
                )
            )
        
        page_idx += 1
    
    target_dir = runtime_asset_path("LONG_5_stop", dpip_stop_name, staging_dir, page_index=1).parent
    results.extend(_seed_trip_result("dpip_5stop", target_dir, templates, 1, last_page, 4, end_on_last=True))
    return results


@_planned_family("dpip_long_route")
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
    
    # Destination text comes from the terminal stop; TerminusRecord.destination is English only
    terminal = get_terminal_stop(route_view)
    destination_tc = terminal.name_tc if terminal else ""
    destination_en = terminal.name_en if terminal else ""
    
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


@_planned_family("dpip_long_color")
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
    
    Preserves the reference GenList layout and effective-stop occurrences.
    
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
    
    long_input = build_long_input(route_view)
    
    try:
        # Generate with DPIP_stop_name as output_stem
        # The generator will create pages with _2, _3 suffixes as needed
        # We need to construct the output directory path that matches runtime_asset_path structure
        base_path = runtime_asset_path("LONG_base_color", dpip_stop_name, staging_dir)
        output_dir = base_path.parent
        
        dpip_results = generate_dpip_long_color(
            dpip_input=long_input,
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


@_planned_family("dpip_long_dot")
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
    
    Preserves the reference GenList layout and effective-stop occurrences.
    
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
                family="dpip_long_dot",
                item_key=route_text,
                status="failed",
                output_paths=(),
                warnings=("Cannot determine DPIP_stop_name: no stop sequences or first stop unavailable",),
            )
        ]
    
    long_input = build_long_input(route_view)
    
    try:
        # Generate with DPIP_stop_name as output_stem
        base_path = runtime_asset_path("LONG_dot", dpip_stop_name, staging_dir)
        output_dir = base_path.parent
        
        dpip_results = generate_dpip_long_dot(
            dpip_input=long_input,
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


@_planned_family("dpip_long_stop_list")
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
    
    Preserves reference control, pass and dot rows, including page boundaries.
    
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
                family="dpip_long_stop_list",
                item_key=route_text,
                status="failed",
                output_paths=(),
                warnings=("Cannot determine DPIP_stop_name: no stop sequences or first stop unavailable",),
            )
        ]
    
    long_input = build_long_input(route_view)
    
    try:
        # Generate with DPIP_stop_name as output_stem
        # For LONG_stop_list, use the directory structure (no numbered pages in this version)
        base_path = runtime_asset_path("LONG_stop_list", dpip_stop_name, staging_dir)
        output_dir = base_path.parent
        
        dpip_results = generate_dpip_long_stop_list(
            dpip_input=long_input,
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



def _render_stop_asset(family, stop, runtime_name, stem, fonts, templates, audio_root, root):
    asset_family = {"audio": "Sound", "led8": "mon", "led6": "6mon", "dpip_8word": "8_words_chi"}[family]
    target = runtime_asset_path(asset_family, stem, root)
    if family == "audio":
        result = assemble_audio(cantonese_file=stop.audio_tc, english_file=stop.audio_en,
                                mandarin_file=stop.audio_pth, audio_root=audio_root, target_path=target,
                                is_blank=stop.stop_id.startswith("BLANK"))
        return [GenerationItemResult(family, f"{stop.stop_id}:{runtime_name}", result.status,
                                     (result.output_path,), result.warnings)]
    if family in ("led8", "led6"):
        lead, text = _led_pages(stop.name_tc, family == "led6")
        renderer = generate_led6_item if family == "led6" else generate_led8_item
        generated = renderer(stop_name=lead, chi_text=text, output_stem=stem,
                             target_path=target, fonts=fonts, templates=templates)
    else:
        generated = generate_dpip_8word_item(
            stop_name=runtime_name, eng_text=stop.name_en, chi_text=stop.name_tc.replace("~", ""),
            output_stem=stem, target_path=target, fonts=fonts, templates=templates,
        )
    return [GenerationItemResult(
        family, f"{stop.stop_id}:{runtime_name}",
        "complete" if all(item.status == "complete" for item in generated) else "partial",
        tuple(item.output_path for item in generated), tuple(w for item in generated for w in item.warnings),
    )]


def _collect_family(family, runner, route_view, args, kwargs):
    jobs = _PLANNED_JOBS.get()
    if family == "audio":
        audio_root, root = args[:2]
        fonts = templates = None
    else:
        fonts, templates, root = args[:3]
        audio_root = None
    if family in {"audio", "led8", "led6", "dpip_8word"}:
        targets = _unique_asset_targets(route_view, include_controls=True, include_blank=family == "audio")
        if family == "audio":
            targets = [target for target in targets if target[1].startswith("_")]
            targets.extend(_announcement_audio_targets(route_view))
        if family == "dpip_8word":
            targets.extend((stop, name, naming.asset_stem(name))
                           for stop, name in _welcome_targets(route_view, kwargs.get("include_welcome", True)))
        if family in {"led8", "led6"}:
            targets.extend(_announcement_led_targets(route_view))
        for stop, name, stem in targets:
            asset_family = {"audio": "Sound", "led8": "mon", "led6": "6mon", "dpip_8word": "8_words_chi"}[family]
            base = runtime_asset_path(asset_family, stem, root)
            render_stop = stop
            if family == "audio":
                # Resolved HOF aliases use the canonical recording as well as its name.
                source = next((binding.audio_source for binding in _ASSET_BINDINGS.get()
                               if binding.runtime_name == name and binding.audio_source is not None), stop)
                render_stop = replace(stop, audio_tc=source.audio_tc, audio_en=source.audio_en, audio_pth=source.audio_pth)
                inputs = (render_stop.audio_tc, render_stop.audio_en, render_stop.audio_pth,
                          render_stop.stop_id.startswith("BLANK"))
                pages = [1]
            elif family in {"led8", "led6"}:
                lead, text = _led_pages(stop.name_tc, family == "led6")
                inputs = (stop.name_tc, stop.name_en)
                pages = led_written_pages(lead, text, family == "led6")
            else:
                inputs = (stop.name_tc, stop.name_en, name.upper().startswith("_DINGDONG"), name.startswith("~"))
                pages = range(1, len(dpip_8word_pages(name, stop.name_tc.replace("~", ""))) + 1)
            jobs.add(AssetJob(family, f"{stop.stop_id}:{name}", inputs,
                              tuple(_page_path(base, page) for page in pages), route_view.selection,
                              partial(_render_stop_asset, family, render_stop, name, stem, fonts, templates, audio_root, root)))
    else:
        paths = [path for _, _, path in _expected_assets(route_view, frozenset({family}), root, True)]
        if family in {"dpip_3stop", "dpip_5stop"}:
            key = get_dpip_stop_name(route_view)
            if key and _numbered_trip_stops(route_view):
                asset_family = "3_stop_mon" if family == "dpip_3stop" else "LONG_5_stop"
                last = FIRST_STOP_PAGE + len(_trip_sequences(route_view)) - 1
                indices = ([0, 1] + list(range(last + 1, last + 3))) if family == "dpip_3stop" else ([0] + list(range(last + 1, last + 5)))
                paths.extend(runtime_asset_path(asset_family, key, root, page_index=page) for page in indices)
        inputs = _trip_asset_inputs(route_view)
        jobs.add(AssetJob(family, route_view.selection.route, inputs, tuple(paths), route_view.selection,
                          partial(runner, route_view, *args, **{key: value for key, value in kwargs.items() if key != "progress_callback"})))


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
            reviewed_hof_values=dict(options.reviewed_hof_values) if hasattr(options, 'reviewed_hof_values') else {},
            hof_route=_variant_output_routes((route_view,))[(route_text, route_type)],
        )
        _ensure_safe_trip_codes(hof_result.hof)
        
        _ASSET_BINDINGS.set(_ASSET_BINDINGS.get() + tuple(getattr(hof_result, "asset_bindings", ())))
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


def _progress_items(items, progress_callback):
    for current, item in enumerate(items, 1):
        yield item
        if progress_callback is not None:
            progress_callback(current, len(items))


def _generation_progress(finalization_steps: int, callback: Callable[[int, int, str], None] | None):
    completed = 0
    total = 0
    if callback is not None:
        callback(0, 0, "Preparing generation...")

    def advance(message: str) -> None:
        nonlocal completed
        if total:
            completed += 1
        elif message.startswith("Processed "):
            message = "Planned " + message[len("Processed "):]
        if callback is not None:
            callback(completed, total, message)

    def item_progress(current: int, count: int) -> None:
        nonlocal completed, total
        completed = current
        total = count + finalization_steps
        if callback is not None:
            callback(completed, total, f"Generating assets: {current}/{count} jobs completed")

    return advance, item_progress


def run_generation(
    route_view: RouteView,
    fare_dataset: FareDataset,
    options: GenerationOptions,
    workbook_metadata: dict,
    route_fare_list: RouteFareList | None = None,
    progress_callback: Callable[[int, int, str], None] | None = None,
) -> GenerationReport:
    """Orchestrate generation families and publish manifest.
    
    Runs independent family jobs in isolation, stages files, publishes valid items
    to stable subfolders, and writes atomic manifest with comprehensive metadata.
    
    Args:
        route_view: Route view with stops, sequences, termini
        fare_dataset: Fare dataset with routes and section fares
        options: Generation options with families, paths, display system
        workbook_metadata: Workbook metadata (id, sha256, cache_status)
        progress_callback: Optional completed-step, total-step, and status callback
        
    Returns:
        GenerationReport with run ID, items, and manifest path
        
    Raises:
        GenerationError: If generation setup fails
    """
    if options.human_review is not None:
        route_view = apply_reviews((route_view,), options.human_review,
            workbook_metadata.get("sha256", ""), fare_dataset, route_fare_list)[0]
    advance, item_progress = _generation_progress(3, progress_callback)
    run_id = str(uuid.uuid4())
    
    # Create staging directory
    staging_dir = options.project_root / f".staging_{run_id}"
    staging_dir.mkdir(parents=True, exist_ok=True)
    
    binding_token = _ASSET_BINDINGS.set(())
    jobs = AssetJobs()
    job_token = _PLANNED_JOBS.set(jobs)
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
        font_families = texture_families.copy()
        texture_families.update({"dpip_long_color", "dpip_long_dot"})
        
        if options.families & texture_families:
            try:
                if options.families & font_families:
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
        
        advance("Asset preflight complete")

        # Run families
        all_results = list(preflight_results)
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
        if "hof" in options.families:
            advance("Processed hof")

        if options.families & {"audio", "led8", "led6", "dpip_8word"}:
            all_results.extend(_stem_conflicts(route_view))
        
        # Audio family
        if "audio" in options.families:
            try:
                audio_results = _run_audio_family(route_view, options.audio_root, staging_dir, progress_callback=item_progress)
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
        if "audio" in options.families:
            advance("Processed audio")
        
        # LED8 family
        if "led8" in options.families and fonts and templates:
            try:
                led8_results = _run_led8_family(route_view, fonts, templates, staging_dir, progress_callback=item_progress)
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
        if "led8" in options.families:
            advance("Processed or skipped led8")
        
        # LED6 family
        if "led6" in options.families and fonts and templates:
            try:
                led6_results = _run_led6_family(route_view, fonts, templates, staging_dir, progress_callback=item_progress)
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
        if "led6" in options.families:
            advance("Processed or skipped led6")
        
        # DPIP 8-word family
        if "dpip_8word" in options.families and fonts and templates:
            try:
                dpip_8word_results = _run_dpip_8word_family(route_view, fonts, templates, staging_dir, progress_callback=item_progress)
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
        if "dpip_8word" in options.families:
            advance("Processed or skipped dpip_8word")
        
        # DPIP 3-stop family
        if "dpip_3stop" in options.families and fonts and templates:
            try:
                dpip_3stop_results = _run_dpip_3stop_family(route_view, fonts, templates, staging_dir, progress_callback=item_progress)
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
        if "dpip_3stop" in options.families:
            advance("Processed or skipped dpip_3stop")
        
        # DPIP 5-stop family
        if "dpip_5stop" in options.families and fonts and templates:
            try:
                dpip_5stop_results = _run_dpip_5stop_family(route_view, fonts, templates, staging_dir, progress_callback=item_progress)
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
        if "dpip_5stop" in options.families:
            advance("Processed or skipped dpip_5stop")
        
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
        if "dpip_long_route" in options.families:
            advance("Processed or skipped dpip_long_route")
        
        # DPIP long-color family
        if "dpip_long_color" in options.families and templates:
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
        if "dpip_long_color" in options.families:
            advance("Processed or skipped dpip_long_color")
        
        # DPIP long-dot family
        if "dpip_long_dot" in options.families and templates:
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
        if "dpip_long_dot" in options.families:
            advance("Processed or skipped dpip_long_dot")
        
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
        if "dpip_long_stop_list" in options.families:
            advance("Processed or skipped dpip_long_stop_list")
        
        _PLANNED_JOBS.set(None)
        all_results.extend(jobs.run(item_progress))

        # Asset completeness (I2). Report-only BY OPERATOR DECISION: a missing file becomes a
        # failed item but never blocks or rolls back the HOF, which still publishes. Do not add a gate.
        all_results.extend(check_asset_completeness(
            route_view, options.families, staging_dir, options.project_root,
            assets_ok=bool(templates), reported=all_results,
        ))

        advance("Asset completeness check complete")

        # Publish valid items to stable folders and get updated paths
        published_results = _publish_valid_items(staging_dir, options.project_root, all_results)
        
        advance("Generated files published")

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
            route_fare_list=route_fare_list,
        )
        
        advance("Generation complete: manifest written")

        return GenerationReport(
            run_id=run_id,
            selections=(route_view.selection,),
            items=tuple(published_results),
            manifest_path=manifest_path,
        )
    
    finally:
        _PLANNED_JOBS.reset(job_token)
        _ASSET_BINDINGS.reset(binding_token)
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
    progress_callback: Callable[[int, int, str], None] | None = None,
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
        progress_callback: Optional completed-step, total-step, and status callback
        
    Returns:
        GenerationReport with run ID, selections, items, and manifest path
        
    Raises:
        GenerationError: If generation setup fails
    """
    if not route_views:
        raise GenerationError("No route views provided")
    if options.human_review is not None:
        route_views = apply_reviews(route_views, options.human_review,
            workbook_metadata.get("sha256", ""), fare_dataset, route_fare_list)
    route_views = _disambiguated_views(route_views)
    
    advance, item_progress = _generation_progress(
        len(route_views) + 3, progress_callback,
    )
    run_id = str(uuid.uuid4())
    
    # Create staging directory
    staging_dir = options.project_root / f".staging_{run_id}"
    staging_dir.mkdir(parents=True, exist_ok=True)
    
    binding_token = _ASSET_BINDINGS.set(())
    jobs = AssetJobs()
    job_token = _PLANNED_JOBS.set(jobs)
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
        font_families = texture_families.copy()
        texture_families.update({"dpip_long_color", "dpip_long_dot"})
        
        all_results = []
        
        if options.families & texture_families:
            try:
                if options.families & font_families:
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
        
        advance("Asset preflight complete")

        # Process each route view
        accumulated_hof = None  # For project-level HOF accumulation
        hof_warnings = []
        hof_unresolved = []
        
        hof_processed_views: set[int] = set()

        trip_families = {
            "dpip_8word", "dpip_3stop", "dpip_5stop", "dpip_long_route",
            "dpip_long_color", "dpip_long_dot", "dpip_long_stop_list",
        }
        trip_blocked = _trip_key_conflicts(route_views) if options.families & trip_families else {}
        all_results.extend(trip_blocked.values())

        def tag(start: int, selection) -> None:
            for index in range(start, len(all_results)):
                if all_results[index].selection is None:
                    all_results[index] = replace(all_results[index], selection=selection)

        hof_routes = _variant_output_routes(route_views)

        variant_order = {variant: index for index, variant in enumerate(
            dict.fromkeys(view.selection.route_type for view in route_views)
        )}
        for route_view in sorted(route_views, key=lambda view: variant_order[view.selection.route_type]):
            route_prefix = f"{route_view.selection.route}_{route_view.selection.bound}_{route_view.selection.route_type}"
            # HOF family - accumulate into project-level HOF
            # For paired routes, process only once (on the first route of the pair)
            if "hof" in options.families and id(route_view) not in hof_processed_views:
                try:
                    opposite_view = _unique_opposite_view(route_view, route_views)
                    if opposite_view is not None:
                        hof_processed_views.add(id(opposite_view))

                    # Collect all termini from both directions for paired routes
                    all_termini = route_view.termini
                    if opposite_view is not None:
                        all_termini = route_view.termini + opposite_view.termini

                    scope = _reviewed_scope(route_view, opposite_view)
                    reviewed = {k: v for k, v in options.reviewed_hof_values.items() if k != "full_fare"}
                    if f"full_fare@{scope}" in reviewed:
                        reviewed["full_fare"] = reviewed[f"full_fare@{scope}"]

                    hof_result = build_hof_from_route(
                        route_view=route_view,
                        fare_dataset=fare_dataset,
                        route_fare_list=route_fare_list,
                        termini=all_termini,  # Pass all termini for paired routes
                        display_system=options.display_system,
                        audio_root=options.audio_root,
                        hof=accumulated_hof,  # Pass accumulated HOF
                        name="Project HOF" if accumulated_hof is None else None,
                        reviewed_hof_values=reviewed,
                        opposite_view=opposite_view,
                        hof_route=hof_routes[(route_view.selection.route, route_view.selection.route_type)],
                    )

                    hof_processed_views.add(id(route_view))

                    # Store accumulated HOF for next route
                    accumulated_hof = hof_result.hof
                    _ASSET_BINDINGS.set(_ASSET_BINDINGS.get() + tuple(getattr(hof_result, "asset_bindings", ())))

                    # Collect warnings and unresolved fields
                    hof_warnings.extend(hof_result.warnings)
                    hof_unresolved.extend(
                        replace(u, field_name=f"full_fare@{scope}") if u.field_name == "full_fare" else u
                        for u in hof_result.unresolved
                    )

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

            if "hof" in options.families:
                advance(f"Processed hof for {route_prefix}")


        for route_view in sorted(route_views, key=lambda view: variant_order[view.selection.route_type]):
            view_start = len(all_results)
            route_prefix = f"{route_view.selection.route}_{route_view.selection.bound}_{route_view.selection.route_type}"
            trip_ok = id(route_view) not in trip_blocked
            if options.families & {"audio", "led8", "led6", "dpip_8word"}:
                all_results.extend(_stem_conflicts(route_view))
            
            # Audio family
            if "audio" in options.families:
                try:
                    audio_results = _run_audio_family(route_view, options.audio_root, staging_dir, progress_callback=item_progress)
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
            
            if "audio" in options.families:
                advance(f"Processed audio for {route_prefix}")

            # LED families (only if assets validated)
            if fonts and templates:
                if "led8" in options.families:
                    try:
                        led8_results = _run_led8_family(route_view, fonts, templates, staging_dir, progress_callback=item_progress)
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
                
                if "led8" in options.families:
                    advance(f"Processed led8 for {route_prefix}")

                if "led6" in options.families:
                    try:
                        led6_results = _run_led6_family(route_view, fonts, templates, staging_dir, progress_callback=item_progress)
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
                
                if "led6" in options.families:
                    advance(f"Processed led6 for {route_prefix}")

                # DPIP families
                if "dpip_8word" in options.families:
                    try:
                        dpip_8word_results = _run_dpip_8word_family(route_view, fonts, templates, staging_dir, include_welcome=trip_ok, progress_callback=item_progress)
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
                
                if "dpip_8word" in options.families:
                    advance(f"Processed dpip_8word for {route_prefix}")

                if "dpip_3stop" in options.families and trip_ok:
                    try:
                        dpip_3stop_results = _run_dpip_3stop_family(route_view, fonts, templates, staging_dir, progress_callback=item_progress)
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
                
                if "dpip_3stop" in options.families:
                    advance(f"Processed dpip_3stop for {route_prefix}")

                if "dpip_5stop" in options.families and trip_ok:
                    try:
                        dpip_5stop_results = _run_dpip_5stop_family(route_view, fonts, templates, staging_dir, progress_callback=item_progress)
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
                
                if "dpip_5stop" in options.families:
                    advance(f"Processed dpip_5stop for {route_prefix}")

                if "dpip_long_route" in options.families and trip_ok:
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
                
                if "dpip_long_route" in options.families:
                    advance(f"Processed dpip_long_route for {route_prefix}")

                if "dpip_long_stop_list" in options.families and trip_ok:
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
            
            if "dpip_long_stop_list" in options.families:
                advance(f"Processed dpip_long_stop_list for {route_prefix}")

            if not (fonts and templates):
                for family in ("led8", "led6", "dpip_8word", "dpip_3stop", "dpip_5stop", "dpip_long_route"):
                    if family in options.families:
                        advance(f"Skipped {family} for {route_prefix}: assets unavailable")

            # DPIP long families
            if "dpip_long_color" in options.families and trip_ok and templates:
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
            
            if "dpip_long_color" in options.families:
                advance(f"Processed dpip_long_color for {route_prefix}")

            if "dpip_long_dot" in options.families and trip_ok and templates:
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
            
            if "dpip_long_dot" in options.families:
                advance(f"Processed dpip_long_dot for {route_prefix}")

            tag(view_start, route_view.selection)

        _PLANNED_JOBS.set(None)
        all_results.extend(jobs.run(item_progress))
        for route_view in route_views:
            route_prefix = f"{route_view.selection.route}_{route_view.selection.bound}_{route_view.selection.route_type}"
            trip_ok = id(route_view) not in trip_blocked
            # Asset completeness (I2). Report-only BY OPERATOR DECISION: a missing file becomes a
            # failed item but never blocks or rolls back the HOF, which still publishes. Do not add a gate.
            all_results.extend(check_asset_completeness(
                route_view, options.families, staging_dir, options.project_root,
                assets_ok=bool(templates), trip_ok=trip_ok, reported=[item for item in all_results if item.selection == route_view.selection],
            ))

            advance(f"Asset completeness check complete for {route_prefix}")


        # Export accumulated project-level HOF
        if "hof" in options.families and accumulated_hof is not None:
            try:
                output_dir = staging_dir / "hof"
                output_dir.mkdir(parents=True, exist_ok=True)
                
                output_stem = "project_hof"
                output_path_v1 = output_dir / f"{output_stem}_v1.hof"
                output_path_v2 = output_dir / f"{output_stem}_v2.hof"
                output_path_db = output_dir / f"{output_stem}.db"
                
                _ensure_safe_trip_codes(accumulated_hof)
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
        
        advance("Project HOF export processed")

        # Publish valid items and get updated paths
        published_results = _publish_valid_items(staging_dir, options.project_root, all_results)
        
        advance("Generated files published")

        # Write manifest
        manifest_path = options.project_root / "manifest.json"
        _write_manifest_multi(
            manifest_path=manifest_path,
            run_id=run_id,
            route_views=route_views,
            fare_dataset=fare_dataset,
            options=options,
            workbook_metadata=workbook_metadata,
            items=tuple(published_results),
            route_fare_list=route_fare_list,
            hof_routes=hof_routes,
        )
        
        advance("Generation complete: manifest written")

        return GenerationReport(
            run_id=run_id,
            selections=tuple(rv.selection for rv in route_views),
            items=tuple(published_results),
            manifest_path=manifest_path,
        )
    
    finally:
        _PLANNED_JOBS.reset(job_token)
        _ASSET_BINDINGS.reset(binding_token)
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
    import errno
    import os
    import shutil
    
    published_items = []
    published_files = {}
    
    for item in items:
        if item.status == "failed" and item.output_paths:
            # Failed items name the file they could not write; it is not in staging or the project.
            published_items.append(replace(item, output_paths=()))
            continue
        if item.status not in ("complete", "partial") or not item.output_paths:
            published_items.append(item)
            continue
        published_paths = []
        warnings = list(item.warnings)
        for output_path in item.output_paths:
            target_path = project_root / output_path.relative_to(staging_dir)
            if output_path in published_files:
                error = published_files[output_path]
                if error is None:
                    published_paths.append(target_path)
                else:
                    warnings.append(error)
                continue
            temp_target = target_path.with_name(f"{target_path.name}.{uuid.uuid4().hex}.tmp")
            try:
                target_path.parent.mkdir(parents=True, exist_ok=True)
                try:
                    os.replace(output_path, target_path)
                except OSError as exc:
                    if exc.errno != errno.EXDEV:
                        raise
                    # Staging normally shares the destination filesystem. Keep
                    # atomic publication if a caller supplies a different mount.
                    shutil.copy2(output_path, temp_target)
                    os.replace(temp_target, target_path)
                published_paths.append(target_path)
                published_files[output_path] = None
            except OSError as exc:
                temp_target.unlink(missing_ok=True)
                error = f"Not published: {target_path.name}: {exc}"
                warnings.append(error)
                published_files[output_path] = error
        if not published_paths:
            status = "failed"
        elif len(published_paths) < len(item.output_paths):
            status = "partial"
            warnings.append("Published file set is inconsistent: unpublished files may be stale from a previous run")
        else:
            status = item.status
        published_items.append(
            replace(item, status=status, output_paths=tuple(published_paths), warnings=tuple(warnings))
        )
    
    return published_items


def _reviewed_scope(route_view: RouteView, opposite_view: RouteView | None) -> str:
    """Route, type, and sorted bounds that key reviewed values to one HOF build."""
    selection = route_view.selection
    views = (route_view,) if opposite_view is None else (route_view, opposite_view)
    bounds = "_".join(sorted(v.selection.bound for v in views))
    return f"{selection.route}_{selection.route_type}_{bounds}"


def _fare_summary(
    route_view: RouteView,
    fare_dataset: FareDataset,
    route_fare_list: RouteFareList | None = None,
) -> tuple[str, list[dict], list[dict]]:
    """Full fare plus resolved and unresolved section fares for one route view.

    Prefers supplemental crawler feed (route_fare_list) as primary, falling back to FareDataset.
    """
    route_id = f"{route_view.selection.route}-{route_view.selection.bound}"
    full_fare = ""
    resolved_fares = []
    unresolved_fares = []

    served_stops = [seq for seq in route_view.sequences if seq.record_kind == "stop"]
    effective = route_view.fare_review
    if effective is not None and effective.applied:
        for boundary in route_view.section_boundaries:
            index = _boundary_index(route_view, boundary)
            key = stop_key(route_view, index) if index is not None else None
            if key in effective.omitted_terminal_occurrences:
                continue
            row = {"route_id": route_id, "section_seq": boundary.sequence,
                   "on_seq": served_stops[index - 1].sequence if index is not None and index > 0 else None,
                   "off_seq": served_stops[index].sequence if index is not None else None,
                   "stop_key": key}
            price = effective.occurrence_fares.get(key)
            if price is None:
                unresolved_fares.append({**row, "reason": "Effective reviewed boarding fare is unknown"})
            else:
                resolved_fares.append({**row, "day_code": 1, "price": price, "last_update_date": ""})
        return effective.full_fare if effective.full_fare is not None else "", resolved_fares, unresolved_fares

    # 1. Primary: crawler feed (RouteFareList)
    resolution = resolve_view_fares(route_fare_list, route_view) if route_fare_list is not None else None
    crawler_entry = resolution.entry if resolution else None

    if crawler_entry is not None and crawler_entry.fares:
        full_fare = str(crawler_entry.fares[0])
        for idx, seq in enumerate(route_view.sequences):
            if seq.record_kind == "section":
                section_seq = seq.sequence
                on_seq = None
                for prev_seq in reversed(route_view.sequences[:idx]):
                    if prev_seq.record_kind == "stop":
                        on_seq = prev_seq.sequence
                        break
                off_seq = None
                for next_seq in route_view.sequences[idx + 1:]:
                    if next_seq.record_kind == "stop":
                        off_seq = next_seq.sequence
                        break

                indices = resolution.stop_indices if resolution else None
                if indices is None:
                    unresolved_fares.append({
                        "route_id": route_id, "section_seq": section_seq,
                        "on_seq": on_seq, "off_seq": off_seq,
                        "reason": "Crawler stop mapping does not align with workbook; section fare requires review",
                    })
                    continue
                if on_seq is not None and off_seq is not None:
                    stop_idx = next((i for i, s in enumerate(served_stops) if s.sequence == off_seq), None)
                    fare_idx = indices[stop_idx] if stop_idx is not None else None
                    # The last feed stop has no boarding fare when fares has N-1 entries.
                    # A short-working's inherited marker here is not another fare section.
                    if (stop_idx == len(served_stops) - 1
                            and fare_idx == len(crawler_entry.stop_ids) - 1
                            and len(crawler_entry.fares) == len(crawler_entry.stop_ids) - 1):
                        continue
                    if fare_idx is not None and fare_idx < len(crawler_entry.fares):
                        resolved_fares.append({
                            "route_id": route_id,
                            "section_seq": section_seq,
                            "on_seq": on_seq,
                            "off_seq": off_seq,
                            "day_code": 1,
                            "price": str(crawler_entry.fares[fare_idx]),
                            "last_update_date": "",
                        })
                    else:
                        unresolved_fares.append({
                            "route_id": route_id,
                            "section_seq": section_seq,
                            "on_seq": on_seq,
                            "off_seq": off_seq,
                            "reason": "Stop index exceeds fare array in crawler data",
                        })
                else:
                    reason = (
                        "Section marker at terminus (no subsequent stop for off_seq)"
                        if off_seq is None
                        else "Section marker before first stop (no preceding stop for on_seq)"
                    )
                    unresolved_fares.append({
                        "route_id": route_id,
                        "section_seq": section_seq,
                        "on_seq": on_seq,
                        "off_seq": off_seq,
                        "reason": reason,
                    })
        return full_fare, resolved_fares, unresolved_fares

    # 2. Fallback: FareDataset (government data)
    route_fare_record = find_route_fare(
        fare_dataset, route_view.selection.route, route_view.selection.bound
    )
    if route_fare_record is not None:
        full_fare = route_fare_record.full_fare
    
    # Get resolved section fares
    resolved_fares = []
    unresolved_fares = []
    
    # Build served stop sequence map (sequence -> position)
    served_stop_sequences = []
    for seq in route_view.sequences:
        if seq.record_kind == "stop":
            served_stop_sequences.append(seq.sequence)
    
    # Process section markers
    for idx, seq in enumerate(route_view.sequences):
        if seq.record_kind == "section":
            section_seq = seq.sequence
            
            # Find on_seq (last served stop before section)
            on_seq = None
            for prev_seq in reversed(route_view.sequences[:idx]):
                if prev_seq.record_kind == "stop":
                    on_seq = prev_seq.sequence
                    break
            
            # Find off_seq (first served stop after section)
            off_seq = None
            for next_seq in route_view.sequences[idx + 1:]:
                if next_seq.record_kind == "stop":
                    off_seq = next_seq.sequence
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
    return full_fare, resolved_fares, unresolved_fares


def _write_manifest(
    manifest_path: Path,
    run_id: str,
    route_view: RouteView,
    fare_dataset: FareDataset,
    options: GenerationOptions,
    workbook_metadata: dict,
    items: tuple[GenerationItemResult, ...],
    route_fare_list: RouteFareList | None = None,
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
        route_fare_list: Optional crawler route fare list (primary fare source)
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
    
    full_fare, resolved_fares, unresolved_fares = _fare_summary(route_view, fare_dataset, route_fare_list)
    review_warnings = list(route_view.fare_review.warnings) if route_view.fare_review else []
    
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
        "hof_route": _variant_output_routes((route_view,))[(route_view.selection.route, route_view.selection.route_type)],
        "workbook_id": workbook_metadata.get("source_id", ""),
        "workbook_sha256": workbook_metadata.get("sha256", ""),
        "workbook_cache_status": workbook_metadata.get("cache_status", ""),
        "fare_source_url": fare_dataset.source_url,
        "fare_source_sha256": fare_dataset.source_sha256,
        "fare_cache_status": fare_dataset.cache_status,
        "full_fare": full_fare,
        "resolved_section_fares": resolved_fares,
        "unresolved_section_fares": unresolved_fares,
        **({"human_review": review_manifest(route_view)} if route_view.fare_review is not None else {}),
        "enabled_families": sorted(options.families),
        "display_system": options.display_system,
        "audio_root": str(options.audio_root),
        "asset_root": str(options.asset_root),
        "project_root": str(options.project_root),
        "reviewed_hof_values": dict(options.reviewed_hof_values),
        "input_asset_hashes": input_hashes,
        "output_items": output_items,
        "warnings": review_warnings,
    }
    if route_fare_list:
        manifest["route_fare_source_url"] = route_fare_list.source_url
    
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
    route_fare_list: RouteFareList | None = None,
    hof_routes: dict[tuple[str, str], str] | None = None,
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
        route_fare_list: Optional crawler route fare list (primary fare source)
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
    review_warnings = [warning for view in route_views if view.fare_review is not None
                       for warning in view.fare_review.warnings]
    for route_view in route_views:
        full_fare, resolved_fares, unresolved_fares = _fare_summary(route_view, fare_dataset, route_fare_list)
        
        routes_info.append(
            {
                "route": route_view.selection.route,
                "bound": route_view.selection.bound,
                "route_type": route_view.selection.route_type,
                "hof_route": (hof_routes or {}).get(
                    (route_view.selection.route, route_view.selection.route_type), route_view.selection.route,
                ),
                "full_fare": full_fare,
                "resolved_section_fares": resolved_fares,
                "unresolved_section_fares": unresolved_fares,
                **({"human_review": review_manifest(route_view)} if route_view.fare_review is not None else {}),
            }
        )
    
    # Convert items to dict
    output_items = []
    for item in sorted(items, key=lambda x: (x.family, x.item_key)):
        output_hashes = {}
        for output_path in item.output_paths:
            if output_path.exists():
                output_hashes[str(output_path.relative_to(options.project_root))] = _compute_file_hash(output_path)
        
        row = {
            "family": item.family,
            "item_key": item.item_key,
            "status": item.status,
            "output_paths": [str(p.relative_to(options.project_root)) for p in item.output_paths],
            "output_hashes": output_hashes,
            "warnings": list(item.warnings),
        }
        if item.selection is not None:
            row.update(
                route=item.selection.route, bound=item.selection.bound, route_type=item.selection.route_type
            )
        output_items.append(row)
    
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
        "warnings": review_warnings,
    }
    if route_fare_list:
        manifest["route_fare_source_url"] = route_fare_list.source_url
    
    # Write atomically
    temp_path = manifest_path.with_suffix(".tmp")
    with open(temp_path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2, ensure_ascii=False)
    
    temp_path.replace(manifest_path)
