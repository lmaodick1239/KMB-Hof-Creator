"""Tests for route selection, sequence classification, and served-stop filtering."""

import pytest

from app.kmb_hof.models import (
    Dataset, 
    RouteSelection, 
    SequenceRecord, 
    StopRecord,
    FareDataset,
    RouteFareRecord,
    FareRecord,
)
from app.kmb_hof.route_data import (
    RouteDataError,
    RouteDataService,
    RouteDataValidationError,
)


def test_exact_route_bound_type_matching():
    """Test route selection matches exact route, bound, and type."""
    stops = (
        StopRecord("S001", name_en="Central"),
        StopRecord("S002", name_en="Admiralty"),
    )
    sequences = (
        SequenceRecord("101R", "Y", "bus", 1, "S001"),
        SequenceRecord("101R", "Y", "bus", 2, "S002"),
        SequenceRecord("101R", "X", "bus", 1, "S001"),  # Different bound
        SequenceRecord("102", "Y", "bus", 1, "S001"),  # Different route
        SequenceRecord("101R", "Y", "tram", 1, "S001"),  # Different type
    )
    dataset = Dataset(stops=stops, sequences=sequences)
    service = RouteDataService(dataset)
    
    view = service.select(RouteSelection("101R", "Y", "bus"))
    
    assert len(view.sequences) == 2
    assert all(s.route == "101R" and s.bound == "Y" and s.route_type == "bus" 
              for s in view.sequences)


def test_route_selection_derives_hof_terminus_from_announcement_records():
    """A route view exposes terminal destination and announcement displays."""
    stops = (
        StopRecord("ORIGIN", name_tc="起點", name_en="Origin"),
        StopRecord("TERMINAL", name_tc="終點", name_en="Terminal"),
        StopRecord("WELCOME", name_tc="歡迎", name_en="WELCOME ONBOARD"),
        StopRecord("THANKYOU", name_tc="多謝", name_en="THANK YOU"),
    )
    sequences = (
        SequenceRecord("101", "Terminal", "正常", 0, "WELCOME", start="ORIGIN"),
        SequenceRecord("101", "Terminal", "正常", 1, "ORIGIN"),
        SequenceRecord("101", "Terminal", "正常", 2, "TERMINAL"),
        SequenceRecord("101", "Terminal", "正常", 3, "THANKYOU", start="TERMINAL"),
    )

    view = RouteDataService(Dataset(stops=stops, sequences=sequences)).select(
        RouteSelection("101", "Terminal", "正常")
    )

    assert len(view.termini) == 1
    assert view.termini[0].destination == "Terminal"
    assert view.termini[0].welcome_display == "WELCOME ONBOARD"
    assert view.termini[0].thank_you_display == "THANK YOU"


def test_numeric_sequence_ordering():
    """Test sequences are sorted numerically by sequence number."""
    stops = (
        StopRecord("S001", name_en="Stop1"),
        StopRecord("S002", name_en="Stop2"),
        StopRecord("S003", name_en="Stop3"),
    )
    sequences = (
        SequenceRecord("101R", "Y", "bus", 10, "S003"),
        SequenceRecord("101R", "Y", "bus", 2, "S002"),
        SequenceRecord("101R", "Y", "bus", 1, "S001"),
    )
    dataset = Dataset(stops=stops, sequences=sequences)
    service = RouteDataService(dataset)
    
    view = service.select(RouteSelection("101R", "Y", "bus"))
    
    assert [s.sequence for s in view.sequences] == [1, 2, 10]
    assert [s.stop_id for s in view.sequences] == ["S001", "S002", "S003"]


def test_section_marker_classification():
    """Test seq=998 with SECT* prefix is classified as section marker."""
    stops = (
        StopRecord("S001", name_en="Stop1"),
    )
    sequences = (
        SequenceRecord("101R", "Y", "bus", 1, "S001"),
        SequenceRecord("101R", "Y", "bus", 998, "SECT_ZONE1"),
    )
    dataset = Dataset(stops=stops, sequences=sequences)
    service = RouteDataService(dataset)
    
    view = service.select(RouteSelection("101R", "Y", "bus"))
    
    assert len(view.sequences) == 2
    assert view.sequences[0].record_kind == "stop"
    assert view.sequences[1].record_kind == "section"
    assert view.sequences[1].stop_id == "SECT_ZONE1"


