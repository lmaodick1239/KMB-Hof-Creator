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


def _is_announcement_sequence(sequence) -> bool:
    """Return whether a sequence row is a route welcome/thank-you record."""
    return sequence.sequence == 0 or sequence.stop_id.endswith(("W", "G"))


def _hof_display(text: str) -> str:
    """Use HOF's @ separator for scrolling display segments."""
    return text.replace("|", "@").replace(">", "@")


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
    fare_dataset: FareDataset | None
) -> float | None:
    """
    Find exact fare price from FareDataset for given route_seq and on/off sequence.
    
    Args:
        route_id: Route identifier
        route_seq: Route sequence (1 for Y/O/outbound, 2 for Z/I/inbound)
        on_seq: Boarding sequence position
        off_seq: Alighting sequence position
        fare_dataset: Fare dataset to search
    
    Returns None if no match found or fare_dataset not provided.
    """
    if fare_dataset is None:
        return None
    
    # Find route in fare dataset
    route_fare = find_route_fare(fare_dataset, route_id)
    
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


def _resolve_fares_for_stop(
    route_id: str,
    stop_id: str,
    dir1_view: RouteView,
    dir2_view: RouteView | None,
    fare_dataset: FareDataset | None,
    supplemental_fares_dir1: dict[str, float],
    supplemental_fares_dir2: dict[str, float],
) -> tuple[float, float]:
    """
    Resolve section fares for a stop in both directions.
    
    Args:
        route_id: Route identifier
        stop_id: Stop identifier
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
    
    # Build sequence lookups for both views
    dir1_sequences = {
        seq.stop_id: seq.sequence
        for seq in dir1_view.sequences
        if seq.record_kind == "stop"
    }
    
    dir2_sequences = {}
    if dir2_view is not None:
        dir2_sequences = {
            seq.stop_id: seq.sequence
            for seq in dir2_view.sequences
            if seq.record_kind == "stop"
        }
    
    # Find first and last sequences for each direction
    dir1_served = [seq.sequence for seq in dir1_view.sequences if seq.record_kind == "stop"]
    dir1_first_seq = min(dir1_served) if dir1_served else 1
    dir1_last_seq = max(dir1_served) if dir1_served else 1
    
    dir2_first_seq = 1
    dir2_last_seq = 1
    if dir2_view is not None:
        dir2_served = [seq.sequence for seq in dir2_view.sequences if seq.record_kind == "stop"]
        dir2_first_seq = min(dir2_served) if dir2_served else 1
        dir2_last_seq = max(dir2_served) if dir2_served else 1
    
    # Resolve outbound fare (direction 1, route_seq=1)
    if stop_id in dir1_sequences:
        current_seq = dir1_sequences[stop_id]
        outbound_price = _find_fare_price(
            route_id=route_id,
            route_seq=1,  # Y/O/1 direction uses route_seq=1
            on_seq=current_seq,
            off_seq=dir1_last_seq,
            fare_dataset=fare_dataset
        )
        if outbound_price is not None:
            outbound_fare = outbound_price
    
    # Apply supplemental fare override for direction 1
    if stop_id in supplemental_fares_dir1:
        outbound_fare = supplemental_fares_dir1[stop_id]
    
    # Resolve inbound fare (direction 2, route_seq=2)
    if dir2_view is not None and stop_id in dir2_sequences:
        current_seq = dir2_sequences[stop_id]
        inbound_price = _find_fare_price(
            route_id=route_id,
            route_seq=2,  # Z/I/2 direction uses route_seq=2
            on_seq=current_seq,
            off_seq=dir2_last_seq,
            fare_dataset=fare_dataset
        )
        if inbound_price is not None:
            inbound_fare = inbound_price
    
    # Apply supplemental fare override for direction 2
    if stop_id in supplemental_fares_dir2:
        inbound_fare = supplemental_fares_dir2[stop_id]
    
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
    
    # Create or reuse HOF object
    if hof is None:
        route_str = f"{route_view.selection.route}-{route_view.selection.bound}"
        hof_name = name if name is not None else route_str
        hof = create_hof(hof_type=display_system, name=hof_name, servicetrip=servicetrip)
    
    # Build stop_id to StopRecord lookup for both views
    stop_lookup = {stop.stop_id: stop for stop in route_view.stops}
    if opposite_view is not None:
        stop_lookup.update({stop.stop_id: stop for stop in opposite_view.stops})
    
    # Build supplemental fares for direction 1
    dir1_served_stops = [
        (seq, {s.stop_id: s for s in dir1_view.stops}[seq.stop_id])
        for seq in dir1_view.sequences
        if seq.record_kind == "stop" and not _is_announcement_sequence(seq)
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
            for index, fare in enumerate(supplemental_entry_dir1.fares):
                if index >= len(dir1_served_stops) - 1:
                    break
                try:
                    supplemental_fares_dir1[dir1_served_stops[index][1].stop_id] = float(fare)
                except (TypeError, ValueError):
                    continue
    
    # Build supplemental fares for direction 2
    supplemental_fares_dir2: dict[str, float] = {}
    if dir2_view is not None and route_fare_list is not None:
        dir2_served_stops = [
            (seq, {s.stop_id: s for s in dir2_view.stops}[seq.stop_id])
            for seq in dir2_view.sequences
            if seq.record_kind == "stop" and not _is_announcement_sequence(seq)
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
                for index, fare in enumerate(supplemental_entry_dir2.fares):
                    if index >= len(dir2_served_stops) - 1:
                        break
                    try:
                        supplemental_fares_dir2[dir2_served_stops[index][1].stop_id] = float(fare)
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
    
    # Collect all unique stops from both directions for stopreporter creation
    # We need to create stopreporter records for stops that appear in either direction
    all_stop_ids = set()
    for seq in dir1_view.sequences:
        if seq.record_kind == "stop" and not _is_announcement_sequence(seq):
            all_stop_ids.add(seq.stop_id)
    if dir2_view is not None:
        for seq in dir2_view.sequences:
            if seq.record_kind == "stop" and not _is_announcement_sequence(seq):
                all_stop_ids.add(seq.stop_id)
    
    # Add stopreporter records for each unique stop
    # Create both autoskip (_name) and ordinary (name) variants
    for stop_id in sorted(all_stop_ids):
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
        
        # Resolve fares for both directions using the helper
        outbound_fare, inbound_fare = _resolve_fares_for_stop(
            route_id=route_view.selection.route,
            stop_id=stop_id,
            dir1_view=dir1_view,
            dir2_view=dir2_view,
            fare_dataset=fare_dataset,
            supplemental_fares_dir1=supplemental_fares_dir1,
            supplemental_fares_dir2=supplemental_fares_dir2,
        )
        
        # Use normalized name for runtime asset lookups with stop_id fallback
        runtime_name = safe_normalize_output_name(stop.name_en or stop.stop_id, stop.stop_id)
        eng_display = _hof_display(stop.name_en or stop.name_tc or stop.stop_id)
        
        # Create autoskip variant first: _<name>
        autoskip_name = f"_{runtime_name}"
        autoskip_uuid = generate_busstop_uuid(
            name=autoskip_name,
            eng_display=eng_display,
            salt=f"{stop.stop_id}_autoskip"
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
            salt=f"{stop.stop_id}_ordinary"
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
            salt=f"welcome_{terminus_code}"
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
            salt=f"thankyou_{terminus_code}"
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
    
    def build_stop_names_for_view(view: RouteView) -> tuple[list[str], list[str]]:
        """Build stop names and IDs for a single view."""
        stop_names = []
        stop_ids = []
        view_stop_lookup = {stop.stop_id: stop for stop in view.stops}
        
        for seq in view.sequences:
            if seq.record_kind != "stop" or _is_announcement_sequence(seq):
                continue
            stop = view_stop_lookup.get(seq.stop_id)
            if stop:
                stop_names.append(
                    safe_normalize_output_name(stop.name_en or stop.stop_id, stop.stop_id)
                )
                stop_ids.append(seq.stop_id)
        
        return stop_names, stop_ids
    
    # Build direction 1 (outbound) list
    stop_names_dir1, stop_ids_dir1 = build_stop_names_for_view(dir1_view)
    
    # Add terminus records for direction 1
    for terminus_rec in termini:
        # Match terminus to direction 1 bound
        if terminus_rec.code.endswith(("-Y", "-O", "-1")) or dir1_view.selection.bound in terminus_rec.code:
            stop_names_dir1.insert(0, f"~{terminus_rec.route}_{terminus_rec.code}")
            stop_names_dir1.append(f"#{terminus_rec.route}_{terminus_rec.code}")
    
    # Build direction 2 list
    if dir2_view is not None:
        stop_names_dir2, stop_ids_dir2 = build_stop_names_for_view(dir2_view)
        
        # Add terminus records for direction 2
        for terminus_rec in termini:
            if terminus_rec.code.endswith(("-Z", "-I", "-2")) or dir2_view.selection.bound in terminus_rec.code:
                stop_names_dir2.insert(0, f"~{terminus_rec.route}_{terminus_rec.code}")
                stop_names_dir2.append(f"#{terminus_rec.route}_{terminus_rec.code}")
    else:
        # Single direction: reverse dir1 for legacy behavior
        stop_names_dir2 = list(reversed(stop_names_dir1))
        stop_ids_dir2 = list(reversed(stop_ids_dir1))
    
    # Get terminus destinations based on normalized directions
    dir1_dest = dir1_view.selection.bound if dir1_view else "Outbound"
    dir2_dest = dir2_view.selection.bound if dir2_view else "Inbound"
    
    # Override with actual terminus destinations if available
    for terminus_rec in termini:
        if terminus_rec.code.endswith(("-Y", "-O", "-1")):
            dir1_dest = terminus_rec.destination
        elif terminus_rec.code.endswith(("-Z", "-I", "-2")):
            dir2_dest = terminus_rec.destination
    
    # Add DDU record for route
    route_id = route_view.selection.route
    
    # Try to get full fare as fallback for DDU prices
    full_fare_value = _get_full_fare(route_id, fare_dataset)
    reviewed_full_fare = _get_reviewed_price(reviewed_hof_values, "full_fare")
    if reviewed_full_fare is not None:
        full_fare_value = reviewed_full_fare
    
    # Count stops for section times (use dir1_view for count)
    route_fare = find_route_fare(fare_dataset, route_id)
    section_count = len(dir1_view.section_boundaries)
    
    # DDU direction labels use the terminus destinations directly
    hof.add_ddu(
        RTNO=route_id,
        Outbound_dir=dir1_dest,
        Inbound_dir=dir2_dest,
        Outbound_price=full_fare_value if full_fare_value else -1.0,
        Inbound_price=full_fare_value if full_fare_value else -1.0,
        sectiontimes_Y=section_count,
        sectiontimes_Z=section_count
    )
    
    if full_fare_value is None:
        unresolved.append(UnresolvedField(
            field_name="full_fare",
            context=f"route {route_id}",
            reason="No fare data available for route",
            suggested_value="0.0"
        ))
    
    # Add infosystem record
    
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
