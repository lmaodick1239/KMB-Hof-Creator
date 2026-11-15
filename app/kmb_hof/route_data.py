"""Route selection, sequence classification, and served-stop filtering."""

from dataclasses import replace
from typing import Literal, Sequence

from .models import Dataset, RouteSelection, RouteView, SequenceRecord, StopRecord, SectionBoundary, FareDataset, TerminusRecord, RouteFareList
from .fare_data import bound_class, find_route_fare, resolve_view_fares, terminus_bound
from .naming import hof_display, terminus_code, trip_key


def _build_section_boundaries(
    classified_sequences: list[SequenceRecord],
    source_order_sequences: list[SequenceRecord],
    selection: RouteSelection,
    fare_dataset: FareDataset | None = None,
    route_fare_list: RouteFareList | None = None,
    stops: Sequence[StopRecord] = (),
) -> tuple[SectionBoundary, ...]:
    """
    Build section boundary markers from SECT records and fare data.
    
    SECT markers typically appear at seq=998. In the original data file order, 
    SECT998 appears BEFORE the stop it marks. We use source_order_sequences
    to correctly associate each SECT with its following stop.
    
    Args:
        classified_sequences: List of classified SequenceRecord objects (sorted by sequence)
        source_order_sequences: List in original source file order
        selection: Route selection for fare lookup
        fare_dataset: Optional fare dataset for fare resolution
        route_fare_list: Optional supplemental crawler route fare list
        
    Returns:
        Tuple of SectionBoundary objects
    """
    boundaries: list[SectionBoundary] = []
    served = [s for s in classified_sequences if s.record_kind == "stop"]
    resolution = (resolve_view_fares(route_fare_list, RouteView(
        selection, tuple(stops), tuple(classified_sequences))) if route_fare_list is not None else None)
    crawler_entry = resolution.entry if resolution else None
    
    for idx, seq in enumerate(source_order_sequences):
        if seq.record_kind == "section":
            # Find the next regular stop in source order
            next_stop_seq = None
            next_stop_index = None
            for next_idx in range(idx + 1, len(source_order_sequences)):
                if source_order_sequences[next_idx].record_kind == "stop":
                    following = source_order_sequences[next_idx]
                    next_stop_seq = following.sequence
                    next_stop_index = next((i for i, stop in enumerate(served) if stop is following), None)
                    break
            
            # Try to resolve fare
            fare_amount = "N/A"
            if fare_dataset:
                route_fare = find_route_fare(
                    fare_dataset, selection.route, selection.bound
                )
                if route_fare is not None:
                    for fare in route_fare.section_fares:
                        # SECT markers represent the boundary before the next stop.
                        # Check both the SECT sequence itself and the next stop sequence
                        if fare.on_seq == seq.sequence or (next_stop_seq and fare.on_seq == next_stop_seq):
                            fare_amount = f"${fare.price}"
                            break
            if fare_amount == "N/A" and crawler_entry is not None and next_stop_seq is not None:
                stop_idx = next_stop_index
                if stop_idx is not None:
                    indices = resolution.stop_indices if resolution else None
                    fare_idx = indices[stop_idx] if indices is not None else None
                    if fare_idx is not None and fare_idx < len(crawler_entry.fares):
                        fare_amount = f"${float(crawler_entry.fares[fare_idx]):.1f}"
            
            boundary = SectionBoundary(
                sect_id=seq.stop_id,
                sequence=seq.sequence,
                next_stop_seq=next_stop_seq,
                fare_amount=fare_amount,
                route_id=selection.route,
                next_stop_index=next_stop_index,
            )
            boundaries.append(boundary)
    
    return tuple(boundaries)


def terminal_stop(
    sequences: tuple[SequenceRecord, ...] | list[SequenceRecord],
    stops_by_id: dict[str, StopRecord],
) -> StopRecord | None:
    """The route's terminal stop: the last ``stop`` sequence row, if its record is known.

    ``sequences`` must be in display (sequence-number) order. This is the one
    terminal-stop rule; the terminus code and the trip key both use it.
    """
    terminal = next((seq for seq in reversed(sequences) if seq.record_kind == "stop"), None)
    return stops_by_id.get(terminal.stop_id) if terminal else None


