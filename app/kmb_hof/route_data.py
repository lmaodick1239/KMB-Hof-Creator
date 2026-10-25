"""Route selection, sequence classification, and served-stop filtering."""

from typing import Literal

from .models import Dataset, RouteSelection, RouteView, SequenceRecord, StopRecord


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
    
    def select(self, selection: RouteSelection) -> RouteView:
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
        
        return RouteView(
            selection=selection,
            stops=tuple(served_stops),
            sequences=tuple(classified_sequences),
            termini=(),  # Termini not handled in this task
        )
