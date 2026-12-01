"""HOF builder that creates Hanover/Gorba objects from canonical route data.

Builds HOF records through create_hof API, derives values from workbook/fares/terminus
data, and returns unresolved fields for UI collection instead of inventing values.
"""

from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Literal

from HOF import HOF_Hanover, create_hof
from .models import FareDataset, RouteFareList, RouteSelection, RouteView, StopRecord, TerminusRecord, generate_busstop_uuid
from .fare_data import bound_class as _bound_class, find_route_fare, find_route_fare_list_entry, find_view_fare_entry, resolve_view_fares, terminus_bound, terminus_owned_by
from .audio import AudioTiming, AudioValidationError, _resolve_audio_filename, _load_audio_segment, prefetch_audio
from . import naming
from .route_data import TerminusIdentityError, disambiguate_termini, terminal_stop
from .human_review import _boundary_index, stop_key

@dataclass(frozen=True)
class UnresolvedField:
    """A HOF field that cannot be safely derived and requires manual input."""

    field_name: str
    context: str  # e.g., "stop S001" or "route 101R"
    reason: str  # Why it's unresolved
    suggested_value: str = ""  # Optional hint for UI


@dataclass(frozen=True)
class HOFAssetBinding:
    """Source identity and final runtime name for one consuming route."""

    selection: RouteSelection
    stop: StopRecord
    source_name: str
    runtime_name: str
    audio_source: StopRecord | None = None


@dataclass(frozen=True)
class UnresolvedHOFResult:
    """HOF object with list of unresolved fields requiring manual input."""

    hof: HOF_Hanover
    unresolved: tuple[UnresolvedField, ...] = ()
    warnings: tuple[str, ...] = ()
    asset_bindings: tuple[HOFAssetBinding, ...] = ()


class HOFBuilderError(Exception):
    """Base exception for HOF builder operations."""


def _hof_display(text: str) -> str:
    """Use HOF's @ separator for scrolling display segments."""
    return naming.hof_display(text)


PHTH_NAME = "_PleaseHoldTheHandrail_HKBTS_KMB"


def _salt_scope(dir1_view: RouteView, dir2_view: RouteView | None) -> str:
    """Route, type, and actual bounds of the views being built."""
    selection = dir1_view.selection
    bounds = "_".join(v.selection.bound for v in (dir1_view, dir2_view) if v is not None)
    return f"{selection.route}_{selection.route_type}_{bounds}"


def _stop_salt(
    scope: str,
    stop_id: str,
    kind: Literal["autoskip", "ordinary"],
    dir1_seq: int | None,
    dir2_seq: int | None,
) -> str:
    """Salt shared by stopreporter creation and infosystem ID lookup."""
    seqs = "_".join("-" if seq is None else str(seq) for seq in (dir1_seq, dir2_seq))
    return f"{scope}_{stop_id}_{kind}_seq{seqs}"


def _validate_infosystem_references(
    hof: HOF_Hanover,
    lists: tuple[tuple[str, list[str], list[str]], ...],
) -> None:
    """Reject duplicate stopreporter IDs and infosystem entries that do not resolve."""
    names_by_id: dict[str, str] = {}
    for record in hof.stopreporter:
        if record.busstopID in names_by_id:
            raise HOFBuilderError(
                f"Duplicate stopreporter ID {record.busstopID} for {record.name!r} "
                f"(already used by {names_by_id[record.busstopID]!r})"
            )
        names_by_id[record.busstopID] = record.name
    for label, names, ids in lists:
        if len(names) != len(ids):
            raise HOFBuilderError(
                f"Infosystem {label} has {len(names)} names but {len(ids)} IDs"
            )
        for name, busstop_id in zip(names, ids):
            if names_by_id.get(busstop_id) != name:
                raise HOFBuilderError(
                    f"Infosystem {label} entry {name!r} with ID {busstop_id} "
                    "does not resolve to a matching stopreporter"
                )


def _get_audio_duration_seconds(audio_path: Path) -> int:
    """
    Get duration of audio file in seconds.

    Returns 0 if file not found or duration cannot be determined.
    Uses pydub if available, otherwise returns 0.
    """
    if not audio_path.exists():
        return 0

    try:
        from pydub import AudioSegment
        audio = AudioSegment.from_file(str(audio_path))
        return int(audio.duration_seconds)
    except (ImportError, Exception):
        return 0


def _find_fare_price(
    route_id: str,
    route_seq: int,
    on_seq: int,
    off_seq: int,
    fare_dataset: FareDataset | None,
    bound: str = ""
) -> float | None:
    """
    Find exact fare price from FareDataset for given route_seq and on/off sequence.

    Args:
        route_id: Route identifier
        route_seq: Route sequence (1 for Y/O/outbound, 2 for Z/I/inbound)
        on_seq: Boarding sequence position
        off_seq: Alighting sequence position
        fare_dataset: Fare dataset to search
        bound: Optional bound string for route selection (Issue #7)

    Returns None if no match found or fare_dataset not provided.
    """
    if fare_dataset is None:
        return None

    # Find route in fare dataset, passing bound for proper route_seq filtering (Issue #7)
    route_fare = find_route_fare(fare_dataset, route_id, bound)

    if route_fare is None:
        return None

    # Find section fare matching route_seq, on_seq and off_seq
    for section in route_fare.section_fares:
        if section.route_seq == route_seq and section.on_seq == on_seq and section.off_seq == off_seq:
            try:
                return float(section.price)
            except (ValueError, TypeError):
                return None

    return None


def _get_full_fare(
    route_id: str,
    fare_dataset: FareDataset | None,
    bound: str,
    route_fare_list: RouteFareList | None = None,
    view: RouteView | None = None,
) -> float | None:
    """An active review is authoritative, including an explicitly unknown fare."""
    if view is not None and view.fare_review is not None and view.fare_review.applied:
        value = view.fare_review.full_fare
        return float(value) if value is not None else None
    if _bound_class(bound) != "unknown" and fare_dataset is not None:
        route_fare = find_route_fare(fare_dataset, route_id, bound)
        if route_fare is not None:
            try:
                return float(route_fare.full_fare) if route_fare.full_fare else None
            except (ValueError, TypeError):
                pass

    if route_fare_list is not None:
        stop_ids = ()
        if view is not None:
            stop_ids = tuple(s.stop_id for s in view.sequences if s.record_kind == "stop")
        entry = (find_view_fare_entry(route_fare_list, view) if view is not None else
                 find_route_fare_list_entry(route_fare_list, route_id, bound, stop_ids=stop_ids))
        if entry is not None and entry.fares:
            try:
                return float(entry.fares[0])
            except (ValueError, TypeError):
                pass

    return None


