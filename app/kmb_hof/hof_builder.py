"""HOF builder that creates Hanover/Gorba objects from canonical route data.

Builds HOF records through create_hof API, derives values from workbook/fares/terminus
data, and returns unresolved fields for UI collection instead of inventing values.
"""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from HOF import HOF_Hanover, create_hof
from .models import FareDataset, RouteFareList, RouteView, TerminusRecord, generate_busstop_uuid
from .fare_data import find_route_fare, find_route_fare_list_entry
from .textures.common import safe_normalize_output_name
from .audio import _resolve_audio_filename, _load_audio_segment
from . import naming

@dataclass(frozen=True)
class UnresolvedField:
    """A HOF field that cannot be safely derived and requires manual input."""

    field_name: str
    context: str  # e.g., "stop S001" or "route 101R"
    reason: str  # Why it's unresolved
    suggested_value: str = ""  # Optional hint for UI


@dataclass(frozen=True)
class UnresolvedHOFResult:
    """HOF object with list of unresolved fields requiring manual input."""

    hof: HOF_Hanover
    unresolved: tuple[UnresolvedField, ...] = ()
    warnings: tuple[str, ...] = ()


class HOFBuilderError(Exception):
    """Base exception for HOF builder operations."""


def _hof_display(text: str) -> str:
    """Use HOF's @ separator for scrolling display segments."""
    return naming.hof_display(text)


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


def _get_full_fare(route_id: str, fare_dataset: FareDataset | None) -> float | None:
    """
    Get full fare for route from FareDataset.

    Returns None if no match found or fare_dataset not provided.
    """
    if fare_dataset is None:
        return None

    route_fare = find_route_fare(fare_dataset, route_id)
    if route_fare is not None:
        try:
            return float(route_fare.full_fare) if route_fare.full_fare else None
        except (ValueError, TypeError):
            return None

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


def _validate_feed_stop_order_alignment(
    feed_stop_ids: tuple[str, ...],
    route_stop_ids: tuple[str, ...],
) -> bool:
    """
    Validate that feed stop_ids match route's ordered stop sequence.
    
    Args:
        feed_stop_ids: Ordered stop IDs from RouteFareListEntry
        route_stop_ids: Ordered stop IDs from route sequences (regular stops only)
    
    Returns:
        True if feed stop order matches route stop order exactly, False otherwise
    
    The feed must present stops in the same order as they appear in the route.
    This prevents silent corruption from scrambled or misaligned feed data.
    """
    # Must have exact same length
    if len(feed_stop_ids) != len(route_stop_ids):
        return False
    
    # Must match in exact order
    return feed_stop_ids == route_stop_ids