def test_annotation_classification():
    """Test seq=999 with ATTEN*/NOTE* prefix is classified as annotation."""
    stops = (
        StopRecord("S001", name_en="Stop1"),
    )
    sequences = (
        SequenceRecord("101R", "Y", "bus", 1, "S001"),
        SequenceRecord("101R", "Y", "bus", 999, "ATTEN_DELAY"),
        SequenceRecord("101R", "Y", "bus", 999, "NOTE_CONSTRUCTION"),
    )
    dataset = Dataset(stops=stops, sequences=sequences)
    service = RouteDataService(dataset)
    
    view = service.select(RouteSelection("101R", "Y", "bus"))
    
    assert len(view.sequences) == 3
    assert view.sequences[0].record_kind == "stop"
    assert view.sequences[1].record_kind == "annotation"
    assert view.sequences[1].stop_id == "ATTEN_DELAY"
    assert view.sequences[2].record_kind == "annotation"
    assert view.sequences[2].stop_id == "NOTE_CONSTRUCTION"


def test_section_markers_excluded_from_served_stops():
    """Test section markers are not included in served-stop list."""
    stops = (
        StopRecord("S001", name_en="Stop1"),
        StopRecord("S002", name_en="Stop2"),
    )
    sequences = (
        SequenceRecord("101R", "Y", "bus", 1, "S001"),
        SequenceRecord("101R", "Y", "bus", 998, "SECT_ZONE1"),
        SequenceRecord("101R", "Y", "bus", 2, "S002"),
    )
    dataset = Dataset(stops=stops, sequences=sequences)
    service = RouteDataService(dataset)
    
    view = service.select(RouteSelection("101R", "Y", "bus"))
    
    # Should have 3 sequences but only 2 served stops
    assert len(view.sequences) == 3
    assert len(view.stops) == 2
    assert view.stops[0].stop_id == "S001"
    assert view.stops[1].stop_id == "S002"


def test_annotations_excluded_from_served_stops():
    """Test annotations are not included in served-stop list."""
    stops = (
        StopRecord("S001", name_en="Stop1"),
        StopRecord("S002", name_en="Stop2"),
    )
    sequences = (
        SequenceRecord("101R", "Y", "bus", 1, "S001"),
        SequenceRecord("101R", "Y", "bus", 999, "NOTE_INFO"),
        SequenceRecord("101R", "Y", "bus", 2, "S002"),
    )
    dataset = Dataset(stops=stops, sequences=sequences)
    service = RouteDataService(dataset)
    
    view = service.select(RouteSelection("101R", "Y", "bus"))
    
    # Should have 3 sequences but only 2 served stops
    assert len(view.sequences) == 3
    assert len(view.stops) == 2
    assert view.stops[0].stop_id == "S001"
    assert view.stops[1].stop_id == "S002"


def test_start_field_optionality():
    """Test start field can be present or None."""
    stops = (
        StopRecord("S001", name_en="Stop1"),
        StopRecord("S002", name_en="Stop2"),
    )
    sequences = (
        SequenceRecord("101R", "Y", "bus", 1, "S001", start="S001"),
        SequenceRecord("101R", "Y", "bus", 2, "S002", start=None),
    )
    dataset = Dataset(stops=stops, sequences=sequences)
    service = RouteDataService(dataset)
    
    view = service.select(RouteSelection("101R", "Y", "bus"))
    
    assert view.sequences[0].start == "S001"
    assert view.sequences[1].start is None


def test_blank_start_field_preserved():
    """Test blank start field is preserved (not converted to None)."""
    stops = (
        StopRecord("S001", name_en="Stop1"),
    )
    # Note: workbook.py already converts empty strings to None for start field
    # This test ensures we preserve None values correctly
    sequences = (
        SequenceRecord("101R", "Y", "bus", 1, "S001", start=None),
    )
    dataset = Dataset(stops=stops, sequences=sequences)
    service = RouteDataService(dataset)
    
    view = service.select(RouteSelection("101R", "Y", "bus"))
    
    assert view.sequences[0].start is None


def test_missing_stop_id_on_ordinary_stop_raises_error():
    """Test missing stop_id on ordinary served stop raises validation error."""
    stops = ()
    sequences = (
        SequenceRecord("101R", "Y", "bus", 1, ""),  # Empty stop_id
    )
    dataset = Dataset(stops=stops, sequences=sequences)
    service = RouteDataService(dataset)
    
    with pytest.raises(RouteDataValidationError, match="missing or blank stop_id"):
        service.select(RouteSelection("101R", "Y", "bus"))


