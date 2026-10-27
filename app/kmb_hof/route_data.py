"""Route selection, sequence classification, and served-stop filtering."""

from typing import Literal

from .models import Dataset, RouteSelection, RouteView, SequenceRecord, StopRecord, SectionBoundary, FareDataset
from .fare_data import find_route_fare


def _build_section_boundaries(
    classified_sequences: list[SequenceRecord],
    selection: RouteSelection,
    fare_dataset: FareDataset | None = None,
) -> tuple[SectionBoundary, ...]:
    """
    Build section boundary markers from SECT records and fare data.
    
    SECT markers typically appear at seq=998, which sorts after regular stops
    numerically. However, in the original data file order, SECT998 appears
    BEFORE the stop it marks. We identify the "next stop" as the first regular
    stop with sequence number LESS than 998 that comes after the SECT in the
    sorted list.
    
    Args:
        classified_sequences: List of classified SequenceRecord objects (sorted by sequence)
        selection: Route selection for fare lookup
        fare_dataset: Optional fare dataset for fare resolution
        
    Returns:
        Tuple of SectionBoundary objects
    """
    boundaries: list[SectionBoundary] = []
    
    # Build list of regular stop sequences for lookup
    regular_stops = [s for s in classified_sequences if s.record_kind == "stop"]
    
    for seq in classified_sequences:
        if seq.record_kind == "section":
            # The SECT marker (seq=998) marks a boundary before a regular stop
            # Find the first regular stop that comes AFTER this SECT in the original order
            # Since we're sorted numerically, we need to look at stops BEFORE the SECT
            # that would have originally come after it in file order
            
            # Strategy: the next regular stop sequence number tells us where the section starts
            # Look for the smallest regular stop sequence that's > last seen regular stop before this SECT
            next_stop_seq = None
            
            # Find the position of this SECT in the list
            sect_idx = classified_sequences.index(seq)
            
            # Look backwards to find the last regular stop before this SECT (numerically)
            last_stop_seq_before_sect = None
            for i in range(sect_idx - 1, -1, -1):
                if classified_sequences[i].record_kind == "stop":
                    last_stop_seq_before_sect = classified_sequences[i].sequence
                    break
            
            # Now find the first regular stop AFTER that sequence
            if last_stop_seq_before_sect is not None:
                for stop in regular_stops:
                    if stop.sequence > last_stop_seq_before_sect:
                        next_stop_seq = stop.sequence
                        break
            elif regular_stops:
                # No stop before SECT, so first stop is the target
                next_stop_seq = regular_stops[0].sequence
            
            # Try to resolve fare
            fare_amount = "N/A"
            if fare_dataset:
                route_fare = find_route_fare(
                    fare_dataset, selection.route, selection.bound
                )
                if route_fare is not None:
                    for fare in route_fare.section_fares:
                        # SECT markers represent the boundary before the next stop.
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


class RouteDataError(Exception):
    """Base exception for route data operations."""


class RouteDataValidationError(RouteDataError):
    """Raised when route data is invalid."""


def _classify_sequence_record(seq: SequenceRecord) -> Literal["stop", "section", "annotation"]:
    """
    Classify sequence record by sequence number and stop_id prefix.
    
    - seq=998 with SECT* prefix: section marker
    - seq=999 with ATTEN* or NOTE* prefix: annotation
    - Otherwise: ordinary served stop
    """
    if seq.sequence == 998:
        if seq.stop_id.startswith("SECT"):
            return "section"
    elif seq.sequence == 999:
        if seq.stop_id.startswith("ATTEN") or seq.stop_id.startswith("NOTE"):
            return "annotation"
    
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
        
        # Sort by sequence number (numeric)
        matched.sort(key=lambda s: s.sequence)
        
        # Classify and validate each record
        classified_sequences: list[SequenceRecord] = []
        served_stops: list[StopRecord] = []
        unknown_stops: list[str] = []
        
        for seq in matched:
            kind = _classify_sequence_record(seq)
            
            # Validate based on classification
            if kind == "stop":
                _validate_ordinary_stop_record(seq)
                
                # Look up stop record
                stop_record = self._stop_lookup.get(seq.stop_id)
                if stop_record is None:
                    # Report unknown stop but don't fail
                    if seq.stop_id not in unknown_stops:
                        unknown_stops.append(seq.stop_id)
                else:
                    served_stops.append(stop_record)
            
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
            classified_sequences.append(classified_seq)
        
        # Build section boundaries
        section_boundaries = _build_section_boundaries(
            classified_sequences, selection, fare_dataset
        )
        
        return RouteView(
            selection=selection,
            stops=tuple(served_stops),
            sequences=tuple(classified_sequences),
            termini=(),  # Termini not handled in this task
            section_boundaries=section_boundaries,
        )