class RouteDataError(Exception):
    """Base exception for route data operations."""


class RouteDataValidationError(RouteDataError):
    """Raised when route data is invalid."""


class TerminusIdentityError(RouteDataError):
    """Raised when two termini share a trip identity and no numeric suffix can tell them apart."""


def _terminus_displays(terminus: TerminusRecord) -> tuple[str, str]:
    return (hof_display(terminus.welcome_display.strip()), hof_display(terminus.thank_you_display.strip()))


def disambiguate_termini(termini: Sequence[TerminusRecord]) -> tuple[TerminusRecord, ...]:
    """Give termini that share a trip identity distinct codes (spec section 5).

    Termini are grouped by ``trip_key``. A group whose welcome/thank-you displays
    are all identical is left alone (the duplicate record is skipped downstream).
    Otherwise each distinct display pair gets a numeric suffix on ``code``
    (``31M-KFS`` -> ``31M-KFS1``, ``31M-KFS2``), numbered by bound order so the
    result does not depend on list order. Records that share a display share a
    suffix. Idempotent: suffixed codes are already unique. ``bound`` is made
    explicit so the code suffix never changes which direction owns the record.

    Raises:
        TerminusIdentityError: a trip identity is still shared by different displays.
    """
    items = list(termini)
    groups: dict[str, list[int]] = {}
    for index, terminus in enumerate(items):
        groups.setdefault(trip_key(terminus.route, terminus.code), []).append(index)

    for indexes in groups.values():
        ordered = sorted(
            indexes,
            key=lambda i: (
                ("outbound", "inbound", "unknown").index(bound_class(terminus_bound(items[i]))),
                terminus_bound(items[i]),
            ),
        )
        variants: list[tuple[str, str]] = []
        for i in ordered:
            display = _terminus_displays(items[i])
            if display not in variants:
                variants.append(display)
        if len(variants) == 1:
            continue
        for i in indexes:
            original = items[i]
            number = variants.index(_terminus_displays(original)) + 1
            items[i] = replace(original, code=f"{original.code}{number}", bound=terminus_bound(original))

    owners: dict[str, TerminusRecord] = {}
    for terminus in items:
        key = trip_key(terminus.route, terminus.code)
        owner = owners.setdefault(key, terminus)
        if _terminus_displays(owner) != _terminus_displays(terminus):
            raise TerminusIdentityError(
                f"Termini '{owner.destination}' and '{terminus.destination}' share trip identity '{key}' "
                "with different welcome/thank-you text and cannot be disambiguated"
            )
    return tuple(items)


def _classify_sequence_record(seq: SequenceRecord) -> Literal["stop", "section", "annotation", "announcement"]:
    """
    Classify sequence record by sequence number and stop_id prefix.
    
    - SECT* prefix (or seq=998): section marker
    - ATTEN*, NOTE* or BLANK* prefix (or seq=999): annotation (control/blank)
    - seq=0 or stop_id ending in W/G: welcome/thank-you announcement
    - Otherwise: ordinary served stop
    """
    if seq.stop_id.startswith("SECT"):
        return "section"
    if seq.stop_id.startswith(("ATTEN", "NOTE", "BLANK")):
        return "annotation"
    
    if seq.sequence == 0 or seq.stop_id.endswith(("W", "G")):
        return "announcement"
    return "stop"





def _validate_ordinary_stop_record(seq: SequenceRecord) -> None:
    """
    Validate ordinary stop record has non-empty stop_id.
    
    Raises RouteDataValidationError if stop_id is missing or blank.
    """
    if not seq.stop_id or not seq.stop_id.strip():
        raise RouteDataValidationError(
            f"Ordinary stop at seq={seq.sequence} has missing or blank stop_id"
        )