def test_blank_stop_id_on_ordinary_stop_raises_error():
    """Test blank stop_id on ordinary served stop raises validation error."""
    stops = ()
    sequences = (
        SequenceRecord("101R", "Y", "bus", 1, "   "),  # Whitespace only
    )
    dataset = Dataset(stops=stops, sequences=sequences)
    service = RouteDataService(dataset)
    
    with pytest.raises(RouteDataValidationError, match="missing or blank stop_id"):
        service.select(RouteSelection("101R", "Y", "bus"))


def test_seq_998_without_sect_is_treated_as_ordinary_stop_needs_stop_record():
    """Test seq=998 without SECT* prefix is treated as ordinary stop (not error)."""
    stops = (
        StopRecord("INVALID_PREFIX", name_en="Stop998"),
    )
    sequences = (
        SequenceRecord("101R", "Y", "bus", 998, "INVALID_PREFIX"),
    )
    dataset = Dataset(stops=stops, sequences=sequences)
    service = RouteDataService(dataset)
    
    # Should not raise error - treated as ordinary stop
    view = service.select(RouteSelection("101R", "Y", "bus"))
    assert view.sequences[0].record_kind == "stop"
    assert len(view.stops) == 1


def test_seq_999_without_atten_note_is_treated_as_ordinary_stop_needs_stop_record():
    """Test seq=999 without ATTEN*/NOTE* prefix is treated as ordinary stop (not error)."""
    stops = (
        StopRecord("INVALID_PREFIX", name_en="Stop999"),
    )
    sequences = (
        SequenceRecord("101R", "Y", "bus", 999, "INVALID_PREFIX"),
    )
    dataset = Dataset(stops=stops, sequences=sequences)
    service = RouteDataService(dataset)
    
    # Should not raise error - treated as ordinary stop
    view = service.select(RouteSelection("101R", "Y", "bus"))
    assert view.sequences[0].record_kind == "stop"
    assert len(view.stops) == 1


def test_unknown_stop_reported_not_failed():
    """Test unknown stops are reported but do not cause failure."""
    stops = (
        StopRecord("S001", name_en="Stop1"),
    )
    sequences = (
        SequenceRecord("101R", "Y", "bus", 1, "S001"),
        SequenceRecord("101R", "Y", "bus", 2, "S999"),  # Unknown stop
    )
    dataset = Dataset(stops=stops, sequences=sequences)
    service = RouteDataService(dataset)
    
    # Should not raise error
    view = service.select(RouteSelection("101R", "Y", "bus"))
    
    # Should have both sequences
    assert len(view.sequences) == 2
    # But only known stop in stops list
    assert len(view.stops) == 1
    assert view.stops[0].stop_id == "S001"


def test_control_records_preserved_in_sequences():
    """Test control records (section/annotation) are preserved in sequences tuple."""
    stops = (
        StopRecord("S001", name_en="Stop1"),
        StopRecord("S002", name_en="Stop2"),
    )
    sequences = (
        SequenceRecord("101R", "Y", "bus", 1, "S001"),
        SequenceRecord("101R", "Y", "bus", 998, "SECT_A"),
        SequenceRecord("101R", "Y", "bus", 2, "S002"),
        SequenceRecord("101R", "Y", "bus", 999, "NOTE_X"),
    )
    dataset = Dataset(stops=stops, sequences=sequences)
    service = RouteDataService(dataset)
    
    view = service.select(RouteSelection("101R", "Y", "bus"))
    
    # All 4 records preserved in sequences, sorted numerically
    assert len(view.sequences) == 4
    assert view.sequences[0].stop_id == "S001"  # seq=1
    assert view.sequences[1].stop_id == "S002"  # seq=2
    assert view.sequences[2].stop_id == "SECT_A"  # seq=998
    assert view.sequences[3].stop_id == "NOTE_X"  # seq=999
    
    # Only 2 served stops
    assert len(view.stops) == 2