def _get_reviewed_price(reviewed_hof_values: dict[str, str], field_name: str) -> float | None:
    """Parse a manually reviewed numeric HOF value when one was supplied."""
    raw_value = reviewed_hof_values.get(field_name)
    if raw_value is None:
        return None
    try:
        return float(raw_value)
    except (TypeError, ValueError):
        return None


def _supplemental_fares(
    view: RouteView,
    route_fare_list: RouteFareList | None,
) -> tuple[dict[tuple[str, int], float], str]:
    """Feed fares keyed by (stop_id, sequence), and the bound used for government lookups."""
    bound = view.selection.bound
    if view.fare_review is not None and view.fare_review.applied:
        return {key: float(value) if value is not None else -1.0
                for key, value in view.fare_review.boarding_fares.items()}, view.fare_review.bound
    if route_fare_list is None:
        return {}, bound
    stops = {stop.stop_id: stop for stop in view.stops}
    served = [seq for seq in view.sequences if seq.record_kind == "stop" and seq.stop_id in stops]
    if not served:
        return {}, bound
    resolution = resolve_view_fares(route_fare_list, view)
    if resolution is None:
        return {}, bound
    entry = resolution.entry
    if _bound_class(bound) == "unknown":
        bound = entry.bound
    indices = resolution.stop_indices
    if indices is None:
        return {}, bound
    fares: dict[tuple[str, int], float] = {}

    seq_0 = next((s for s in view.sequences if s.sequence == 0), None)
    if seq_0 and indices and indices[0] > 0 and len(entry.fares) > 0:
        try:
            fares[(seq_0.stop_id, seq_0.sequence)] = float(entry.fares[0])
            if seq_0.start:
                fares[(seq_0.start, seq_0.sequence)] = float(entry.fares[0])
        except (TypeError, ValueError):
            pass

    for seq, fare_idx in zip((s for s in view.sequences if s.record_kind == "stop"), indices):
        if fare_idx < len(entry.fares):
            try:
                fares[(seq.stop_id, seq.sequence)] = float(entry.fares[fare_idx])
            except (TypeError, ValueError):
                continue
    return fares, bound if _bound_class(bound) != "unknown" else entry.bound


def _last_served_sequence(view: RouteView) -> int:
    return max((seq.sequence for seq in view.sequences if seq.record_kind == "stop"), default=1)


def _own_direction_fare(
    route_id: str,
    stop_id: str,
    sequence: int | None,
    view: RouteView,
    fare_bound: str,
    supplemental: dict[tuple[str, int], float],
    fare_dataset: FareDataset | None,
) -> float:
    if sequence is None:
        return -1.0
    if (stop_id, sequence) in supplemental:
        return supplemental[(stop_id, sequence)]
    if view.fare_review is not None and view.fare_review.applied:
        return -1.0
    route_seq = {"outbound": 1, "inbound": 2}.get(_bound_class(fare_bound))
    if route_seq is None:
        return -1.0
    price = _find_fare_price(
        route_id, route_seq, sequence, _last_served_sequence(view), fare_dataset, fare_bound
    )
    return -1.0 if price is None else price


def _resolve_fares_for_stop_occurrence(
    route_id: str,
    stop_id: str,
    dir1_seq: int | None,
    dir2_seq: int | None,
    dir1_view: RouteView,
    dir2_view: RouteView | None,
    fare_dataset: FareDataset | None,
    supplemental_fares_dir1: dict[tuple[str, int], float],
    supplemental_fares_dir2: dict[tuple[str, int], float],
    dir1_fare_bound: str,
    dir2_fare_bound: str,
) -> tuple[float, float]:
    """Return (outbound_fare, inbound_fare) for one stop occurrence, -1.0 when unknown."""
    dir1_fare = _own_direction_fare(
        route_id, stop_id, dir1_seq, dir1_view, dir1_fare_bound, supplemental_fares_dir1, fare_dataset
    )
    if dir2_view is not None:
        dir2_fare = _own_direction_fare(
            route_id, stop_id, dir2_seq, dir2_view, dir2_fare_bound, supplemental_fares_dir2, fare_dataset
        )
        return dir1_fare, dir2_fare

    return (-1.0, dir1_fare) if _bound_class(dir1_fare_bound) == "inbound" else (dir1_fare, -1.0)


def _ddu_section_fares(
    view: RouteView,
    fare_bound: str,
    supplemental: dict[tuple[str, int], float],
    fare_dataset: FareDataset | None,
    route_fare_list: RouteFareList | None,
) -> tuple[dict[tuple[str, int], float], int]:
    """DDU scans dollar-prefixed fares, including its full-fare header as section 1."""
    previous = _get_full_fare(view.selection.route, fare_dataset, fare_bound, route_fare_list, view)
    changes = {}
    known = previous is not None
    for seq in view.sequences:
        if seq.record_kind != "stop":
            continue
        price = _own_direction_fare(
            view.selection.route, seq.stop_id, seq.sequence, view,
            fare_bound, supplemental, fare_dataset,
        )
        if price == -1.0:
            continue
        known = True
        if price != previous:
            changes[(seq.stop_id, seq.sequence)] = price
        previous = price
    return changes, 1 + len(changes) if known else len(view.section_boundaries)


def _audio_seconds(
    stop: StopRecord,
    audio_root: Path | None,
    unresolved: list[UnresolvedField],
    audio_timings: dict[str, AudioTiming] | None = None,
) -> tuple[int, int, int]:
    """Match exported WAV slots, preserving zero for unavailable languages."""
    from math import ceil
    from .audio import _padded_language_duration_ms

    durations = [0.0, 0.0, 0.0]
    available = [False, False, False]
    if not audio_root:
        return (0, 0, 0)
    for index, (filename, field_name) in enumerate(zip(
        (stop.audio_tc, stop.audio_en, stop.audio_pth),
        ("ChiSeconds", "EngSeconds", "ManSeconds"),
    )):
        if not filename:
            continue
        try:
            timing = audio_timings.get(filename.strip()) if audio_timings is not None else None
            if isinstance(timing, AudioValidationError):
                raise timing
            if timing is None:
                segment, duration = _load_audio_segment(_resolve_audio_filename(filename, audio_root))
                found = segment is not None
            else:
                found, duration = timing
        except AudioValidationError as exc:
            reason = str(exc)
        else:
            if found:
                durations[index] = duration
                available[index] = True
                continue
            reason = f"Audio file not found: {filename}"
        unresolved.append(UnresolvedField(
            field_name=field_name,
            context=f"stop {stop.stop_id} ({stop.name_en})",
            reason=reason,
            suggested_value="0"
        ))

    slots_ms = [
        1000 + _padded_language_duration_ms(durations[0]),
        (1000 if available[1] else 0) + _padded_language_duration_ms(durations[1]),
        (1000 if available[2] else 0) + ceil(durations[2] * 1000),
    ]
    seconds = [0, 0, 0]
    pending_ms = 0
    last_available = None
    for index, slot_ms in enumerate(slots_ms):
        pending_ms += slot_ms
        if available[index]:
            seconds[index] = ceil(pending_ms / 1000)
            pending_ms = 0
            last_available = index
    if last_available is not None:
        seconds[last_available] += ceil(pending_ms / 1000)
    return tuple(seconds)