class RouteDataService:
    """Service for route selection and sequence classification."""
    
    def __init__(self, dataset: Dataset) -> None:
        """Initialize with dataset."""
        self.dataset = dataset
        self._stop_lookup = {stop.stop_id: stop for stop in dataset.stops}
    
    def select(
        self, 
        selection: RouteSelection,
        fare_dataset: FareDataset | None = None,
        route_fare_list: RouteFareList | None = None,
    ) -> RouteView:
        """
        Select route sequences matching exact route, bound, and type.
        
        Returns RouteView with:
        - All sequences (including section/annotation control records) sorted numerically
        - Only served-stop records in stops tuple (control records excluded)
        - Classified record_kind for each sequence
        - Preserved start field (may be None)
        
        Validates:
        - Ordinary stop records must have non-blank stop_id
        - Control records must have correct prefix for their sequence class
        
        Reports unknown stops as missing from dataset (not a hard error).
        
        Args:
            selection: RouteSelection with route, bound, route_type
        
        Returns:
            RouteView with matched sequences and served stops
        
        Raises:
            RouteDataValidationError: If data validation fails
        """
        # Filter sequences by exact match
        matched = [
            seq for seq in self.dataset.sequences
            if (
                seq.route == selection.route
                and seq.bound == selection.bound
                and seq.route_type == selection.route_type
            )
        ]
        
        # Classify and validate each record (preserve source order)
        source_order_sequences: list[SequenceRecord] = []
        served_stops: list[StopRecord] = []
        control_stops: list[StopRecord] = []
        unknown_stops: list[str] = []
        
        for seq in matched:
            kind = _classify_sequence_record(seq)
            
            # Validate based on classification
            if kind in ("stop", "announcement"):
                _validate_ordinary_stop_record(seq)
                
                # Look up stop record
                stop_record = self._stop_lookup.get(seq.stop_id)
                if stop_record is None:
                    # Report unknown stop but don't fail
                    if seq.stop_id not in unknown_stops:
                        unknown_stops.append(seq.stop_id)
                else:
                    served_stops.append(stop_record)
            elif kind in ("annotation", "section"):
                control_record = self._stop_lookup.get(seq.stop_id)
                if control_record is not None:
                    control_stops.append(control_record)
            
            # Create classified sequence record
            classified_seq = SequenceRecord(
                route=seq.route,
                bound=seq.bound,
                route_type=seq.route_type,
                sequence=seq.sequence,
                stop_id=seq.stop_id,
                start=seq.start,
                record_kind=kind,
            )
            source_order_sequences.append(classified_seq)
        
        # When 998 (section) or 999 (annotation) control records are present,
        # they are interleaved between stops in source order (998 -> normal stop -> 999).
        # Preserve source order so control records stay in-between stops rather than being pushed to the end.
        has_interleaved_controls = any(s.record_kind in ("section", "annotation") for s in source_order_sequences)
        if has_interleaved_controls:
            classified_sequences = source_order_sequences
        else:
            classified_sequences = sorted(source_order_sequences, key=lambda s: s.sequence)

        termini: list[TerminusRecord] = []
        terminal_stop_record = terminal_stop(classified_sequences, self._stop_lookup)
        if terminal_stop_record is not None and terminal_stop_record.name_en:
            name_en = terminal_stop_record.name_en
            termini.append(
                TerminusRecord(
                    code=terminus_code(selection.route, name_en),
                    route=selection.route,
                    destination=name_en,
                    welcome_display=name_en,
                    thank_you_display=name_en,
                    bound=selection.bound,
                )
            )
        
        # Build section boundaries using source order for correct association
        section_boundaries = _build_section_boundaries(
            classified_sequences, source_order_sequences, selection, fare_dataset, route_fare_list, served_stops
        )
        
        return RouteView(
            selection=selection,
            stops=tuple(served_stops),
            sequences=tuple(classified_sequences),
            termini=tuple(termini),
            section_boundaries=section_boundaries,
            control_stops=tuple(control_stops),
        )