def test_no_matching_routes_returns_empty_view():
    """Test selection with no matches returns empty RouteView."""
    stops = (
        StopRecord("S001", name_en="Stop1"),
    )
    sequences = (
        SequenceRecord("101R", "Y", "bus", 1, "S001"),
    )
    dataset = Dataset(stops=stops, sequences=sequences)
    service = RouteDataService(dataset)
    
    view = service.select(RouteSelection("999", "Z", "train"))
    
    assert len(view.sequences) == 0
    assert len(view.stops) == 0
    assert view.selection.route == "999"


def test_seq_998_without_sect_prefix_is_ordinary_stop():
    """Test seq=998 without SECT* prefix is treated as ordinary stop."""
    stops = (
        StopRecord("S998", name_en="Stop998"),
    )
    sequences = (
        SequenceRecord("101R", "Y", "bus", 998, "S998"),  # Not SECT*
    )
    dataset = Dataset(stops=stops, sequences=sequences)
    service = RouteDataService(dataset)
    
    view = service.select(RouteSelection("101R", "Y", "bus"))
    
    # Should be classified as ordinary stop
    assert view.sequences[0].record_kind == "stop"
    assert len(view.stops) == 1
    assert view.stops[0].stop_id == "S998"


def test_seq_999_without_atten_note_prefix_is_ordinary_stop():
    """Test seq=999 without ATTEN*/NOTE* prefix is treated as ordinary stop."""
    stops = (
        StopRecord("S999", name_en="Stop999"),
    )
    sequences = (
        SequenceRecord("101R", "Y", "bus", 999, "S999"),  # Not ATTEN*/NOTE*
    )
    dataset = Dataset(stops=stops, sequences=sequences)
    service = RouteDataService(dataset)
    
    view = service.select(RouteSelection("101R", "Y", "bus"))
    
    # Should be classified as ordinary stop
    assert view.sequences[0].record_kind == "stop"
    assert len(view.stops) == 1
    assert view.stops[0].stop_id == "S999"


def test_duplicate_stop_sequences():
    """Test same stop appearing multiple times in sequence."""
    stops = (
        StopRecord("S001", name_en="Stop1"),
    )
    sequences = (
        SequenceRecord("101R", "Y", "bus", 1, "S001"),
        SequenceRecord("101R", "Y", "bus", 2, "S001"),  # Same stop again
        SequenceRecord("101R", "Y", "bus", 3, "S001"),  # And again
    )
    dataset = Dataset(stops=stops, sequences=sequences)
    service = RouteDataService(dataset)
    
    view = service.select(RouteSelection("101R", "Y", "bus"))
    
    # All sequences preserved
    assert len(view.sequences) == 3
    # Stop appears 3 times in stops list
    assert len(view.stops) == 3
    assert all(s.stop_id == "S001" for s in view.stops)


def test_mixed_control_and_ordinary_stops():
    """Test complete scenario with mixed section markers, annotations, and stops."""
    stops = (
        StopRecord("S001", name_en="Central"),
        StopRecord("S002", name_en="Admiralty"),
        StopRecord("S003", name_en="Wan Chai"),
        StopRecord("S004", name_en="Causeway Bay"),
    )
    sequences = (
        SequenceRecord("101R", "Y", "bus", 1, "S001", start="S001"),
        SequenceRecord("101R", "Y", "bus", 2, "S002"),
        SequenceRecord("101R", "Y", "bus", 998, "SECT_ZONE1"),
        SequenceRecord("101R", "Y", "bus", 3, "S003"),
        SequenceRecord("101R", "Y", "bus", 999, "NOTE_CONSTRUCTION"),
        SequenceRecord("101R", "Y", "bus", 4, "S004"),
        SequenceRecord("101R", "Y", "bus", 999, "ATTEN_DELAY"),
    )
    dataset = Dataset(stops=stops, sequences=sequences)
    service = RouteDataService(dataset)
    
    view = service.select(RouteSelection("101R", "Y", "bus"))
    
    # All 7 sequences preserved, sorted numerically: 1,2,3,4,998,999,999
    assert len(view.sequences) == 7
    
    # Verify classifications in sorted order
    assert view.sequences[0].record_kind == "stop"  # seq=1, S001
    assert view.sequences[1].record_kind == "stop"  # seq=2, S002
    assert view.sequences[2].record_kind == "stop"  # seq=3, S003
    assert view.sequences[3].record_kind == "stop"  # seq=4, S004
    assert view.sequences[4].record_kind == "section"  # seq=998, SECT_ZONE1
    assert view.sequences[5].record_kind == "annotation"  # seq=999, NOTE_CONSTRUCTION
    assert view.sequences[6].record_kind == "annotation"  # seq=999, ATTEN_DELAY
    
    # Only 4 served stops (control records excluded)
    assert len(view.stops) == 4
    assert [s.stop_id for s in view.stops] == ["S001", "S002", "S003", "S004"]
    
    # Start field preserved
    assert view.sequences[0].start == "S001"


