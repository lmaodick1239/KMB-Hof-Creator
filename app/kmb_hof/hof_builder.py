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
    on_seq: int,
    off_seq: int,
    fare_dataset: FareDataset | None
) -> float | None:
    """
    Find exact fare price from FareDataset for given on/off sequence.
    
    Returns None if no match found or fare_dataset not provided.
    """
    if fare_dataset is None:
        return None
    
    # Find route in fare dataset
    route_fare = find_route_fare(fare_dataset, route_id)
    
    if route_fare is None:
        return None
    
    # Find section fare matching on_seq and off_seq
    for section in route_fare.section_fares:
        if section.on_seq == on_seq and section.off_seq == off_seq:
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


def build_hof_from_route(
    route_view: RouteView,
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
    
    # Create or reuse HOF object
    if hof is None:
        route_str = f"{route_view.selection.route}-{route_view.selection.bound}"
        hof_name = name if name is not None else route_str
        hof = create_hof(hof_type=display_system, name=hof_name, servicetrip=servicetrip)
    
    # Build stop_id to StopRecord lookup
    stop_lookup = {stop.stop_id: stop for stop in route_view.stops}
    
    # Build sequence position lookup for fare mapping
    # Maps stop_id to sequence number for served stops only
    stop_sequences = {
        seq.stop_id: seq.sequence
        for seq in route_view.sequences
        if seq.record_kind == "stop"
    }
    
    # Find first and last stop sequences for fare lookups
    served_sequences = [
        seq.sequence for seq in route_view.sequences
        if seq.record_kind == "stop"
    ]
    first_seq = min(served_sequences) if served_sequences else 1
    last_seq = max(served_sequences) if served_sequences else 1

    served_stops = [
        (seq, stop_lookup[seq.stop_id])
        for seq in route_view.sequences
        if seq.record_kind == "stop" and not _is_announcement_sequence(seq)
        and seq.stop_id in stop_lookup
    ]
    supplemental_entry = None
    if route_fare_list is not None and served_stops:
        supplemental_entry = find_route_fare_list_entry(
            route_fare_list,
            route_view.selection.route,
            route_view.selection.bound,
            origin=served_stops[0][1].name_en,
            destination=served_stops[-1][1].name_en,
        )
    supplemental_fares: dict[str, float] = {}
    if supplemental_entry is not None:
        for index, fare in enumerate(supplemental_entry.fares):
            if index >= len(served_stops) - 1:
                break
            try:
                supplemental_fares[served_stops[index][1].stop_id] = float(fare)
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
    
    # Add stopreporter records for each served stop
    for seq_idx, seq in enumerate(route_view.sequences):
        if seq.record_kind != "stop":
            continue

        # Route announcement records are emitted once as synthetic welcome/
        # thank-you records below, rather than duplicated as ordinary stops.
        if _is_announcement_sequence(seq):
            continue
        
        stop = stop_lookup.get(seq.stop_id)
        if stop is None:
            warnings.append(f"Stop {seq.stop_id} at seq={seq.sequence} not found in dataset")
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
        
        # Derive exact section fares from FareDataset
        outbound_fare = -1.0
        inbound_fare = -1.0
        
        if fare_dataset and seq.stop_id in stop_sequences:
            current_seq = stop_sequences[seq.stop_id]
            
            # Outbound: fare from current stop to last stop
            outbound_price = _find_fare_price(
                route_id=route_view.selection.route,
                on_seq=current_seq,
                off_seq=last_seq,
                fare_dataset=fare_dataset
            )
            if outbound_price is not None:
                outbound_fare = outbound_price
            else:
                # Track unresolved if we have fare data but no match
                unresolved.append(UnresolvedField(
                    field_name="Outbound_sectionfare",
                    context=f"stop {stop.stop_id} ({stop.name_en})",
                    reason=f"No fare record for seq {current_seq} to {last_seq}",
                    suggested_value="0.0"
                ))

        if fare_dataset and seq.stop_id in stop_sequences:
            # Inbound: fare from first stop to current stop (reverse direction)
            inbound_price = _find_fare_price(
                route_id=route_view.selection.route,
                on_seq=first_seq,
                off_seq=current_seq,
                fare_dataset=fare_dataset
            )
            if inbound_price is not None:
                inbound_fare = inbound_price
            else:
                # Track unresolved if we have fare data but no match
                unresolved.append(UnresolvedField(
                    field_name="Inbound_sectionfare",
                    context=f"stop {stop.stop_id} ({stop.name_en})",
                    reason=f"No fare record for seq {first_seq} to {current_seq}",
                    suggested_value="0.0"
                ))
        elif fare_dataset:
            # Have fare dataset but stop not in sequences (shouldn't happen)
            unresolved.append(UnresolvedField(
                field_name="section_fare",
                context=f"stop {stop.stop_id}",
                reason="Stop sequence position not found",
                suggested_value="0.0"
            ))

        if supplemental_entry is not None:
            if route_view.selection.bound == "O":
                outbound_fare = supplemental_fares.get(seq.stop_id, -1.0)
                inbound_fare = -1.0
            elif route_view.selection.bound == "I":
                inbound_fare = supplemental_fares.get(seq.stop_id, -1.0)
                outbound_fare = -1.0
        
        # Add stopreporter through public API
        eng_display = _hof_display(stop.name_en or stop.name_tc or stop.stop_id)
        
        # Use normalized name for runtime asset lookups with stop_id fallback
        runtime_name = safe_normalize_output_name(stop.name_en or stop.stop_id, stop.stop_id)

        # Generate UUID for busstop ID with stop_id and sequence index as salt
        # This ensures duplicate stops (like in circular routes) get unique UUIDs
        busstop_uuid = generate_busstop_uuid(
            name=runtime_name,
            eng_display=eng_display,
            salt=f"{stop.stop_id}_{seq.sequence}"  # Use stop_id and sequence number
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
            provided_id=busstop_uuid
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
    
    # Add DDU record for route
    route_id = route_view.selection.route
    
    # Try to get full fare as fallback for DDU prices
    full_fare_value = _get_full_fare(route_id, fare_dataset)
    reviewed_full_fare = _get_reviewed_price(reviewed_hof_values, "full_fare")
    if reviewed_full_fare is not None:
        full_fare_value = reviewed_full_fare
    
    # Count stops for section times (simplified)
    route_fare = find_route_fare(fare_dataset, route_id)
    section_count = len(route_view.section_boundaries)
    
    hof.add_ddu(
        RTNO=route_id,
        Outbound_dir=f"{route_id} → Outbound",
        Inbound_dir=f"{route_id} ← Inbound",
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
    
    # Add infosystem records
    # Build stop name list for infosystem
    stop_names_y = []
    stop_names_z = []
    
    for seq in route_view.sequences:
        if seq.record_kind != "stop" or _is_announcement_sequence(seq):
            continue
        stop = stop_lookup.get(seq.stop_id)
        if stop:
            stop_names_y.append(
                safe_normalize_output_name(stop.name_en or stop.stop_id, stop.stop_id)
            )

    for terminus_rec in termini:
        stop_names_y.insert(0, f"~{terminus_rec.route}_{terminus_rec.code}")
        stop_names_y.append(f"#{terminus_rec.route}_{terminus_rec.code}")
    
    # For dual direction, reverse for Z direction
    stop_names_z = list(reversed(stop_names_y))
    
    # Get terminus destinations
    dir1_dest = "Outbound"
    dir2_dest = "Inbound"
    
    for terminus_rec in termini:
        if "-Y" in terminus_rec.code or terminus_rec.code.endswith("1"):
            dir1_dest = terminus_rec.destination
        elif "-Z" in terminus_rec.code or terminus_rec.code.endswith("2"):
            dir2_dest = terminus_rec.destination
    
    hof.add_infosystem(
        hasid=True,
        single_or_dual_dir=True,
        route=route_id,
        dir1=dir1_dest,
        dir2=dir2_dest,
        bustoplist1=stop_names_y,
        bustoplist2=stop_names_z,
        busstoplist1_ids=[s.stop_id for s in route_view.sequences if s.record_kind == "stop"],
        busstoplist2_ids=list(reversed([s.stop_id for s in route_view.sequences if s.record_kind == "stop"]))
    )
    
    return UnresolvedHOFResult(
        hof=hof,
        unresolved=tuple(unresolved),
        warnings=tuple(warnings)
    )