def _reviewed_runtime_view(view: RouteView) -> RouteView:
    """Project exact occurrences onto private legacy-loop keys without changing inputs."""
    effective = view.fare_review
    if effective is None or not effective.applied:
        return view
    served = [seq for seq in view.sequences if seq.record_kind == "stop"]
    pairs = [(seq.stop_id, seq.sequence) for seq in served]
    token = min((seq.sequence for seq in view.sequences), default=0) - 1
    token = min(token, -1)
    sequences, ordinary, boarding = [], [], dict(effective.boarding_fares)
    for seq in view.sequences:
        if seq.record_kind == "stop":
            key = stop_key(view, len(ordinary))
            if pairs.count((seq.stop_id, seq.sequence)) > 1:
                seq = replace(seq, sequence=token)
                token -= 1
            if key in effective.occurrence_fares:
                boarding[(seq.stop_id, seq.sequence)] = effective.occurrence_fares[key]
            ordinary.append(seq)
        sequences.append(seq)
    boundaries = []
    for boundary in view.section_boundaries:
        index = _boundary_index(view, boundary)
        boundaries.append(replace(boundary, next_stop_seq=ordinary[index].sequence)
                          if index is not None else boundary)
    return replace(view, sequences=tuple(sequences), section_boundaries=tuple(boundaries),
                   fare_review=replace(effective, boarding_fares=boarding))