def test_section_marker_with_sect_variations():
    """Test SECT prefix variations are all valid."""
    stops = ()
    sequences = (
        SequenceRecord("101R", "Y", "bus", 998, "SECT"),
        SequenceRecord("101R", "Y", "bus", 998, "SECT1"),
        SequenceRecord("101R", "Y", "bus", 998, "SECT_ZONE_A"),
        SequenceRecord("101R", "Y", "bus", 998, "SECTION"),
    )
    dataset = Dataset(stops=stops, sequences=sequences)
    service = RouteDataService(dataset)
    
    # Should not raise errors
    view = service.select(RouteSelection("101R", "Y", "bus"))
    
    assert len(view.sequences) == 4
    assert all(s.record_kind == "section" for s in view.sequences)


def test_annotation_with_atten_note_variations():
    """Test ATTEN and NOTE prefix variations are all valid."""
    stops = ()
    sequences = (
        SequenceRecord("101R", "Y", "bus", 999, "ATTEN"),
        SequenceRecord("101R", "Y", "bus", 999, "ATTEN1"),
        SequenceRecord("101R", "Y", "bus", 999, "ATTENTION"),
        SequenceRecord("101R", "Y", "bus", 999, "NOTE"),
        SequenceRecord("101R", "Y", "bus", 999, "NOTE1"),
        SequenceRecord("101R", "Y", "bus", 999, "NOTES"),
    )
    dataset = Dataset(stops=stops, sequences=sequences)
    service = RouteDataService(dataset)
    
    # Should not raise errors
    view = service.select(RouteSelection("101R", "Y", "bus"))
    
    assert len(view.sequences) == 6
    assert all(s.record_kind == "annotation" for s in view.sequences)


def test_section_boundaries_extracted():
    """Test that SECT markers result in section boundary records."""
    stops = (
        StopRecord("S001", name_en="Stop1"),
        StopRecord("S002", name_en="Stop2"),
        StopRecord("S003", name_en="Stop3"),
    )
    sequences = (
        SequenceRecord("101R", "Y", "bus", 1, "S001"),
        SequenceRecord("101R", "Y", "bus", 2, "S002"),
        SequenceRecord("101R", "Y", "bus", 998, "SECT100010"),  # Section marker
        SequenceRecord("101R", "Y", "bus", 3, "S003"),
    )
    dataset = Dataset(stops=stops, sequences=sequences)
    service = RouteDataService(dataset)
    
    view = service.select(RouteSelection("101R", "Y", "bus"))
    
    # Should have one section boundary
    assert len(view.section_boundaries) == 1
    assert view.section_boundaries[0].sect_id == "SECT100010"
    assert view.section_boundaries[0].sequence == 998
    assert view.section_boundaries[0].route_id == "101R"
    # Note: next_stop_seq may be None depending on sort order


def test_section_boundaries_with_fare_data():
    """Test section boundaries resolve fares from fare dataset."""
    stops = (
        StopRecord("S001", name_en="Stop1"),
        StopRecord("S002", name_en="Stop2"),
    )
    sequences = (
        SequenceRecord("101R", "Y", "bus", 1, "S001"),
        SequenceRecord("101R", "Y", "bus", 998, "SECT100010"),
        SequenceRecord("101R", "Y", "bus", 2, "S002"),
    )
    dataset = Dataset(stops=stops, sequences=sequences)
    
    # Create fare dataset with section fare
    # Note: Fare resolution is simplified - just checks if fare exists for route
    fare = FareRecord(
        route_id="101R",
        route_seq=1,
        day_code=1,
        on_seq=998,  # Match SECT sequence
        off_seq=10,
        price="5.5"
    )
    route_fare = RouteFareRecord(
        route_id="101R",
        full_fare="10.0",
        section_fares=(fare,)
    )
    fare_dataset = FareDataset(routes=(route_fare,))
    
    service = RouteDataService(dataset)
    view = service.select(RouteSelection("101R", "Y", "bus"), fare_dataset=fare_dataset)
    
    # Should resolve fare amount
    assert len(view.section_boundaries) == 1
    assert view.section_boundaries[0].fare_amount == "$5.5"


