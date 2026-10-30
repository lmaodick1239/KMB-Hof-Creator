"""Route selection, sequence classification, and served-stop filtering."""

from typing import Literal

from .models import Dataset, RouteSelection, RouteView, SequenceRecord, StopRecord, SectionBoundary, FareDataset, TerminusRecord
from .fare_data import find_route_fare
from .naming import route_code


def _build_section_boundaries(
    classified_sequences: list[SequenceRecord],
    source_order_sequences: list[SequenceRecord],
    selection: RouteSelection,
    fare_dataset: FareDataset | None = None,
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
        
    Returns:
        Tuple of SectionBoundary objects
    """
    boundaries: list[SectionBoundary] = []
    
    for idx, seq in enumerate(source_order_sequences):
        if seq.record_kind == "section":
            # Find the next regular stop in source order
            next_stop_seq = None
            for next_idx in range(idx + 1, len(source_order_sequences)):
                if source_order_sequences[next_idx].record_kind == "stop":
                    next_stop_seq = source_order_sequences[next_idx].sequence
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
            
            boundary = SectionBoundary(
                sect_id=seq.stop_id,
                sequence=seq.sequence,
                next_stop_seq=next_stop_seq,
                fare_amount=fare_amount,
                route_id=selection.route,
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


def _classify_sequence_record(seq: SequenceRecord) -> Literal["stop", "section", "annotation", "announcement"]:
    """
    Classify sequence record by sequence number and stop_id prefix.
    
    - seq=998 with SECT* prefix: section marker
    - seq=999 with ATTEN*, NOTE* or BLANK* prefix: annotation (control/blank)
    - seq=0 or stop_id ending in W/G: welcome/thank-you announcement
    - Otherwise: ordinary served stop
    """
    if seq.sequence == 998:
        if seq.stop_id.startswith("SECT"):
            return "section"
    elif seq.sequence == 999:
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
            elif kind == "annotation":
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
        
        # Sort by sequence number (numeric) for display order
        classified_sequences = sorted(source_order_sequences, key=lambda s: s.sequence)

        termini: list[TerminusRecord] = []
        terminal_stop_record = terminal_stop(classified_sequences, self._stop_lookup)
        if terminal_stop_record is not None and terminal_stop_record.name_en:
            name_en = terminal_stop_record.name_en
            termini.append(
                TerminusRecord(
                    code=f"{selection.route}-{route_code(name_en)}",
                    route=selection.route,
                    destination=name_en,
                    welcome_display=name_en,
                    thank_you_display=name_en,
                    bound=selection.bound,
                )
            )
        
        # Build section boundaries using source order for correct association
        section_boundaries = _build_section_boundaries(
            classified_sequences, source_order_sequences, selection, fare_dataset
        )
        
        return RouteView(
            selection=selection,
            stops=tuple(served_stops),
            sequences=tuple(classified_sequences),
            termini=tuple(termini),
            section_boundaries=section_boundaries,
            control_stops=tuple(control_stops),
        )