def build_hof_from_route(
    route_view: RouteView,
    opposite_view: RouteView | None = None,
    fare_dataset: FareDataset | None = None,
    termini: tuple[TerminusRecord, ...] = (),
    audio_root: Path | None = None,
    display_system: Literal["Hanover", "Gorba"] = "Hanover",
    name: str | None = None,
    servicetrip: str = "Not In Service",
    hof: HOF_Hanover | None = None,
    reviewed_hof_values: dict[str, str] | None = None,
    route_fare_list: RouteFareList | None = None,
    hof_route: str | None = None,
) -> UnresolvedHOFResult:
    """
    Build HOF object from canonical route data without inventing required values.

    Creates Hanover or Gorba HOF through create_hof, populates DDU, stopreporter,
    terminus, and infosystem records from route data, derives audio durations
    and fares where available, and returns unresolved fields for UI collection.

    Args:
        route_view: Route selection with stops and sequences
        opposite_view: Optional opposite direction view for bidirectional routes
        fare_dataset: Optional fare data for price derivation
        termini: Tuple of terminus records for this route
        audio_root: Root directory for audio file duration lookup
        display_system: "Hanover" or "Gorba"
        name: HOF name (defaults to route string)
        servicetrip: Service trip text
        hof: Optional existing HOF to append to (for project-level accumulation)
        reviewed_hof_values: Optional manual overrides for HOF field values
        route_fare_list: Optional supplemental directional route fare data
        hof_route: Unique DDU/infosystem lookup identifier for a project service variant

    Returns:
        UnresolvedHOFResult with HOF object and list of unresolved fields

    Raises:
        HOFBuilderError: If route data is invalid
    """
    unresolved: list[UnresolvedField] = []
    warnings: list[str] = []
    reviewed_hof_values = reviewed_hof_values or {}
    for view in (route_view, opposite_view):
        effective = view.fare_review if view is not None else None
        if effective is None:
            continue
        warnings.extend(effective.warnings)
        if effective.applied:
            unknown = {key for key, value in effective.occurrence_fares.items() if value is None}
            for boundary in view.section_boundaries:
                index = _boundary_index(view, boundary)
                key = stop_key(view, index) if index is not None else None
                if key not in effective.omitted_terminal_occurrences and effective.occurrence_fares.get(key) is None:
                    unknown.add(key or f"section {boundary.sect_id}")
            for key in sorted(unknown):
                unresolved.append(UnresolvedField("section_fare", f"{view.selection} {key}",
                                                  "Effective reviewed boarding fare is unknown"))
    route_view = _reviewed_runtime_view(route_view)
    opposite_view = _reviewed_runtime_view(opposite_view) if opposite_view is not None else None

    # Directional slot normalization (Gap 1)
    # When opposite_view is provided, classify bounds and assign to normalized directions:
    # - Outbound bounds (Y/O/1) → direction 1
    # - Inbound bounds (Z/I/2) → direction 2
    # - Unknown bounds use deterministic lexicographic ordering

    dir1_view: RouteView | None = None
    dir2_view: RouteView | None = None

    if opposite_view is not None:
        route_sel, opposite_sel = route_view.selection, opposite_view.selection
        if (
            (route_sel.route, route_sel.route_type) != (opposite_sel.route, opposite_sel.route_type)
            or route_sel.bound == opposite_sel.bound
        ):
            raise HOFBuilderError(
                f"Cannot pair {route_sel.route}-{route_sel.bound} ({route_sel.route_type}) with "
                f"opposite view {opposite_sel.route}-{opposite_sel.bound} ({opposite_sel.route_type}): "
                "route and type must match and bounds must differ"
            )
        route_class, route_key = _bound_class(route_view.selection.bound), route_view.selection.bound
        opposite_class, opposite_key = _bound_class(opposite_view.selection.bound), opposite_view.selection.bound

        # Assign to directions based on classification
        if route_class == "outbound" and opposite_class == "inbound":
            dir1_view = route_view
            dir2_view = opposite_view
        elif route_class == "inbound" and opposite_class == "outbound":
            dir1_view = opposite_view
            dir2_view = route_view
        elif route_class == "outbound" and opposite_class == "outbound":
            # Both outbound: deterministic ordering by bound string
            if route_key < opposite_key:
                dir1_view = route_view
                dir2_view = opposite_view
            else:
                dir1_view = opposite_view
                dir2_view = route_view
        elif route_class == "inbound" and opposite_class == "inbound":
            # Both inbound: deterministic ordering by bound string
            if route_key < opposite_key:
                dir1_view = route_view
                dir2_view = opposite_view
            else:
                dir1_view = opposite_view
                dir2_view = route_view
        else:
            # Mixed unknown: deterministic ordering by bound string
            if route_key < opposite_key:
                dir1_view = route_view
                dir2_view = opposite_view
            else:
                dir1_view = opposite_view
                dir2_view = route_view
    else:
        # Single direction: use route_view for both (legacy behavior)
        dir1_view = route_view
        dir2_view = None

    try:
        termini = disambiguate_termini(termini)
    except TerminusIdentityError as exc:
        raise HOFBuilderError(str(exc)) from exc

    salt_scope = _salt_scope(dir1_view, dir2_view)

    # Create or reuse HOF object
    if hof is None:
        route_str = f"{route_view.selection.route}-{route_view.selection.bound}"
        hof_name = name if name is not None else route_str
        hof = create_hof(hof_type=display_system, name=hof_name, servicetrip=servicetrip)
    termini_mark = len(hof.termini)
    stopreporter_mark = len(hof.stopreporter)
    pending_bindings = []
    ddu_mark = len(hof.ddu)
    infosystem_mark = len(hof.infosystem)

    try:
        # Build stop_id to StopRecord lookup for both views
        stop_lookup = {stop.stop_id: stop for stop in route_view.stops + route_view.control_stops}
        if opposite_view is not None:
            stop_lookup.update({stop.stop_id: stop for stop in opposite_view.stops + opposite_view.control_stops})

        supplemental_fares_dir1, dir1_fare_bound = _supplemental_fares(dir1_view, route_fare_list)
        supplemental_fares_dir2, dir2_fare_bound = (
            _supplemental_fares(dir2_view, route_fare_list) if dir2_view is not None else ({}, "")
        )

        output_bound = dir1_fare_bound
        if dir1_view.fare_review is not None and dir1_view.fare_review.applied:
            output_bound = next((bound for bound in (
                dir1_view.selection.bound, dir1_view.fare_review.automatic_bound,
                dir1_view.fare_review.bound,
            ) if _bound_class(bound) != "unknown"), dir1_fare_bound)
        ddu_fares_dir1, ddu_count_dir1 = _ddu_section_fares(
            dir1_view, dir1_fare_bound, supplemental_fares_dir1, fare_dataset, route_fare_list,
        )
        ddu_fares_dir2, ddu_count_dir2 = (
            _ddu_section_fares(dir2_view, dir2_fare_bound, supplemental_fares_dir2, fare_dataset, route_fare_list)
            if dir2_view is not None else ({}, 0)
        )

        # Add terminus records
        for terminus_rec in termini:
            # Gorba direction comes from the terminus bound (below); Hanover has none
            direction = None
            if display_system == "Gorba":
                # For Gorba, the direction follows the terminus bound
                direction = {"outbound": 1, "inbound": 2}.get(_bound_class(terminus_bound(terminus_rec)))

            # Add terminus through public API
            if display_system == "Gorba":
                hof.add_terminus(
                    allexit=False,
                    eric=terminus_rec.route,
                    destination=terminus_rec.destination,
                    busfull=terminus_rec.busfull,
                    flip=list(terminus_rec.flip_pages),
                    RTID=terminus_rec.code,
                    direction=direction
                )
            else:
                hof.add_terminus(
                    allexit=False,
                    eric=terminus_rec.route,
                    destination=terminus_rec.destination,
                    busfull=terminus_rec.busfull,
                    flip=list(terminus_rec.flip_pages),
                    RTID=terminus_rec.code
                )

            # Track unresolved flip pages if empty
            if not terminus_rec.flip_pages:
                unresolved.append(UnresolvedField(
                    field_name="flip_pages",
                    context=f"terminus {terminus_rec.code}",
                    reason="No flip page images configured",
                    suggested_value=""
                ))

        # Collect all sequence occurrences from both directions for stopreporter creation
        # Track each occurrence separately to handle repeated stop_ids correctly
        # Structure: list of (stop_id, dir1_seq|None, dir2_seq|None) tuples
        stop_occurrences: list[tuple[str, int | None, int | None]] = []
        occurrence_pairs: dict[tuple[int, str, int], tuple[int | None, int | None]] = {}

        # Collect occurrences from direction 1
        dir1_stop_seqs: dict[str, list[int]] = {}
        for seq in dir1_view.sequences:
            if seq.record_kind in ("stop", "annotation", "section"):
                if seq.stop_id not in dir1_stop_seqs:
                    dir1_stop_seqs[seq.stop_id] = []
                if seq.sequence not in dir1_stop_seqs[seq.stop_id]:
                    dir1_stop_seqs[seq.stop_id].append(seq.sequence)

        # Collect occurrences from direction 2
        dir2_stop_seqs: dict[str, list[int]] = {}
        if dir2_view is not None:
            for seq in dir2_view.sequences:
                if seq.record_kind in ("stop", "annotation", "section"):
                    if seq.stop_id not in dir2_stop_seqs:
                        dir2_stop_seqs[seq.stop_id] = []
                    if seq.sequence not in dir2_stop_seqs[seq.stop_id]:
                        dir2_stop_seqs[seq.stop_id].append(seq.sequence)

        # Build occurrence list: each physical stop occurrence gets its own entry
        all_stop_ids = set(dir1_stop_seqs.keys()) | set(dir2_stop_seqs.keys())

        for stop_id in sorted(all_stop_ids):
            dir1_seqs = dir1_stop_seqs.get(stop_id, [])
            dir2_seqs = dir2_stop_seqs.get(stop_id, [])

            # For stops in both directions, create occurrences for each combination
            # If a stop appears multiple times in one direction, each occurrence is independent
            max_occurrences = max(len(dir1_seqs), len(dir2_seqs))

            for i in range(max_occurrences):
                dir1_seq = dir1_seqs[i] if i < len(dir1_seqs) else None
                dir2_seq = dir2_seqs[i] if i < len(dir2_seqs) else None
                occ = (stop_id, dir1_seq, dir2_seq)
                if occ not in stop_occurrences:
                    stop_occurrences.append(occ)
                if dir1_seq is not None:
                    occurrence_pairs[(1, stop_id, dir1_seq)] = (dir1_seq, dir2_seq)
                if dir2_seq is not None:
                    occurrence_pairs[(2, stop_id, dir2_seq)] = (dir1_seq, dir2_seq)

        # Check if any stops require PHTH (Issue #2).
        # When explicit handrail announcement ATTEN10010 is present in the route,
        # it serves as the handrail announcement and synthetic PHTH is not added.
        has_atten_handrail = any(
            seq.stop_id == "ATTEN10010"
            for seq in dir1_view.sequences + (dir2_view.sequences if dir2_view else ())
        )
        phth_required = False
        if not has_atten_handrail:
            for stop_id, _, _ in stop_occurrences:
                stop = stop_lookup.get(stop_id)
                if stop and stop.audio_pth:
                    phth_required = True
                    break

        # Add shared PHTH stopreporter record if required (Issue #2)
        if phth_required:
            phth_name = PHTH_NAME
            phth_display = "PLEASE HOLD THE@HANDRAIL"
            phth_uuid = generate_busstop_uuid(
                name=phth_name,
                eng_display=phth_display,
                salt="phth_shared_kmb"
            )

            # Only add if not already present (for HOF reuse)
            existing_phth = any(r.name == phth_name for r in hof.stopreporter)
            if not existing_phth:
                hof.add_stopreporter(
                    name=phth_name,
                    EngDisplay=phth_display,
                    ChiSeconds=3,
                    EngSeconds=4,
                    ManSeconds=0,
                    Outbound_sectionfare=-1.0,
                    Inbound_sectionfare=-1.0,
                    comment="PHTH",
                    provided_id=phth_uuid
                )

        control_ids = {
            seq.stop_id
            for seq in dir1_view.sequences + (dir2_view.sequences if dir2_view else ())
            if seq.record_kind in ("section", "annotation")
        }
        section_ids = {
            seq.stop_id
            for view in (dir1_view, dir2_view) if view is not None
            for seq in view.sequences if seq.record_kind == "section"
        }
        direction_stops = {
            1: {stop.stop_id: stop for stop in dir1_view.stops + dir1_view.control_stops},
            2: {stop.stop_id: stop for stop in dir2_view.stops + dir2_view.control_stops} if dir2_view else {},
        }
        source_occurrences = []
        for stop_id, first_seq, second_seq in stop_occurrences:
            first = direction_stops[1].get(stop_id) if first_seq is not None else None
            second = direction_stops[2].get(stop_id) if second_seq is not None else None
            if first is not None and second is not None and first != second:
                occurrence_pairs[(1, stop_id, first_seq)] = (first_seq, None)
                occurrence_pairs[(2, stop_id, second_seq)] = (None, second_seq)
                source_occurrences.extend(((stop_id, first_seq, None, first), (stop_id, None, second_seq, second)))
            else:
                source_occurrences.append((stop_id, first_seq, second_seq, first or second or stop_lookup.get(stop_id)))

        audio_timings = prefetch_audio(
            (filename
             for view in (dir1_view, dir2_view) if view is not None
             for stop in view.stops + view.control_stops
             for filename in (stop.audio_tc, stop.audio_en, stop.audio_pth)),
            audio_root,
        ) if audio_root else {}

        # Control records have only an autoskip identity; served stops retain arrivals.
        for stop_id, dir1_seq, dir2_seq, stop in source_occurrences:
            if stop is None:
                warnings.append(f"Stop {stop_id} not found in dataset")
                continue

            chi_seconds, eng_seconds, man_seconds = _audio_seconds(stop, audio_root, unresolved, audio_timings)

            outbound_fare = ddu_fares_dir1.get((stop_id, dir1_seq), -1.0)
            inbound_fare = ddu_fares_dir2.get((stop_id, dir2_seq), -1.0)
            if dir2_view is None and _bound_class(output_bound) == "inbound":
                outbound_fare, inbound_fare = -1.0, outbound_fare

            for kind, identity in naming.stop_identities(stop, control=stop_id in control_ids):
                eng_display = identity.display_name
                # Only nonautoskip (ordinary) stops carry section fares so DDU does not count the same stop twice
                out_fare = outbound_fare if kind == "ordinary" else -1.0
                in_fare = inbound_fare if kind == "ordinary" else -1.0
                hof.add_stopreporter(
                    name=identity.name,
                    EngDisplay=eng_display,
                    ChiSeconds=chi_seconds,
                    EngSeconds=eng_seconds,
                    ManSeconds=man_seconds,
                    Outbound_sectionfare=out_fare,
                    Inbound_sectionfare=in_fare,
                    comment="SectionFare" if stop_id in section_ids else "",
                    provided_id=generate_busstop_uuid(
                        name=identity.name,
                        eng_display=eng_display,
                        salt=_stop_salt(salt_scope, stop.stop_id, kind, dir1_seq, dir2_seq)
                    )
                )
                record = hof.stopreporter[-1]
                record._asset_inputs = (stop.name_tc, stop.name_en)
                record._audio_source = stop
                directions = {index for index, sequence in enumerate((dir1_seq, dir2_seq)) if sequence is not None}
                if dir2_view is None and _bound_class(output_bound) == "inbound":
                    directions = {1}
                record._fare_directions = frozenset(directions)
                for source_view, sequence in ((dir1_view, dir1_seq), (dir2_view, dir2_seq)):
                    if source_view is not None and sequence is not None:
                        pending_bindings.append((source_view.selection, stop, identity.name, record.busstopID))

        # Helpers to resolve welcome and thank-you announcement stops for a terminus
        def _get_view_for_terminus(term: TerminusRecord) -> RouteView:
            if terminus_owned_by(term, dir1_view):
                return dir1_view
            if dir2_view is not None and terminus_owned_by(term, dir2_view):
                return dir2_view
            t1 = terminal_stop(dir1_view.sequences, stop_lookup)
            if t1 and (
                t1.name_en == term.destination
                or term.code.startswith(naming.terminus_code(term.route, t1.name_en))
            ):
                return dir1_view
            if dir2_view is not None:
                t2 = terminal_stop(dir2_view.sequences, stop_lookup)
                if t2 and (
                    t2.name_en == term.destination
                    or term.code.startswith(naming.terminus_code(term.route, t2.name_en))
                ):
                    return dir2_view
            return dir1_view

        def _get_welcome_stop_for_view(view: RouteView, route_str: str) -> StopRecord | None:
            w_seq = next(
                (s for s in view.sequences if s.sequence == 0 and s.stop_id.endswith("W")),
                None,
            )
            if w_seq is None:
                w_seq = next(
                    (s for s in view.sequences if s.stop_id.endswith("W")),
                    None,
                )
            if w_seq is None:
                w_seq = next(
                    (s for s in view.sequences if s.sequence == 0 and s.record_kind == "announcement"),
                    None,
                )
            if w_seq is None:
                w_seq = next(
                    (s for s in view.sequences if s.sequence == 0),
                    None,
                )
            if w_seq is not None:
                return next((stop for stop in view.stops if stop.stop_id == w_seq.stop_id), None)
            found = next((s for s in view.stops if s.stop_id.endswith("W")), None)
            if found is not None:
                return found
            return next(
                (s for s in stop_lookup.values() if s.stop_id.endswith(f"{route_str}W")),
                None,
            )

        def _get_thankyou_stop_for_view(view: RouteView, route_str: str) -> StopRecord | None:
            g_seq = next(
                (s for s in reversed(view.sequences) if s.stop_id.endswith("G")),
                None,
            )
            if g_seq is None:
                g_seq = next(
                    (s for s in reversed(view.sequences) if s.record_kind == "announcement" and s.sequence != 0),
                    None,
                )
            if g_seq is not None:
                return next((stop for stop in view.stops if stop.stop_id == g_seq.stop_id), None)
            found = next((s for s in reversed(view.stops) if s.stop_id.endswith("G")), None)
            if found is not None:
                return found
            return next(
                (s for s in stop_lookup.values() if s.stop_id.endswith(f"{route_str}G")),
                None,
            )

        # Keep each direction's announcement sources until content-aware deduplication.
        announcement_ids = {}
        for terminus_rec in termini:
            route_code = terminus_rec.route
            terminus_code = terminus_rec.code
            rec_view = _get_view_for_terminus(terminus_rec)
            welcome_stop = _get_welcome_stop_for_view(rec_view, route_code)
            thankyou_stop = _get_thankyou_stop_for_view(rec_view, route_code)

            if welcome_stop is not None:
                welcome_chi_seconds, welcome_eng_seconds, welcome_man_seconds = _audio_seconds(
                    welcome_stop, audio_root, unresolved, audio_timings
                )
            else:
                welcome_chi_seconds = 0
                welcome_eng_seconds = 0
                welcome_man_seconds = 0

            # Welcome record: ~<route>_<terminus-code>
            welcome_name = naming.welcome_name(route_code, terminus_code)
            welcome_display = _hof_display(terminus_rec.welcome_display)
            if welcome_display == _hof_display(terminus_rec.destination):
                welcome_display = "WELCOME ONBOARD"

            if not welcome_display:
                # Track unresolved if workbook display is missing
                unresolved.append(UnresolvedField(
                    field_name="welcome_display",
                    context=f"terminus {terminus_code}",
                    reason="No welcome display text from workbook",
                    suggested_value=""
                ))
                welcome_display = welcome_name  # Fallback to synthetic name

            welcome_uuid = generate_busstop_uuid(
                name=welcome_name,
                eng_display=welcome_display,
                salt=f"welcome_{salt_scope}_{terminus_code}_{rec_view.selection.bound}"
            )

            if not any(r.busstopID == welcome_uuid for r in hof.stopreporter):
                hof.add_stopreporter(
                    name=welcome_name,
                    EngDisplay=welcome_display,
                    ChiSeconds=welcome_chi_seconds,
                    EngSeconds=welcome_eng_seconds,
                    ManSeconds=welcome_man_seconds,
                    Outbound_sectionfare=-1.0,
                    Inbound_sectionfare=-1.0,
                    comment="Welcome",
                    provided_id=welcome_uuid
                )

            if thankyou_stop is not None:
                thankyou_chi_seconds, thankyou_eng_seconds, thankyou_man_seconds = _audio_seconds(
                    thankyou_stop, audio_root, unresolved, audio_timings
                )
            else:
                thankyou_chi_seconds = 0
                thankyou_eng_seconds = 0
                thankyou_man_seconds = 0

            # Thank-you record: #<route>_<terminus-code>
            thankyou_name = naming.thank_you_name(route_code, terminus_code)
            thankyou_display = "THANK YOU@FOR TRAVELLING"

            thankyou_uuid = generate_busstop_uuid(
                name=thankyou_name,
                eng_display=thankyou_display,
                salt=f"thankyou_{salt_scope}_{terminus_code}_{rec_view.selection.bound}"
            )

            if not any(r.busstopID == thankyou_uuid for r in hof.stopreporter):
                hof.add_stopreporter(
                    name=thankyou_name,
                    EngDisplay=thankyou_display,
                    ChiSeconds=thankyou_chi_seconds,
                    EngSeconds=thankyou_eng_seconds,
                    ManSeconds=thankyou_man_seconds,
                    Outbound_sectionfare=-1.0,
                    Inbound_sectionfare=-1.0,
                    comment="Thank You",
                    provided_id=thankyou_uuid
                )

            announcement_ids[(rec_view.selection, welcome_name)] = welcome_uuid
            announcement_ids[(rec_view.selection, thankyou_name)] = thankyou_uuid
            for source, runtime_name, source_id in (
                (welcome_stop, welcome_name, welcome_uuid),
                (thankyou_stop, thankyou_name, thankyou_uuid),
            ):
                if source is not None:
                    record = next(r for r in hof.stopreporter if r.busstopID == source_id)
                    record._asset_inputs = (source.name_tc, source.name_en, source.audio_tc, source.audio_en, source.audio_pth)
                    pending_bindings.append((rec_view.selection, source, runtime_name, source_id))

        # Build infosystem records before DDU to extract destinations.
        # Create lookup of stopreporter names to busstopIDs (Issue #3)
        # For repeated names, also track by (name, stop_id) for occurrence matching
        name_to_busstopid = {stop.name: stop.busstopID for stop in hof.stopreporter}
        name_stopid_to_busstopid = {(stop.name, getattr(stop, '_source_stop_id', None)): stop.busstopID for stop in hof.stopreporter}

        def build_stop_names_for_view(view: RouteView, include_phth: bool, is_dir2: bool = False) -> tuple[list[str], list[str]]:
            """Build stop names and IDs for a single view with autoskip/PHTH/ordinary expansion (Issue #2, #3)."""
            stop_names = []
            stop_ids = []
            view_stop_lookup = {stop.stop_id: stop for stop in view.stops + view.control_stops}
            dir_idx = 2 if is_dir2 else 1

            has_atten_handrail = any(
                seq.stop_id == "ATTEN10010"
                for seq in view.sequences
            )

            def append_stop(stop: StopRecord, kind: str, identity: naming.NamingRecord, seq_num: int):
                dir1_seq, dir2_seq = occurrence_pairs.get((dir_idx, stop.stop_id, seq_num), (seq_num, None))
                stop_names.append(identity.name)
                stop_ids.append(generate_busstop_uuid(
                    name=identity.name,
                    eng_display=identity.display_name,
                    salt=_stop_salt(salt_scope, stop.stop_id, kind, dir1_seq, dir2_seq)
                ))

            def get_control_identity(stop: StopRecord) -> tuple[str, naming.NamingRecord]:
                return naming.stop_identities(stop, control=True)[0]

            seqs = [s for s in view.sequences if s.record_kind in ("stop", "annotation", "section")]
            n = len(seqs)
            idx = 0
            pending_sections: list[SequenceRecord] = []

            while idx < n:
                seq = seqs[idx]
                if seq.record_kind == "section":
                    pending_sections.append(seq)
                    idx += 1
                    continue

                if seq.record_kind == "stop":
                    # 1. Any preceding section marker(s) (_998)
                    for sect_seq in pending_sections:
                        sect_stop = view_stop_lookup.get(sect_seq.stop_id)
                        if sect_stop:
                            k, ident = get_control_identity(sect_stop)
                            append_stop(sect_stop, k, ident, sect_seq.sequence)
                    pending_sections = []

                    stop = view_stop_lookup.get(seq.stop_id)
                    if not stop:
                        idx += 1
                        continue

                    # Collect any annotations immediately following this stop (_999)
                    following_annots: list[SequenceRecord] = []
                    next_idx = idx + 1
                    while next_idx < n and seqs[next_idx].record_kind == "annotation":
                        following_annots.append(seqs[next_idx])
                        next_idx += 1

                    stop_idents = naming.stop_identities(stop)
                    current_dep_name = next((ident.name for k, ident in stop_idents if k == "autoskip"), None)
                    current_arr_name = next((ident.name for k, ident in stop_idents if k == "ordinary"), None)

                    # 2. Autoskip departure (_Stop)
                    for k, ident in stop_idents:
                        if k == "autoskip":
                            append_stop(stop, k, ident, seq.sequence)

                    # 3. Following annotations (_999)
                    for annot_seq in following_annots:
                        annot_stop = view_stop_lookup.get(annot_seq.stop_id)
                        if annot_stop:
                            k, ident = get_control_identity(annot_stop)
                            if ident.name in (current_dep_name, current_arr_name):
                                continue
                            if stop_names and ident.name == stop_names[-1]:
                                continue
                            append_stop(annot_stop, k, ident, annot_seq.sequence)

                    # 4. PHTH if applicable (only when ATTEN10010 is not already in the route)
                    if include_phth and stop.audio_pth and not has_atten_handrail:
                        stop_names.append(PHTH_NAME)
                        stop_ids.append(name_to_busstopid[PHTH_NAME])

                    # 5. Ordinary arrival (Stop)
                    for k, ident in stop_idents:
                        if k == "ordinary":
                            append_stop(stop, k, ident, seq.sequence)

                    idx = next_idx
                    continue

                # Isolated annotations before any stop
                if seq.record_kind == "annotation":
                    annot_stop = view_stop_lookup.get(seq.stop_id)
                    if annot_stop:
                        k, ident = get_control_identity(annot_stop)
                        append_stop(annot_stop, k, ident, seq.sequence)
                    idx += 1
                    continue

                idx += 1

            # Any trailing section markers
            for sect_seq in pending_sections:
                sect_stop = view_stop_lookup.get(sect_seq.stop_id)
                if sect_stop:
                    k, ident = get_control_identity(sect_stop)
                    append_stop(sect_stop, k, ident, sect_seq.sequence)

            return stop_names, stop_ids

        # Build direction 1 (outbound) list
        stop_names_dir1, stop_ids_dir1 = build_stop_names_for_view(dir1_view, phth_required, is_dir2=False)

        # Add terminus records for direction 1 (Issue #9)
        for terminus_rec in termini:
            if terminus_owned_by(terminus_rec, dir1_view):
                welcome_name = naming.welcome_name(terminus_rec.route, terminus_rec.code)
                thankyou_name = naming.thank_you_name(terminus_rec.route, terminus_rec.code)
                stop_names_dir1.insert(0, welcome_name)
                stop_ids_dir1.insert(0, announcement_ids[(dir1_view.selection, welcome_name)])
                stop_names_dir1.append(thankyou_name)
                stop_ids_dir1.append(announcement_ids[(dir1_view.selection, thankyou_name)])

        # Build direction 2 list
        if dir2_view is not None:
            stop_names_dir2, stop_ids_dir2 = build_stop_names_for_view(dir2_view, phth_required, is_dir2=True)

            # Add terminus records for direction 2 (Issue #9)
            for terminus_rec in termini:
                if terminus_owned_by(terminus_rec, dir2_view):
                    welcome_name = naming.welcome_name(terminus_rec.route, terminus_rec.code)
                    thankyou_name = naming.thank_you_name(terminus_rec.route, terminus_rec.code)
                    stop_names_dir2.insert(0, welcome_name)
                    stop_ids_dir2.insert(0, announcement_ids[(dir2_view.selection, welcome_name)])
                    stop_names_dir2.append(thankyou_name)
                    stop_ids_dir2.append(announcement_ids[(dir2_view.selection, thankyou_name)])
        else:
            # Single direction: empty list and report unresolved (Issue #4)
            stop_names_dir2 = []
            stop_ids_dir2 = []
            unresolved.append(UnresolvedField(
                field_name="opposite_direction",
                context=f"route {route_view.selection.route}",
                reason="No opposite direction view provided",
                suggested_value=""
            ))

        _validate_infosystem_references(
            hof,
            (
                ("direction 1", stop_names_dir1, stop_ids_dir1),
                ("direction 2", stop_names_dir2, stop_ids_dir2),
            ),
        )

        # Get terminus destinations based on normalized directions (Issue #5)
        # Use terminal served stop name_en as canonical; fallback to terminus.destination
        def get_direction_label(view: RouteView) -> str:
            """Get direction label from terminal stop or terminus destination."""
            # Find last served stop
            served_seqs = [seq for seq in view.sequences if seq.record_kind == "stop"]
            if served_seqs:
                terminal_seq = served_seqs[-1]
                terminal_stop = stop_lookup.get(terminal_seq.stop_id)
                if terminal_stop and terminal_stop.name_en:
                    return terminal_stop.name_en

            # Fallback to terminus destination
            for terminus_rec in termini:
                if terminus_owned_by(terminus_rec, view) and terminus_rec.destination:
                    return terminus_rec.destination

            # Neither available: return unresolved placeholder
            return "(unresolved)"

        dir1_dest = get_direction_label(dir1_view)
        if dir1_dest == "(unresolved)":
            unresolved.append(UnresolvedField(
                field_name="direction1_label",
                context=f"route {route_view.selection.route} direction 1",
                reason="No terminal stop name_en or terminus destination available",
                suggested_value=""
            ))

        if dir2_view is not None:
            dir2_dest = get_direction_label(dir2_view)
            if dir2_dest == "(unresolved)":
                unresolved.append(UnresolvedField(
                    field_name="direction2_label",
                    context=f"route {route_view.selection.route} direction 2",
                    reason="No terminal stop name_en or terminus destination available",
                    suggested_value=""
                ))
        else:
            # No opposite direction: use unresolved placeholder (Issue #4)
            dir2_dest = "(unresolved)"

        # Add DDU record for route
        route_id = route_view.selection.route
        slot = "inbound" if _bound_class(output_bound) == "inbound" else "outbound"

        # Try to get full fare as fallback for DDU prices
        if dir2_view is not None:
            own_prices = {
                "outbound": _get_full_fare(route_id, fare_dataset, dir1_fare_bound, route_fare_list, dir1_view),
                "inbound": _get_full_fare(route_id, fare_dataset, dir2_fare_bound, route_fare_list, dir2_view),
            }
        else:
            own_prices = {"outbound": None, "inbound": None, slot: _get_full_fare(route_id, fare_dataset, dir1_fare_bound, route_fare_list, dir1_view)}
        owned_slots = tuple(own_prices) if dir2_view is not None else (slot,)
        reviewed_full_fare = _get_reviewed_price(reviewed_hof_values, "full_fare")
        active_review_slots = {"outbound" if dir2_view is not None else slot: dir1_view.fare_review}
        if dir2_view is not None:
            active_review_slots["inbound"] = dir2_view.fare_review
        if reviewed_full_fare is not None:
            own_prices = {
                name: reviewed_full_fare if name in owned_slots and price is None
                and not (active_review_slots.get(name) and active_review_slots[name].applied) else price
                for name, price in own_prices.items()
            }
        outbound_full_fare, inbound_full_fare = own_prices["outbound"], own_prices["inbound"]

        dir1_count = ddu_count_dir1
        if dir2_view is not None:
            outbound_dir, inbound_dir = dir1_dest, dir2_dest
            sectiontimes_y, sectiontimes_z = dir1_count, ddu_count_dir2
        elif slot == "inbound":
            outbound_dir, inbound_dir = "(unresolved)", dir1_dest
            sectiontimes_y, sectiontimes_z = -1, dir1_count
        else:
            outbound_dir, inbound_dir = dir1_dest, "(unresolved)"
            sectiontimes_y, sectiontimes_z = dir1_count, -1

        hof.add_ddu(
            RTNO=hof_route or route_id,
            Outbound_dir=outbound_dir,
            Inbound_dir=inbound_dir,
            Outbound_price=outbound_full_fare if outbound_full_fare is not None else -1.0,
            Inbound_price=inbound_full_fare if inbound_full_fare is not None else -1.0,
            sectiontimes_Y=sectiontimes_y,
            sectiontimes_Z=sectiontimes_z
        )

        if any(own_prices[slot] is None for slot in owned_slots):
            unresolved.append(UnresolvedField(
                field_name="full_fare",
                context=f"route {route_id}",
                reason="No fare data available for route",
                suggested_value="0.0"
            ))

        if dir2_view is None and slot == "inbound":
            stop_names_dir1, stop_names_dir2 = stop_names_dir2, stop_names_dir1
            stop_ids_dir1, stop_ids_dir2 = stop_ids_dir2, stop_ids_dir1

        hof.add_infosystem(
            hasid=True,
            single_or_dual_dir=True,
            route=hof_route or route_id,
            dir1=outbound_dir,
            dir2=inbound_dir,
            bustoplist1=stop_names_dir1,
            bustoplist2=stop_names_dir2,
            busstoplist1_ids=stop_ids_dir1,
            busstoplist2_ids=stop_ids_dir2
        )
        # Resolve identities only after route lists have their occurrence-specific IDs.
        reserved_names = {stop.name for stop in hof.stopreporter}
        used_names = {stop.name for stop in hof.stopreporter[:stopreporter_mark]}
        canonical = {}
        replacements = {}
        resolved_audio = {}
        retained = []
        fare_updates = []
        for index, stop in enumerate(hof.stopreporter):
            base_name = getattr(stop, '_dedup_base_name', stop.name)
            prefix = base_name[:len(base_name) - len(base_name.lstrip('_!~'))]
            key = (
                stop.EngDisplay, prefix, base_name.endswith('!'),
                base_name if not stop.EngDisplay or stop.comment in ('Welcome', 'Thank You') else None,
                'dingdong' in base_name.lower(),
                stop.ChiSeconds, stop.EngSeconds, stop.ManSeconds,
                stop.comment,
                getattr(stop, '_asset_inputs', None),
            )
            fares = [stop._raw_Outbound_sectionfare, stop._raw_Inbound_sectionfare]
            directions = getattr(stop, '_fare_directions', frozenset({0, 1}))
            candidates = canonical.setdefault(key, [])
            if index < stopreporter_mark:
                state = [stop, fares, directions]
                candidates.append(state)
                fare_updates.append(state)
                continue
            state = next((candidate for candidate in candidates if all(
                candidate[1][direction] == fares[direction]
                for direction in candidate[2] & directions
            )), None)
            if state is None:
                stop._dedup_base_name = base_name
                candidate = base_name
                number = 2
                while candidate in used_names or (candidate != base_name and candidate in reserved_names):
                    stem, tail = (base_name[:-1], '!') if base_name.endswith('!') else (base_name, '')
                    candidate = f'{stem}{number}{tail}'
                    number += 1
                stop.name = candidate
                used_names.add(candidate)
                state = [stop, fares, directions]
                candidates.append(state)
                fare_updates.append(state)
                retained.append(stop)
            else:
                for direction in directions:
                    state[1][direction] = fares[direction]
                state[2] = state[2] | directions
            existing = state[0]
            replacements[stop.busstopID] = (existing.name, existing.busstopID)
            resolved_audio[stop.busstopID] = getattr(existing, '_audio_source', None)

        for info in hof.infosystem[infosystem_mark:]:
            for stop_list in (info.busstop_list1_class, info.busstop_list2_class):
                resolved = [
                    replacements.get(stop_id, (stop_name, stop_id))
                    for stop_name, stop_id in zip(stop_list.db_export, stop_list.bustops_withid)
                ]
                stop_list.busstops = [name for name, _ in resolved]
                stop_list.bustops_withid = [stop_id for _, stop_id in resolved]
        hof.stopreporter[stopreporter_mark:] = retained
        for record, fares, directions in fare_updates:
            record.Outbound_sectionfare, record.Inbound_sectionfare = fares
            record._fare_directions = directions
    except BaseException:
        del hof.termini[termini_mark:]
        del hof.stopreporter[stopreporter_mark:]
        del hof.ddu[ddu_mark:]
        del hof.infosystem[infosystem_mark:]
        raise

    return UnresolvedHOFResult(
        hof=hof,
        unresolved=tuple(unresolved),
        warnings=tuple(warnings),
        asset_bindings=tuple(
            HOFAssetBinding(selection, stop, source_name, replacements[source_id][0], resolved_audio[source_id])
            for selection, stop, source_name, source_id in pending_bindings
            if source_id in replacements
        ),
    )