def test_section_boundaries_without_fare_data():
    """Test section boundaries show N/A when no fare data available."""
    stops = (
        StopRecord("S001", name_en="Stop1"),
        StopRecord("S002", name_en="Stop2"),
    )
    sequences = (
        SequenceRecord("101R", "Y", "bus", 1, "S001"),
        SequenceRecord("101R", "Y", "bus", 998, "SECT100010"),
        SequenceRecord("101R", "Y", "bus", 2, "S002"),
    )
    dataset = Dataset(stops=stops, sequences=sequences)
    service = RouteDataService(dataset)
    
    view = service.select(RouteSelection("101R", "Y", "bus"))
    
    # Should show N/A for fare
    assert len(view.section_boundaries) == 1
    assert view.section_boundaries[0].fare_amount == "N/A"


def test_section_boundary_preserves_source_order():
    """Regression test: SECT markers should associate with the next stop in source order.
    
    In source order: S001(seq=1), S002(seq=2), SECT(seq=998), S003(seq=3)
    After numeric sort: S001(seq=1), S002(seq=2), S003(seq=3), SECT(seq=998)
    The SECT should still associate with S003 (the next stop in source order).
    """
    stops = (
        StopRecord("S001", name_en="Stop1"),
        StopRecord("S002", name_en="Stop2"),
        StopRecord("S003", name_en="Stop3"),
    )
    sequences = (
        SequenceRecord("101R", "Y", "bus", 1, "S001"),
        SequenceRecord("101R", "Y", "bus", 2, "S002"),
        SequenceRecord("101R", "Y", "bus", 998, "SECT100010"),  # In source, before S003
        SequenceRecord("101R", "Y", "bus", 3, "S003"),  # SECT marks THIS stop
    )
    dataset = Dataset(stops=stops, sequences=sequences)
    service = RouteDataService(dataset)
    
    view = service.select(RouteSelection("101R", "Y", "bus"))
    
    # SECT should point to S003 (seq=3)
    assert len(view.section_boundaries) == 1
    assert view.section_boundaries[0].next_stop_seq == 3


def test_section_boundary_multiple_markers():
    """Test multiple SECT markers each associate with their following stop."""
    stops = tuple(StopRecord(f"S{i:03d}", name_en=f"Stop{i}") for i in range(1, 6))
    sequences = (
        SequenceRecord("101R", "Y", "bus", 1, "S001"),
        SequenceRecord("101R", "Y", "bus", 998, "SECT1"),  # Before S002
        SequenceRecord("101R", "Y", "bus", 2, "S002"),
        SequenceRecord("101R", "Y", "bus", 3, "S003"),
        SequenceRecord("101R", "Y", "bus", 998, "SECT2"),  # Before S004
        SequenceRecord("101R", "Y", "bus", 4, "S004"),
        SequenceRecord("101R", "Y", "bus", 5, "S005"),
    )
    dataset = Dataset(stops=stops, sequences=sequences)
    service = RouteDataService(dataset)
    
    view = service.select(RouteSelection("101R", "Y", "bus"))
    
    # Should have two section boundaries
    assert len(view.section_boundaries) == 2
    assert view.section_boundaries[0].sect_id == "SECT1"
    assert view.section_boundaries[0].next_stop_seq == 2
    assert view.section_boundaries[1].sect_id == "SECT2"
    assert view.section_boundaries[1].next_stop_seq == 4


def test_section_boundary_at_end_of_route():
    """Test SECT marker at end of route has no following stop."""
    stops = (
        StopRecord("S001", name_en="Stop1"),
        StopRecord("S002", name_en="Stop2"),
    )
    sequences = (
        SequenceRecord("101R", "Y", "bus", 1, "S001"),
        SequenceRecord("101R", "Y", "bus", 2, "S002"),
        SequenceRecord("101R", "Y", "bus", 998, "SECT100010"),  # At end
    )
    dataset = Dataset(stops=stops, sequences=sequences)
    service = RouteDataService(dataset)
    
    view = service.select(RouteSelection("101R", "Y", "bus"))
    
    # SECT at end should have next_stop_seq=None
    assert len(view.section_boundaries) == 1
    assert view.section_boundaries[0].next_stop_seq is None