def _resolve_fares_for_stop_occurrence(
    route_id: str,
    stop_id: str,
    dir1_seq: int | None,
    dir2_seq: int | None,
    dir1_view: RouteView,
    dir2_view: RouteView | None,
    fare_dataset: FareDataset | None,
    supplemental_fares_dir1: dict[str, float],
    supplemental_fares_dir2: dict[str, float],
) -> tuple[float, float]:
    """
    Resolve section fares for a specific stop occurrence in both directions.

    Args:
        route_id: Route identifier
        stop_id: Stop identifier
        dir1_seq: Sequence position in direction 1, or None if not in dir1
        dir2_seq: Sequence position in direction 2, or None if not in dir2
        dir1_view: Direction 1 (normalized outbound) view
        dir2_view: Direction 2 (normalized inbound) view, or None
        fare_dataset: Fare dataset for lookups
        supplemental_fares_dir1: Supplemental fares for direction 1
        supplemental_fares_dir2: Supplemental fares for direction 2

    Returns:
        (outbound_fare, inbound_fare) tuple, using -1.0 for unknown
    """
    outbound_fare = -1.0
    inbound_fare = -1.0

    # Find first and last sequences for each direction (Issue #7: filter announcements)
    dir1_served = [
        seq.sequence for seq in dir1_view.sequences
        if seq.record_kind == "stop"
    ]
    dir1_first_seq = min(dir1_served) if dir1_served else 1
    dir1_last_seq = max(dir1_served) if dir1_served else 1

    dir2_first_seq = 1
    dir2_last_seq = 1
    if dir2_view is not None:
        dir2_served = [
            seq.sequence for seq in dir2_view.sequences
            if seq.record_kind == "stop"
        ]
        dir2_first_seq = min(dir2_served) if dir2_served else 1
        dir2_last_seq = max(dir2_served) if dir2_served else 1

    # Resolve outbound fare (direction 1, route_seq=1)
    # In single-view mode, derive route_seq from the actual bound (Issue #7)
    if dir1_seq is not None:
        current_seq = dir1_seq
        # Derive correct route_seq from the view's bound
        if dir2_view is not None:
            # Paired view: dir1 is normalized to outbound (route_seq=1)
            dir1_route_seq = 1
        else:
            # Single view: derive from actual bound
            if dir1_view.selection.bound in ("Y", "O", "1"):
                dir1_route_seq = 1
            elif dir1_view.selection.bound in ("Z", "I", "2"):
                dir1_route_seq = 2
            else:
                dir1_route_seq = 1  # Unknown: default to 1

        outbound_price = _find_fare_price(
            route_id=route_id,
            route_seq=dir1_route_seq,
            on_seq=current_seq,
            off_seq=dir1_last_seq,
            fare_dataset=fare_dataset,
            bound=dir1_view.selection.bound  # Issue #7
        )
        if outbound_price is not None:
            outbound_fare = outbound_price

    # Apply supplemental fare override for direction 1 (Issue #8)
    # In single-view mode, respect the bound to determine which fare field to override
    if stop_id in supplemental_fares_dir1:
        if dir2_view is not None:
            # Paired view: dir1 always maps to outbound
            outbound_fare = supplemental_fares_dir1[stop_id]
        else:
            # Single view: check the bound
            if dir1_view.selection.bound in ("Y", "O", "1"):
                outbound_fare = supplemental_fares_dir1[stop_id]
            elif dir1_view.selection.bound in ("Z", "I", "2"):
                inbound_fare = supplemental_fares_dir1[stop_id]
            else:
                # Unknown bound: apply to outbound by default
                outbound_fare = supplemental_fares_dir1[stop_id]

    # Resolve inbound fare (Issue #7: different semantics for single vs paired views)
    if dir2_view is not None:
        # Paired view: use direction 2's own route_seq and endpoints
        if dir2_seq is not None:
            current_seq = dir2_seq
            inbound_price = _find_fare_price(
                route_id=route_id,
                route_seq=2,  # Z/I/2 direction uses route_seq=2
                on_seq=current_seq,
                off_seq=dir2_last_seq,
                fare_dataset=fare_dataset,
                bound=dir2_view.selection.bound  # Issue #7
            )
            if inbound_price is not None:
                inbound_fare = inbound_price

        # Apply supplemental fare override for direction 2 (Issue #8)
        if stop_id in supplemental_fares_dir2:
            inbound_fare = supplemental_fares_dir2[stop_id]
    else:
        # Single view: legacy behavior - inbound = first stop to current stop (Issue #7)
        if dir1_seq is not None:
            current_seq = dir1_seq
            # Use the same route_seq as we derived for outbound
            if dir1_view.selection.bound in ("Y", "O", "1"):
                dir1_route_seq = 1
            elif dir1_view.selection.bound in ("Z", "I", "2"):
                dir1_route_seq = 2
            else:
                dir1_route_seq = 1

            inbound_price = _find_fare_price(
                route_id=route_id,
                route_seq=dir1_route_seq,  # Use derived route_seq
                on_seq=dir1_first_seq,
                off_seq=current_seq,
                fare_dataset=fare_dataset,
                bound=dir1_view.selection.bound
            )
            if inbound_price is not None:
                inbound_fare = inbound_price

    return outbound_fare, inbound_fare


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

    Returns:
        UnresolvedHOFResult with HOF object and list of unresolved fields

    Raises:
        HOFBuilderError: If route data is invalid
    """
    unresolved: list[UnresolvedField] = []
    warnings: list[str] = []
    reviewed_hof_values = reviewed_hof_values or {}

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
        # Classify bounds
        def classify_bound(bound: str) -> tuple[Literal["outbound", "inbound", "unknown"], str]:
            """Return (category, normalized_key) for bound sorting."""
            if bound in ("Y", "O", "1"):
                return ("outbound", bound)
            elif bound in ("Z", "I", "2"):
                return ("inbound", bound)
            else:
                return ("unknown", bound)

        route_class, route_key = classify_bound(route_view.selection.bound)
        opposite_class, opposite_key = classify_bound(opposite_view.selection.bound)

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

    salt_scope = _salt_scope(dir1_view, dir2_view)

    # Create or reuse HOF object
    if hof is None:
        route_str = f"{route_view.selection.route}-{route_view.selection.bound}"
        hof_name = name if name is not None else route_str
        hof = create_hof(hof_type=display_system, name=hof_name, servicetrip=servicetrip)
    termini_mark = len(hof.termini)
    stopreporter_mark = len(hof.stopreporter)

    # Build stop_id to StopRecord lookup for both views
    stop_lookup = {stop.stop_id: stop for stop in route_view.stops + route_view.control_stops}
    if opposite_view is not None:
        stop_lookup.update({stop.stop_id: stop for stop in opposite_view.stops + opposite_view.control_stops})

    # Build supplemental fares for direction 1 (Issue #8, Task 3)
    dir1_served_stops = [
        (seq, {s.stop_id: s for s in dir1_view.stops}[seq.stop_id])
        for seq in dir1_view.sequences
        if seq.record_kind == "stop"
        and seq.stop_id in {s.stop_id for s in dir1_view.stops}
    ]
    supplemental_fares_dir1: dict[str, float] = {}
    if route_fare_list is not None and dir1_served_stops:
        supplemental_entry_dir1 = find_route_fare_list_entry(
            route_fare_list,
            dir1_view.selection.route,
            dir1_view.selection.bound,
            origin=dir1_served_stops[0][1].name_en,
            destination=dir1_served_stops[-1][1].name_en,
        )
        if supplemental_entry_dir1 is not None:
            # Validate feed stop order matches route sequence order (Task 3)
            route_stop_ids = tuple(seq.stop_id for seq, _ in dir1_served_stops)
            if (supplemental_entry_dir1.stop_ids 
                and len(supplemental_entry_dir1.stop_ids) == len(supplemental_entry_dir1.fares) + 1
                and _validate_feed_stop_order_alignment(supplemental_entry_dir1.stop_ids, route_stop_ids)):
                # Map fares by stop_id from ordered, validated feed
                for i, fare_str in enumerate(supplemental_entry_dir1.fares):
                    stop_id = supplemental_entry_dir1.stop_ids[i]
                    try:
                        supplemental_fares_dir1[stop_id] = float(fare_str)
                    except (TypeError, ValueError):
                        continue

    # Build supplemental fares for direction 2 (Issue #8, Task 3)
    supplemental_fares_dir2: dict[str, float] = {}
    if dir2_view is not None and route_fare_list is not None:
        dir2_served_stops = [
            (seq, {s.stop_id: s for s in dir2_view.stops}[seq.stop_id])
            for seq in dir2_view.sequences
            if seq.record_kind == "stop"
            and seq.stop_id in {s.stop_id for s in dir2_view.stops}
        ]
        if dir2_served_stops:
            supplemental_entry_dir2 = find_route_fare_list_entry(
                route_fare_list,
                dir2_view.selection.route,
                dir2_view.selection.bound,
                origin=dir2_served_stops[0][1].name_en,
                destination=dir2_served_stops[-1][1].name_en,
            )
            if supplemental_entry_dir2 is not None:
                # Validate feed stop order matches route sequence order (Task 3)
                route_stop_ids = tuple(seq.stop_id for seq, _ in dir2_served_stops)
                if (supplemental_entry_dir2.stop_ids 
                    and len(supplemental_entry_dir2.stop_ids) == len(supplemental_entry_dir2.fares) + 1
                    and _validate_feed_stop_order_alignment(supplemental_entry_dir2.stop_ids, route_stop_ids)):
                    # Map fares by stop_id from ordered, validated feed
                    for i, fare_str in enumerate(supplemental_entry_dir2.fares):
                        stop_id = supplemental_entry_dir2.stop_ids[i]
                        try:
                            supplemental_fares_dir2[stop_id] = float(fare_str)
                        except (TypeError, ValueError):
                            continue

    # Add terminus records
    for terminus_rec in termini:
        # Extract direction from code (e.g., "101R-Y" or "101R-Z")
        direction = None
        if display_system == "Gorba":
            # For Gorba, try to extract direction from code
            if "-" in terminus_rec.code:
                parts = terminus_rec.code.split("-", 1)
                if len(parts) == 2 and parts[1] in ("Y", "Z", "1", "2"):
                    direction = 1 if parts[1] in ("Y", "1") else 2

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
        if seq.record_kind in ("stop", "annotation"):
            if seq.stop_id not in dir1_stop_seqs:
                dir1_stop_seqs[seq.stop_id] = []
            dir1_stop_seqs[seq.stop_id].append(seq.sequence)

    # Collect occurrences from direction 2
    dir2_stop_seqs: dict[str, list[int]] = {}
    if dir2_view is not None:
        for seq in dir2_view.sequences:
            if seq.record_kind in ("stop", "annotation"):
                if seq.stop_id not in dir2_stop_seqs:
                    dir2_stop_seqs[seq.stop_id] = []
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
            stop_occurrences.append((stop_id, dir1_seq, dir2_seq))
            if dir1_seq is not None:
                occurrence_pairs[(1, stop_id, dir1_seq)] = (dir1_seq, dir2_seq)
            if dir2_seq is not None:
                occurrence_pairs[(2, stop_id, dir2_seq)] = (dir1_seq, dir2_seq)

    # Check if any stops require PHTH (Issue #2)
    phth_required = False
    for stop_id, _, _ in stop_occurrences:
        stop = stop_lookup.get(stop_id)
        if stop and stop.audio_pth:
            phth_required = True
            break

    # Add shared PHTH stopreporter record if required (Issue #2)
    if phth_required:
        phth_name = "_PleaseHoldTheHandrail_HKBTS_KMB"
        phth_display = "Please Hold The Handrail"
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
                ChiSeconds=0,
                EngSeconds=0,
                ManSeconds=0,
                Outbound_sectionfare=-1.0,
                Inbound_sectionfare=-1.0,
                comment="PHTH",
                provided_id=phth_uuid
            )

    # Add stopreporter records for each sequence occurrence
    # Create both autoskip (_name) and ordinary (name) variants for each occurrence
    for stop_id, dir1_seq, dir2_seq in stop_occurrences:
        stop = stop_lookup.get(stop_id)
        if stop is None:
            warnings.append(f"Stop {stop_id} not found in dataset")
            continue

        # Derive audio durations if audio_root provided
        chi_seconds = 0
        eng_seconds = 0
        man_seconds = 0

        if audio_root and stop.audio_tc:
            tc_path = _resolve_audio_filename(stop.audio_tc, audio_root)
            _, duration = _load_audio_segment(tc_path)
            chi_seconds = int(duration)
            if chi_seconds == 0 and stop.audio_tc:
                unresolved.append(UnresolvedField(
                    field_name="ChiSeconds",
                    context=f"stop {stop.stop_id} ({stop.name_en})",
                    reason=f"Audio file not found: {stop.audio_tc}",
                    suggested_value="0"
                ))

        if audio_root and stop.audio_en:
            en_path = _resolve_audio_filename(stop.audio_en, audio_root)
            _, duration = _load_audio_segment(en_path)
            eng_seconds = int(duration)
            if eng_seconds == 0 and stop.audio_en:
                unresolved.append(UnresolvedField(
                    field_name="EngSeconds",
                    context=f"stop {stop.stop_id} ({stop.name_en})",
                    reason=f"Audio file not found: {stop.audio_en}",
                    suggested_value="0"
                ))

        if audio_root and stop.audio_pth:
            pth_path = _resolve_audio_filename(stop.audio_pth, audio_root)
            _, pth_duration = _load_audio_segment(pth_path)
            man_seconds = int(pth_duration)
            if man_seconds == 0 and stop.audio_pth:
                unresolved.append(UnresolvedField(
                    field_name="ManSeconds",
                    context=f"stop {stop.stop_id} ({stop.name_en})",
                    reason=f"Audio file not found: {stop.audio_pth}",
                    suggested_value="0"
                ))

        # Resolve fares for this specific occurrence using the helper
        outbound_fare, inbound_fare = _resolve_fares_for_stop_occurrence(
            route_id=route_view.selection.route,
            stop_id=stop_id,
            dir1_seq=dir1_seq,
            dir2_seq=dir2_seq,
            dir1_view=dir1_view,
            dir2_view=dir2_view,
            fare_dataset=fare_dataset,
            supplemental_fares_dir1=supplemental_fares_dir1,
            supplemental_fares_dir2=supplemental_fares_dir2,
        )

        # Use naming module for lossless HOF runtime identity (Task 4)
        source_name = naming.source_name(stop.name_en, stop.stop_id)
        runtime_name = naming.runtime_name(source_name)
        eng_display = naming.hof_display(stop.name_en or stop.name_tc or stop.stop_id)

        # Create autoskip variant first: _<name>
        autoskip_name = f"_{runtime_name}"
        autoskip_uuid = generate_busstop_uuid(
            name=autoskip_name,
            eng_display=eng_display,
            salt=_stop_salt(salt_scope, stop.stop_id, "autoskip", dir1_seq, dir2_seq)
        )

        hof.add_stopreporter(
            name=autoskip_name,
            EngDisplay=eng_display,
            ChiSeconds=chi_seconds,
            EngSeconds=eng_seconds,
            ManSeconds=man_seconds,
            Outbound_sectionfare=outbound_fare,
            Inbound_sectionfare=inbound_fare,
            comment="",
            provided_id=autoskip_uuid
        )

        # Create ordinary variant: <name>
        ordinary_uuid = generate_busstop_uuid(
            name=runtime_name,
            eng_display=eng_display,
            salt=_stop_salt(salt_scope, stop.stop_id, "ordinary", dir1_seq, dir2_seq)
        )

        hof.add_stopreporter(
            name=runtime_name,
            EngDisplay=eng_display,
            ChiSeconds=chi_seconds,
            EngSeconds=eng_seconds,
            ManSeconds=man_seconds,
            Outbound_sectionfare=outbound_fare,
            Inbound_sectionfare=inbound_fare,
            comment="",
            provided_id=ordinary_uuid
        )

    # Add synthetic welcome/thank-you stopreporter records for each terminus
    for terminus_rec in termini:
        route_code = terminus_rec.route
        terminus_code = terminus_rec.code

        # Welcome record: ~<route>_<terminus-code>
        welcome_name = f"~{route_code}_{terminus_code}"
        welcome_display = _hof_display(terminus_rec.welcome_display)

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
            salt=f"welcome_{salt_scope}_{terminus_code}"
        )

        hof.add_stopreporter(
            name=welcome_name,
            EngDisplay=welcome_display,
            ChiSeconds=0,
            EngSeconds=0,
            ManSeconds=0,
            Outbound_sectionfare=-1.0,
            Inbound_sectionfare=-1.0,
            comment="Welcome",
            provided_id=welcome_uuid
        )

        # Thank-you record: #<route>_<terminus-code>
        thankyou_name = f"#{route_code}_{terminus_code}"
        thankyou_display = _hof_display(terminus_rec.thank_you_display)

        if not thankyou_display:
            # Track unresolved if workbook display is missing
            unresolved.append(UnresolvedField(
                field_name="thank_you_display",
                context=f"terminus {terminus_code}",
                reason="No thank-you display text from workbook",
                suggested_value=""
            ))
            thankyou_display = thankyou_name  # Fallback to synthetic name

        thankyou_uuid = generate_busstop_uuid(
            name=thankyou_name,
            eng_display=thankyou_display,
            salt=f"thankyou_{salt_scope}_{terminus_code}"
        )

        hof.add_stopreporter(
            name=thankyou_name,
            EngDisplay=thankyou_display,
            ChiSeconds=0,
            EngSeconds=0,
            ManSeconds=0,
            Outbound_sectionfare=-1.0,
            Inbound_sectionfare=-1.0,
            comment="Thank You",
            provided_id=thankyou_uuid
        )

    # Build infosystem records - needs to be before DDU to extract destinations
    # Build stop name lists for infosystem using normalized directions

    # Create lookup of stopreporter names to busstopIDs (Issue #3)
    # For repeated names, also track by (name, stop_id) for occurrence matching
    name_to_busstopid = {stop.name: stop.busstopID for stop in hof.stopreporter}
    name_stopid_to_busstopid = {(stop.name, getattr(stop, '_source_stop_id', None)): stop.busstopID for stop in hof.stopreporter}

    def build_stop_names_for_view(view: RouteView, include_phth: bool, is_dir2: bool = False) -> tuple[list[str], list[str]]:
        """Build stop names and IDs for a single view with autoskip/PHTH/ordinary expansion (Issue #2, #3)."""
        stop_names = []
        stop_ids = []
        view_stop_lookup = {stop.stop_id: stop for stop in view.stops + view.control_stops}

        for seq in view.sequences:
            if seq.record_kind not in ("stop", "annotation"):
                continue
            stop = view_stop_lookup.get(seq.stop_id)
            if stop:
                # Use naming module for lossless runtime identity (Task 4)
                source_name = naming.source_name(stop.name_en, stop.stop_id)
                runtime_name = naming.runtime_name(source_name)
                eng_display = naming.hof_display(stop.name_en or stop.name_tc or stop.stop_id)

                dir1_seq, dir2_seq = occurrence_pairs[(2 if is_dir2 else 1, seq.stop_id, seq.sequence)]

                # Autoskip entry: _<name> - use occurrence-specific UUID
                autoskip_name = f"_{runtime_name}"
                stop_names.append(autoskip_name)
                # Generate the UUID the same way as stopreporter creation
                autoskip_uuid = generate_busstop_uuid(
                    name=autoskip_name,
                    eng_display=eng_display,
                    salt=_stop_salt(salt_scope, stop.stop_id, "autoskip", dir1_seq, dir2_seq)
                )
                stop_ids.append(autoskip_uuid)

                # PHTH entry if required (Issue #2)
                if include_phth and stop.audio_pth:
                    phth_name = "_PleaseHoldTheHandrail_HKBTS_KMB"
                    stop_names.append(phth_name)
                    stop_ids.append(name_to_busstopid[phth_name])

                # Ordinary entry: <name> - use occurrence-specific UUID
                stop_names.append(runtime_name)
                ordinary_uuid = generate_busstop_uuid(
                    name=runtime_name,
                    eng_display=eng_display,
                    salt=_stop_salt(salt_scope, stop.stop_id, "ordinary", dir1_seq, dir2_seq)
                )
                stop_ids.append(ordinary_uuid)

        return stop_names, stop_ids

    # Build direction 1 (outbound) list
    stop_names_dir1, stop_ids_dir1 = build_stop_names_for_view(dir1_view, phth_required, is_dir2=False)

    # Add terminus records for direction 1 (Issue #9)
    for terminus_rec in termini:
        # Match terminus to direction 1 bound using exact bound suffix matching with Y/O/1 equivalence
        terminus_bound = terminus_rec.code.split("-")[-1] if "-" in terminus_rec.code else ""
        dir1_bound = dir1_view.selection.bound

        # Y/O/1 are equivalent, Z/I/2 are equivalent
        if ((terminus_bound in ("Y", "O", "1") and dir1_bound in ("Y", "O", "1")) or
            (terminus_bound in ("Z", "I", "2") and dir1_bound in ("Z", "I", "2"))):
            welcome_name = f"~{terminus_rec.route}_{terminus_rec.code}"
            thankyou_name = f"#{terminus_rec.route}_{terminus_rec.code}"
            stop_names_dir1.insert(0, welcome_name)
            stop_ids_dir1.insert(0, name_to_busstopid[welcome_name])
            stop_names_dir1.append(thankyou_name)
            stop_ids_dir1.append(name_to_busstopid[thankyou_name])

    # Build direction 2 list
    if dir2_view is not None:
        stop_names_dir2, stop_ids_dir2 = build_stop_names_for_view(dir2_view, phth_required, is_dir2=True)

        # Add terminus records for direction 2 (Issue #9)
        for terminus_rec in termini:
            terminus_bound = terminus_rec.code.split("-")[-1] if "-" in terminus_rec.code else ""
            dir2_bound = dir2_view.selection.bound

            # Y/O/1 are equivalent, Z/I/2 are equivalent
            if ((terminus_bound in ("Y", "O", "1") and dir2_bound in ("Y", "O", "1")) or
                (terminus_bound in ("Z", "I", "2") and dir2_bound in ("Z", "I", "2"))):
                welcome_name = f"~{terminus_rec.route}_{terminus_rec.code}"
                thankyou_name = f"#{terminus_rec.route}_{terminus_rec.code}"
                stop_names_dir2.insert(0, welcome_name)
                stop_ids_dir2.insert(0, name_to_busstopid[welcome_name])
                stop_names_dir2.append(thankyou_name)
                stop_ids_dir2.append(name_to_busstopid[thankyou_name])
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

    try:
        _validate_infosystem_references(
            hof,
            (
                ("direction 1", stop_names_dir1, stop_ids_dir1),
                ("direction 2", stop_names_dir2, stop_ids_dir2),
            ),
        )
    except HOFBuilderError:
        del hof.termini[termini_mark:]
        del hof.stopreporter[stopreporter_mark:]
        raise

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
            terminus_bound = terminus_rec.code.split("-")[-1] if "-" in terminus_rec.code else ""
            view_bound = view.selection.bound
            # Match using bound equivalence
            if ((terminus_bound in ("Y", "O", "1") and view_bound in ("Y", "O", "1")) or
                (terminus_bound in ("Z", "I", "2") and view_bound in ("Z", "I", "2"))):
                if terminus_rec.destination:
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

    # Try to get full fare as fallback for DDU prices
    full_fare_value = _get_full_fare(route_id, fare_dataset)
    reviewed_full_fare = _get_reviewed_price(reviewed_hof_values, "full_fare")
    if reviewed_full_fare is not None:
        full_fare_value = reviewed_full_fare

    # Map section counts to Y/Z based on bound, not dir1/dir2 order (Task 5)
    # sectiontimes_Y corresponds to Y/O/1 (outbound)
    # sectiontimes_Z corresponds to Z/I/2 (inbound)
    dir1_bound = dir1_view.selection.bound
    dir1_section_count = len(dir1_view.section_boundaries)
    
    # Determine which bound corresponds to Y (outbound) and Z (inbound)
    if dir1_bound in ("Y", "O", "1"):
        # dir1 is outbound (Y)
        sectiontimes_y = dir1_section_count
        if dir2_view is not None:
            sectiontimes_z = len(dir2_view.section_boundaries)
        else:
            # No opposite direction: leave Z unresolved (Task 5)
            sectiontimes_z = -1
    else:
        # dir1 is inbound (Z)
        sectiontimes_z = dir1_section_count
        if dir2_view is not None:
            sectiontimes_y = len(dir2_view.section_boundaries)
        else:
            # No opposite direction: leave Y unresolved (Task 5)
            sectiontimes_y = -1

    # DDU direction labels use the resolved terminal labels
    hof.add_ddu(
        RTNO=route_id,
        Outbound_dir=dir1_dest,
        Inbound_dir=dir2_dest,
        Outbound_price=full_fare_value if full_fare_value else -1.0,
        Inbound_price=full_fare_value if full_fare_value else -1.0,
        sectiontimes_Y=sectiontimes_y,
        sectiontimes_Z=sectiontimes_z
    )

    if full_fare_value is None:
        unresolved.append(UnresolvedField(
            field_name="full_fare",
            context=f"route {route_id}",
            reason="No fare data available for route",
            suggested_value="0.0"
        ))

    hof.add_infosystem(
        hasid=True,
        single_or_dual_dir=True,
        route=route_id,
        dir1=dir1_dest,
        dir2=dir2_dest,
        bustoplist1=stop_names_dir1,
        bustoplist2=stop_names_dir2,
        busstoplist1_ids=stop_ids_dir1,
        busstoplist2_ids=stop_ids_dir2
    )

    return UnresolvedHOFResult(
        hof=hof,
        unresolved=tuple(unresolved),
        warnings=tuple(warnings)
    )
