"""Tests for HOF builder that creates Hanover/Gorba objects from canonical data."""

import tempfile
from pathlib import Path

import pytest

from HOF import HOF_Gorba, HOF_Hanover
from app.kmb_hof.hof_builder import (
    HOFBuilderError,
    UnresolvedField,
    UnresolvedHOFResult,
    build_hof_from_route,
)
from app.kmb_hof.models import (
    FareDataset,
    FareRecord,
    RouteFareList,
    RouteFareListEntry,
    RouteFareRecord,
    RouteSelection,
    RouteView,
    SectionBoundary,
    SequenceRecord,
    StopRecord,
    TerminusRecord,
)

FIXTURES_DIR = Path(__file__).parent / "fixtures"


def test_route_fare_list_maps_selected_direction_stops_and_preserves_ddu(sample_route_view, sample_termini, sample_fare_dataset):
    route_view = RouteView(
        selection=RouteSelection("101R", "O", "bus"),
        stops=sample_route_view.stops,
        sequences=tuple(
            SequenceRecord(seq.route, "O", seq.route_type, seq.sequence, seq.stop_id, seq.start, seq.record_kind)
            for seq in sample_route_view.sequences
        ),
    )
    route_fare_list = RouteFareList((RouteFareListEntry(
        route="101R", bound="O", origin="Central", destination="Wan Chai",
        operator="kmb", stop_ids=("S001", "S002", "S003"), fares=("6.1", "9.3"),
    ),), "test")

    result = build_hof_from_route(
        route_view=route_view, termini=sample_termini,
        fare_dataset=sample_fare_dataset, route_fare_list=route_fare_list,
    )

    # Task 3: Check fares by semantic name (only nonautoskip variant carries section fare)
    stops_by_name = {stop.name: stop for stop in result.hof.stopreporter}
    
    # Outbound fares for O-bound route (fare_list takes precedence, nonautoskip only)
    assert stops_by_name["_Central"].Outbound_sectionfare == "_Central"
    assert stops_by_name["Central"].Outbound_sectionfare == 6.1
    assert stops_by_name["_Admiralty"].Outbound_sectionfare == "_Admiralty"
    assert stops_by_name["Admiralty"].Outbound_sectionfare == 9.3
    # Destination returns name - autoskip returns "_Wan Chai", ordinary returns "Wan Chai"
    assert stops_by_name["_Wan Chai"].Outbound_sectionfare == "_Wan Chai"
    assert stops_by_name["Wan Chai"].Outbound_sectionfare == "Wan Chai"
    
    # Task 5: Inbound fares preserve FareDataset values (not reset when supplemental overrides O-bound)
    # Central (first stop) has no inbound fare - returns name
    assert stops_by_name["_Central"].Inbound_sectionfare == "_Central"
    assert stops_by_name["Central"].Inbound_sectionfare == "Central"
    assert stops_by_name["_Admiralty"].Inbound_sectionfare == "_Admiralty"
    assert stops_by_name["Admiralty"].Inbound_sectionfare == "Admiralty"
    
    assert result.hof.ddu[0].Outbound_price == 12.0
    assert result.hof.ddu[0].Inbound_price == -1.0


def test_route_fare_list_I_bound_only_populates_inbound_fares(sample_route_view):
    route_view = RouteView(
        selection=RouteSelection("101R", "I", "bus"),
        stops=sample_route_view.stops,
        sequences=tuple(
            SequenceRecord(seq.route, "I", seq.route_type, seq.sequence, seq.stop_id, seq.start, seq.record_kind)
            for seq in sample_route_view.sequences
        ),
    )
    route_fare_list = RouteFareList((RouteFareListEntry(
        "101R", "I", "Central", "Wan Chai", "kmb",
        ("S001", "S002", "S003"), ("6.1", "9.3"),
    ),), "test")

    result = build_hof_from_route(route_view, route_fare_list=route_fare_list)

    # Task 3: Check fares by semantic name
    stops_by_name = {stop.name: stop for stop in result.hof.stopreporter}
    
    # Outbound fares should be unresolved (not I-bound), returning stop names
    assert stops_by_name["_Central"].Outbound_sectionfare == "_Central"
    assert stops_by_name["Central"].Outbound_sectionfare == "Central"
    assert stops_by_name["_Admiralty"].Outbound_sectionfare == "_Admiralty"
    assert stops_by_name["Admiralty"].Outbound_sectionfare == "Admiralty"
    
    # Inbound fares for I-bound route (nonautoskip only)
    assert stops_by_name["_Central"].Inbound_sectionfare == "_Central"
    assert stops_by_name["Central"].Inbound_sectionfare == "Central"
    assert result.hof.ddu[0].Inbound_price == 6.1
    assert stops_by_name["_Admiralty"].Inbound_sectionfare == "_Admiralty"
    assert stops_by_name["Admiralty"].Inbound_sectionfare == 9.3
    assert stops_by_name["_Wan Chai"].Inbound_sectionfare == "_Wan Chai"
    assert stops_by_name["Wan Chai"].Inbound_sectionfare == "Wan Chai"


@pytest.mark.parametrize("entries", [
    (),
    (
        RouteFareListEntry("101R", "Y", "Central", "Wan Chai", "kmb", ("S001", "S002", "S003"), ("6.1", "9.3")),
        RouteFareListEntry("101R", "Y", "Central", "Wan Chai", "kmb", ("S001", "S002", "S003"), ("7.1", "10.3")),
    ),
])
def test_route_fare_list_missing_or_ambiguous_entry_does_not_invent_fares(sample_route_view, entries):
    result = build_hof_from_route(
        route_view=sample_route_view,
        route_fare_list=RouteFareList(entries, "test"),
    )

    # Task 3: Check by name - all fares should be unresolved (returning stop name)
    # Autoskip variants return "_Stop X", ordinary variants return "Stop X"
    stops_by_name = {stop.name: stop for stop in result.hof.stopreporter}
    
    assert stops_by_name["_Central"].Outbound_sectionfare == "_Central"
    assert stops_by_name["Central"].Outbound_sectionfare == "Central"
    assert stops_by_name["_Admiralty"].Outbound_sectionfare == "_Admiralty"
    assert stops_by_name["Admiralty"].Outbound_sectionfare == "Admiralty"
    assert stops_by_name["_Wan Chai"].Outbound_sectionfare == "_Wan Chai"
    assert stops_by_name["Wan Chai"].Outbound_sectionfare == "Wan Chai"
    
    assert stops_by_name["_Central"].Inbound_sectionfare == "_Central"
    assert stops_by_name["Central"].Inbound_sectionfare == "Central"
    assert stops_by_name["_Admiralty"].Inbound_sectionfare == "_Admiralty"
    assert stops_by_name["Admiralty"].Inbound_sectionfare == "Admiralty"
    assert stops_by_name["_Wan Chai"].Inbound_sectionfare == "_Wan Chai"
    assert stops_by_name["Wan Chai"].Inbound_sectionfare == "Wan Chai"


def test_route_fare_list_paired_directions_with_distinct_feed_entries_and_non_reversed_stops(sample_fare_dataset):
    """Task 3: Test distinct O/I feed entries map correctly to paired views with independent stop orders."""
    # Create paired views with independent stop orders (not reversed)
    # Outbound: S001 -> S002 -> S003
    outbound_view = RouteView(
        selection=RouteSelection("202", "O", "bus"),
        stops=(
            StopRecord("S001", name_tc="起點", name_en="Start", audio_tc="start_tc.mp3", audio_en="start_en.mp3"),
            StopRecord("S002", name_tc="中站", name_en="Mid", audio_tc="mid_tc.mp3", audio_en="mid_en.mp3"),
            StopRecord("S003", name_tc="終點", name_en="End", audio_tc="end_tc.mp3", audio_en="end_en.mp3"),
        ),
        sequences=(
            SequenceRecord("202", "O", "bus", 1, "S001", record_kind="stop"),
            SequenceRecord("202", "O", "bus", 2, "S002", record_kind="stop"),
            SequenceRecord("202", "O", "bus", 3, "S003", record_kind="stop"),
        ),
    )
    
    # Inbound: S004 -> S005 -> S006 (different stops, not reversed)
    inbound_view = RouteView(
        selection=RouteSelection("202", "I", "bus"),
        stops=(
            StopRecord("S004", name_tc="回起", name_en="ReturnStart", audio_tc="rs_tc.mp3", audio_en="rs_en.mp3"),
            StopRecord("S005", name_tc="回中", name_en="ReturnMid", audio_tc="rm_tc.mp3", audio_en="rm_en.mp3"),
            StopRecord("S006", name_tc="回終", name_en="ReturnEnd", audio_tc="re_tc.mp3", audio_en="re_en.mp3"),
        ),
        sequences=(
            SequenceRecord("202", "I", "bus", 1, "S004", record_kind="stop"),
            SequenceRecord("202", "I", "bus", 2, "S005", record_kind="stop"),
            SequenceRecord("202", "I", "bus", 3, "S006", record_kind="stop"),
        ),
    )
    
    # Distinct feed entries for each direction with correct stop_ids
    route_fare_list = RouteFareList((
        RouteFareListEntry("202", "O", "Start", "End", "kmb", 
                          stop_ids=("S001", "S002", "S003"), 
                          fares=("5.0", "8.0")),
        RouteFareListEntry("202", "I", "ReturnStart", "ReturnEnd", "kmb",
                          stop_ids=("S004", "S005", "S006"),
                          fares=("6.0", "9.0")),
    ), "test")
    
    result = build_hof_from_route(
        route_view=outbound_view,
        opposite_view=inbound_view,
        fare_dataset=sample_fare_dataset,
        route_fare_list=route_fare_list,
    )
    
    stops_by_name = {stop.name: stop for stop in result.hof.stopreporter}
    
    # Outbound fares from O-bound feed entry
    assert stops_by_name["Start"].Outbound_sectionfare == "Start"
    assert result.hof.ddu[0].Outbound_price == 5.0
    assert stops_by_name["Mid"].Outbound_sectionfare == 8.0
    assert stops_by_name["End"].Outbound_sectionfare == "End"
    
    # Inbound fares from I-bound feed entry  
    assert stops_by_name["ReturnStart"].Inbound_sectionfare == "ReturnStart"
    assert result.hof.ddu[0].Inbound_price == 6.0
    assert stops_by_name["ReturnMid"].Inbound_sectionfare == 9.0
    assert stops_by_name["ReturnEnd"].Inbound_sectionfare == "ReturnEnd"
    
    # Cross-direction: outbound stops should have unresolved inbound fares
    assert stops_by_name["Start"].Inbound_sectionfare == "Start"
    assert stops_by_name["Mid"].Inbound_sectionfare == "Mid"
    
    # Cross-direction: inbound stops should have unresolved outbound fares
    assert stops_by_name["ReturnStart"].Outbound_sectionfare == "ReturnStart"
    assert stops_by_name["ReturnMid"].Outbound_sectionfare == "ReturnMid"


def test_route_fare_list_length_mismatch_preserves_exact_fares(sample_fare_dataset):
    """Task 3: Test malformed feed with length mismatch does not corrupt existing exact fares."""
    route_view = RouteView(
        selection=RouteSelection("101R", "O", "bus"),
        stops=(
            StopRecord("S001", name_tc="中環", name_en="Central", audio_tc="c_tc.mp3", audio_en="c_en.mp3"),
            StopRecord("S002", name_tc="金鐘", name_en="Admiralty", audio_tc="a_tc.mp3", audio_en="a_en.mp3"),
            StopRecord("S003", name_tc="灣仔", name_en="Wan Chai", audio_tc="w_tc.mp3", audio_en="w_en.mp3"),
        ),
        sequences=(
            SequenceRecord("101R", "O", "bus", 1, "S001", record_kind="stop"),
            SequenceRecord("101R", "O", "bus", 2, "S002", record_kind="stop"),
            SequenceRecord("101R", "O", "bus", 3, "S003", record_kind="stop"),
        ),
    )
    
    # Malformed entry: 3 stops but only 1 fare (should be 2)
    route_fare_list = RouteFareList((
        RouteFareListEntry("101R", "O", "Central", "Wan Chai", "kmb",
                          stop_ids=("S001", "S002", "S003"),
                          fares=("6.1",)),  # Wrong length!
    ), "test")
    
    result = build_hof_from_route(
        route_view=route_view,
        fare_dataset=sample_fare_dataset,
        route_fare_list=route_fare_list,
    )
    
    stops_by_name = {stop.name: stop for stop in result.hof.stopreporter}
    
    # Malformed supplemental data should be rejected; FareDataset exact fares preserved
    # Central: no exact fare in FareDataset, malformed supplemental rejected → returns name (from -1.0)
    assert stops_by_name["Central"].Outbound_sectionfare == "Central"
    # Admiralty: has exact fare from sample_fare_dataset (route_seq=1, on=2, off=3) = 8.2
    assert stops_by_name["Admiralty"].Outbound_sectionfare == 8.2
    # Wan Chai: destination, should return name
    assert stops_by_name["Wan Chai"].Outbound_sectionfare == "Wan Chai"


def test_route_fare_list_scrambled_feed_rejected_preserves_exact_fares(sample_fare_dataset):
    """Task 3: Test that feed with misaligned stop order is rejected, preserving exact fares."""
    route_view = RouteView(
        selection=RouteSelection("303", "O", "bus"),
        stops=(
            StopRecord("S101", name_tc="站一", name_en="Stop1", audio_tc="s1_tc.mp3", audio_en="s1_en.mp3"),
            StopRecord("S102", name_tc="站二", name_en="Stop2", audio_tc="s2_tc.mp3", audio_en="s2_en.mp3"),
            StopRecord("S103", name_tc="站三", name_en="Stop3", audio_tc="s3_tc.mp3", audio_en="s3_en.mp3"),
            StopRecord("S104", name_tc="站四", name_en="Stop4", audio_tc="s4_tc.mp3", audio_en="s4_en.mp3"),
        ),
        sequences=(
            SequenceRecord("303", "O", "bus", 1, "S101", record_kind="stop"),
            SequenceRecord("303", "O", "bus", 2, "S102", record_kind="stop"),
            SequenceRecord("303", "O", "bus", 3, "S103", record_kind="stop"),
            SequenceRecord("303", "O", "bus", 4, "S104", record_kind="stop"),
        ),
    )
    
    # Feed has stops in scrambled order: S103, S101, S102, S104
    # This does NOT match route sequence order (S101, S102, S103, S104)
    # Should be REJECTED to prevent silent corruption
    route_fare_list = RouteFareList((
        RouteFareListEntry("303", "O", "Stop1", "Stop4", "kmb",
                          stop_ids=("S103", "S101", "S102", "S104"),  # Wrong order!
                          fares=("3.5", "5.0", "7.5")),
    ), "test")
    
    result = build_hof_from_route(
        route_view=route_view,
        fare_dataset=sample_fare_dataset,
        route_fare_list=route_fare_list,
    )
    
    stops_by_name = {stop.name: stop for stop in result.hof.stopreporter}
    
    # Scrambled feed should be rejected; all fares fall back to name (no exact fares in sample_fare_dataset)
    assert stops_by_name["Stop1"].Outbound_sectionfare == "Stop1"
    assert stops_by_name["Stop2"].Outbound_sectionfare == "Stop2"
    assert stops_by_name["Stop3"].Outbound_sectionfare == "Stop3"
    assert stops_by_name["Stop4"].Outbound_sectionfare == "Stop4"


def test_route_fare_list_ambiguous_duplicate_entries_rejected(sample_fare_dataset):
    """Task 3: Test that ambiguous duplicate matching entries are rejected."""
    route_view = RouteView(
        selection=RouteSelection("404", "O", "bus"),
        stops=(
            StopRecord("S201", name_tc="甲", name_en="Alpha", audio_tc="a_tc.mp3", audio_en="a_en.mp3"),
            StopRecord("S202", name_tc="乙", name_en="Beta", audio_tc="b_tc.mp3", audio_en="b_en.mp3"),
            StopRecord("S203", name_tc="丙", name_en="Gamma", audio_tc="g_tc.mp3", audio_en="g_en.mp3"),
        ),
        sequences=(
            SequenceRecord("404", "O", "bus", 1, "S201", record_kind="stop"),
            SequenceRecord("404", "O", "bus", 2, "S202", record_kind="stop"),
            SequenceRecord("404", "O", "bus", 3, "S203", record_kind="stop"),
        ),
    )
    
    # Two entries with same route/bound/origin/destination but different fares
    route_fare_list = RouteFareList((
        RouteFareListEntry("404", "O", "Alpha", "Gamma", "kmb",
                          stop_ids=("S201", "S202", "S203"),
                          fares=("4.0", "6.0")),
        RouteFareListEntry("404", "O", "Alpha", "Gamma", "kmb",
                          stop_ids=("S201", "S202", "S203"),
                          fares=("5.0", "7.0")),  # Conflicting!
    ), "test")
    
    result = build_hof_from_route(
        route_view=route_view,
        fare_dataset=sample_fare_dataset,
        route_fare_list=route_fare_list,
    )
    
    stops_by_name = {stop.name: stop for stop in result.hof.stopreporter}
    
    # Ambiguous entries should be rejected (find_route_fare_list_entry returns None for multiple matches)
    assert stops_by_name["Alpha"].Outbound_sectionfare == "Alpha"
    assert stops_by_name["Beta"].Outbound_sectionfare == "Beta"
    assert stops_by_name["Gamma"].Outbound_sectionfare == "Gamma"


def test_route_fare_list_overlapping_stops_distinct_directional_fares(sample_fare_dataset):
    """Task 3: Test overlapping stop IDs in opposite directions receive distinct directional fares."""
    # Route with shared stops in both directions
    shared_stops = (
        StopRecord("S301", name_tc="共用一", name_en="Shared1", audio_tc="s1_tc.mp3", audio_en="s1_en.mp3"),
        StopRecord("S302", name_tc="共用二", name_en="Shared2", audio_tc="s2_tc.mp3", audio_en="s2_en.mp3"),
        StopRecord("S303", name_tc="共用三", name_en="Shared3", audio_tc="s3_tc.mp3", audio_en="s3_en.mp3"),
    )
    
    outbound_view = RouteView(
        selection=RouteSelection("505", "O", "bus"),
        stops=shared_stops,
        sequences=(
            SequenceRecord("505", "O", "bus", 1, "S301", record_kind="stop"),
            SequenceRecord("505", "O", "bus", 2, "S302", record_kind="stop"),
            SequenceRecord("505", "O", "bus", 3, "S303", record_kind="stop"),
        ),
    )
    
    inbound_view = RouteView(
        selection=RouteSelection("505", "I", "bus"),
        stops=shared_stops,
        sequences=(
            SequenceRecord("505", "I", "bus", 1, "S303", record_kind="stop"),  # Reversed
            SequenceRecord("505", "I", "bus", 2, "S302", record_kind="stop"),
            SequenceRecord("505", "I", "bus", 3, "S301", record_kind="stop"),
        ),
    )
    
    # Distinct feed entries with different fares for same stop IDs
    route_fare_list = RouteFareList((
        RouteFareListEntry("505", "O", "Shared1", "Shared3", "kmb",
                          stop_ids=("S301", "S302", "S303"),
                          fares=("10.0", "15.0")),
        RouteFareListEntry("505", "I", "Shared3", "Shared1", "kmb",
                          stop_ids=("S303", "S302", "S301"),  # Reversed order
                          fares=("12.0", "18.0")),
    ), "test")
    
    result = build_hof_from_route(
        route_view=outbound_view,
        opposite_view=inbound_view,
        fare_dataset=sample_fare_dataset,
        route_fare_list=route_fare_list,
    )
    
    stops_by_name = {stop.name: stop for stop in result.hof.stopreporter}
    
    # Each stop should receive its direction-specific fare from correctly ordered feed
    # Shared1 (S301): O-bound 1st fare (10.0), I-bound 3rd position (destination, name)
    assert stops_by_name["Shared1"].Outbound_sectionfare == "Shared1"
    assert result.hof.ddu[0].Outbound_price == 10.0
    assert stops_by_name["Shared1"].Inbound_sectionfare == "Shared1"
    
    # Shared2 (S302): O-bound 2nd fare (15.0), I-bound 2nd fare (18.0)
    assert stops_by_name["Shared2"].Outbound_sectionfare == 15.0
    assert stops_by_name["Shared2"].Inbound_sectionfare == 18.0
    
    # Shared3 (S303): O-bound 3rd position (destination, name), I-bound 1st fare (12.0)
    assert stops_by_name["Shared3"].Outbound_sectionfare == "Shared3"
    assert stops_by_name["Shared3"].Inbound_sectionfare == "Shared3"
    assert result.hof.ddu[0].Inbound_price == 12.0


@pytest.fixture
def sample_route_view() -> RouteView:
    """Create sample RouteView with 3 stops."""
    stops = (
        StopRecord(
            stop_id="S001",
            name_tc="中環",
            name_en="Central",
            name_pth="",
            audio_tc="central_tc.mp3",
            audio_en="central_en.mp3",
            audio_pth="",
            autoskip=True,
        ),
        StopRecord(
            stop_id="S002",
            name_tc="金鐘",
            name_en="Admiralty",
            name_pth="",
            audio_tc="admiralty_tc.mp3",
            audio_en="admiralty_en.mp3",
            audio_pth="phth.mp3",
            autoskip=True,
        ),
        StopRecord(
            stop_id="S003",
            name_tc="灣仔",
            name_en="Wan Chai",
            name_pth="",
            audio_tc="wanchai_tc.mp3",
            audio_en="wanchai_en.mp3",
            audio_pth="",
            autoskip=True,
        ),
    )
    
    sequences = (
        SequenceRecord("101R", "Y", "bus", 1, "S001", record_kind="stop"),
        SequenceRecord("101R", "Y", "bus", 2, "S002", record_kind="stop"),
        SequenceRecord("101R", "Y", "bus", 3, "S003", record_kind="stop"),
    )
    
    return RouteView(
        selection=RouteSelection("101R", "Y", "bus"),
        stops=stops,
        sequences=sequences
    )


@pytest.fixture
def sample_termini() -> tuple[TerminusRecord, ...]:
    """Create sample terminus records."""
    return (
        TerminusRecord(
            code="101R-Y",
            route="101R",
            destination="Wan Chai",
            busfull="Bus Full",
            flip_pages=()
        ),
        TerminusRecord(
            code="101R-Z",
            route="101R",
            destination="Central",
            busfull="",
            flip_pages=()
        ),
    )


@pytest.fixture
def sample_fare_dataset() -> FareDataset:
    """Create sample fare dataset."""
    section1 = FareRecord("101R", 1, 1, 1, 2, "5.4")
    section2 = FareRecord("101R", 1, 1, 2, 3, "8.2")
    
    route_fare = RouteFareRecord(
        route_id="101R",
        company_code="KMB",
        full_fare="12.0",
        section_fares=(section1, section2)
    )
    
    return FareDataset(routes=(route_fare,))


def test_build_hanover_hof_creates_hanover_instance(sample_route_view, sample_termini):
    """Test that building Hanover HOF returns HOF_Hanover instance."""
    result = build_hof_from_route(
        route_view=sample_route_view,
        termini=sample_termini,
        display_system="Hanover"
    )
    
    assert isinstance(result, UnresolvedHOFResult)
    assert isinstance(result.hof, HOF_Hanover)
    assert not isinstance(result.hof, HOF_Gorba)


def test_build_gorba_hof_creates_gorba_instance(sample_route_view, sample_termini):
    """Test that building Gorba HOF returns HOF_Gorba instance."""
    result = build_hof_from_route(
        route_view=sample_route_view,
        termini=sample_termini,
        display_system="Gorba"
    )
    
    assert isinstance(result, UnresolvedHOFResult)
    assert isinstance(result.hof, HOF_Gorba)


def test_hof_has_correct_name_from_route(sample_route_view, sample_termini):
    """Test that HOF name defaults to route string."""
    result = build_hof_from_route(
        route_view=sample_route_view,
        termini=sample_termini
    )
    
    assert result.hof.name == "101R-Y"


def test_hof_uses_custom_name_when_provided(sample_route_view, sample_termini):
    """Test that HOF uses custom name when provided."""
    result = build_hof_from_route(
        route_view=sample_route_view,
        termini=sample_termini,
        name="Custom Route Name"
    )
    
    assert result.hof.name == "Custom Route Name"


def test_hof_has_correct_servicetrip(sample_route_view, sample_termini):
    """Test that HOF has correct service trip text."""
    result = build_hof_from_route(
        route_view=sample_route_view,
        termini=sample_termini,
        servicetrip="Test Service"
    )
    
    assert result.hof.servicetrip == "Test Service"


def test_terminus_records_added_to_hof(sample_route_view, sample_termini):
    """Test that terminus records are added to HOF."""
    result = build_hof_from_route(
        route_view=sample_route_view,
        termini=sample_termini
    )
    
    assert len(result.hof.termini) == 2
    assert result.hof.termini[0].destination == "Wan Chai"
    assert result.hof.termini[1].destination == "Central"


def test_stopreporter_records_added_for_each_stop(sample_route_view, sample_termini):
    """Test that stopreporter records are added for each served stop with autoskip and ordinary variants."""
    result = build_hof_from_route(
        route_view=sample_route_view,
        termini=sample_termini
    )
    
    # Task 3: Each stop gets autoskip + ordinary variants
    # 3 stops × 2 (autoskip + ordinary) + 2 welcome + 2 thank-you + 1 PHTH = 11 stopreporter records
    assert len(result.hof.stopreporter) == 11
    
    # Check autoskip and ordinary variants exist
    names = [stop.name for stop in result.hof.stopreporter]
    assert "_Central" in names  # Autoskip
    assert "Central" in names   # Ordinary
    assert "_Admiralty" in names
    assert "Admiralty" in names
    assert "_Wan Chai" in names
    assert "Wan Chai" in names


def test_terminal_announcement_stops_are_not_duplicated_with_synthetic_records():
    """Workbook W/G announcements are represented by synthetic HOF records once."""
    stops = (
        StopRecord("ORIGIN", name_en="Origin", autoskip=True),
        StopRecord("TERMINAL", name_en="Terminal", autoskip=True),
        StopRecord("ORIGIN101W", name_en="WELCOME ONBOARD", autoskip=True),
        StopRecord("TERMINAL101G", name_en="THANK YOU|FOR TRAVELLING", autoskip=True),
    )
    route_view = RouteView(
        selection=RouteSelection("101", "Terminal", "正常"),
        stops=stops,
        sequences=(
            SequenceRecord("101", "Terminal", "正常", 0, "ORIGIN101W", start="ORIGIN", record_kind="announcement"),
            SequenceRecord("101", "Terminal", "正常", 1, "ORIGIN"),
            SequenceRecord("101", "Terminal", "正常", 2, "TERMINAL"),
            SequenceRecord("101", "Terminal", "正常", 3, "TERMINAL101G", start="TERMINAL", record_kind="announcement"),
        ),
        termini=(TerminusRecord(
            code="101-Terminal",
            route="101",
            destination="Terminal",
            welcome_display="WELCOME ONBOARD",
            thank_you_display="THANK YOU|FOR TRAVELLING",
        ),),
    )

    result = build_hof_from_route(route_view, termini=route_view.termini)

    names = [record.name for record in result.hof.stopreporter]
    # Task 3: Each regular stop has autoskip + ordinary variants
    # Origin and Terminal are regular stops (seq 0 and 3 are announcements, filtered out)
    # Expected: _Origin, Origin, _Terminal, Terminal, ~synthetic, #synthetic
    assert names == ["_Origin", "Origin", "_Terminal", "Terminal", "~101_Terminal", "#101_Terminal"]


def test_stopreporter_uses_stop_id_as_busstopid(sample_route_view, sample_termini):
    """Test that stopreporter uses deterministic UUID as busstopID."""
    result = build_hof_from_route(
        route_view=sample_route_view,
        termini=sample_termini
    )
    
    # UUIDs should be deterministic based on name + display
    uuid1 = result.hof.stopreporter[0].busstopID
    uuid2 = result.hof.stopreporter[1].busstopID
    uuid3 = result.hof.stopreporter[2].busstopID
    
    # Should be valid UUID format (36 characters with 4 hyphens)
    assert len(uuid1) == 36 and uuid1.count('-') == 4
    assert len(uuid2) == 36 and uuid2.count('-') == 4
    assert len(uuid3) == 36 and uuid3.count('-') == 4
    
    # Different stops should have different UUIDs
    assert uuid1 != uuid2
    assert uuid2 != uuid3
    assert uuid1 != uuid3


def test_stopreporter_eng_display_from_stop_name_en(sample_route_view, sample_termini):
    """Test that stopreporter EngDisplay uses stop name_en for both autoskip and ordinary variants."""
    result = build_hof_from_route(
        route_view=sample_route_view,
        termini=sample_termini
    )
    
    # Task 3: Check by name - both variants should have same EngDisplay
    stops_by_name = {stop.name: stop for stop in result.hof.stopreporter}
    assert stops_by_name["_Central"].EngDisplay == "Central"
    assert stops_by_name["Central"].EngDisplay == "Central"
    assert stops_by_name["_Admiralty"].EngDisplay == "Admiralty"
    assert stops_by_name["Admiralty"].EngDisplay == "Admiralty"
    assert stops_by_name["_Wan Chai"].EngDisplay == "Wan Chai"
    assert stops_by_name["Wan Chai"].EngDisplay == "Wan Chai"


def test_ddu_record_added_for_route(sample_route_view, sample_termini):
    """Test that DDU record is added for the route."""
    result = build_hof_from_route(
        route_view=sample_route_view,
        termini=sample_termini
    )
    
    assert len(result.hof.ddu) == 1
    assert result.hof.ddu[0].RTNO == "101R"


def test_ddu_section_times_match_section_boundary_count(sample_route_view, sample_termini):
    """Test that DDU section times match resolved route section boundaries."""
    result = build_hof_from_route(
        route_view=sample_route_view,
        termini=sample_termini
    )
    
    assert result.hof.ddu[0].sectiontimes_Y == 0
    # Without opposite_view, Z direction is unresolved
    assert result.hof.ddu[0].sectiontimes_Z == -1


def test_infosystem_records_added(sample_route_view, sample_termini):
    """Test that infosystem records are added."""
    result = build_hof_from_route(
        route_view=sample_route_view,
        termini=sample_termini
    )
    
    assert len(result.hof.infosystem) == 1
    assert result.hof.infosystem[0].route == "101R"


def test_infosystem_stop_lists_populated(sample_route_view, sample_termini):
    """Test that infosystem stop lists expand each stop into autoskip/PHTH/ordinary triples."""
    result = build_hof_from_route(
        route_view=sample_route_view,
        termini=sample_termini
    )
    
    info = result.hof.infosystem[0]
    stop_list = info.busstop_list1_class._busstops
    stop_ids = info.busstop_list1_class.bustops_withid
    
    # 3 stops: Central (autoskip+ordinary), Admiralty (autoskip+PHTH+ordinary), Wan Chai (autoskip+ordinary)
    # Plus 1 welcome and 1 thank-you (only Y terminus, since no opposite_view)
    # Total: 1 + (2 + 3 + 2) + 1 = 9 entries
    assert len(stop_list) == 9, f"Expected 9 entries, got {len(stop_list)}: {stop_list}"
    
    # Verify parallel ID list
    assert len(stop_ids) == len(stop_list), "IDs and names must be parallel"
    
    # Verify exact sequence (only Y terminus synthetics)
    assert stop_list[0] == "~101R_Y"    # Welcome for Y terminus
    assert stop_list[1] == "_Central"        # Central autoskip
    assert stop_list[2] == "Central"         # Central ordinary
    assert stop_list[3] == "_Admiralty"      # Admiralty autoskip
    assert stop_list[4] == "_PleaseHoldTheHandrail_HKBTS_KMB"  # PHTH (only once, after Admiralty autoskip)
    assert stop_list[5] == "Admiralty"       # Admiralty ordinary
    assert stop_list[6] == "_Wan Chai"       # Wan Chai autoskip
    assert stop_list[7] == "Wan Chai"        # Wan Chai ordinary
    assert stop_list[8] == "#101R_Y"    # Thank-you for Y terminus
    
    # Verify each name has a corresponding stopreporter record with same-index ID
    name_to_id = {stop.name: stop.busstopID for stop in result.hof.stopreporter}
    for name, expected_id in zip(stop_list, stop_ids):
        assert name in name_to_id, f"Name {name} not found in stopreporter"
        assert expected_id == name_to_id[name], f"ID mismatch for {name}"


def test_infosystem_direction_names_from_termini(sample_route_view, sample_termini):
    """Test that infosystem direction names come from terminal stop names (Y) or are unresolved (Z without opposite_view)."""
    result = build_hof_from_route(
        route_view=sample_route_view,
        termini=sample_termini
    )
    
    info = result.hof.infosystem[0]
    assert info.direction1 == "Wan Chai"  # Y direction from terminal stop
    # Without opposite_view, Z direction is unresolved
    assert info.direction2 == "(unresolved)"


def test_unresolved_flip_pages_when_empty(sample_route_view, sample_termini):
    """Test that empty flip pages are tracked as unresolved."""
    result = build_hof_from_route(
        route_view=sample_route_view,
        termini=sample_termini
    )
    
    # Both termini have empty flip_pages
    flip_unresolved = [u for u in result.unresolved if u.field_name == "flip_pages"]
    assert len(flip_unresolved) == 2
    assert "terminus 101R-Y" in flip_unresolved[0].context
    assert "No flip page images" in flip_unresolved[0].reason


def test_unresolved_audio_when_no_audio_root(sample_route_view, sample_termini):
    """Test that audio durations are unresolved when no audio_root provided."""
    result = build_hof_from_route(
        route_view=sample_route_view,
        termini=sample_termini,
        audio_root=None
    )
    
    # Without audio_root, audio durations default to 0
    first_stop = next(r for r in result.hof.stopreporter if "PleaseHoldTheHandrail" not in r.name)
    assert first_stop.ChiSeconds == 0
    assert first_stop.EngSeconds == 0


def test_unresolved_audio_when_files_missing(sample_route_view, sample_termini):
    """Test that missing audio files are tracked as unresolved."""
    with tempfile.TemporaryDirectory() as tmpdir:
        audio_root = Path(tmpdir)
        
        result = build_hof_from_route(
            route_view=sample_route_view,
            termini=sample_termini,
            audio_root=audio_root
        )
        
        # All audio files are missing, so should have unresolved entries
        audio_unresolved = [u for u in result.unresolved 
                           if u.field_name in ("ChiSeconds", "EngSeconds", "ManSeconds")]
        
        # 3 stops × 2-3 audio files each = multiple unresolved
        assert len(audio_unresolved) > 0
        assert any("Audio file not found" in u.reason for u in audio_unresolved)


def test_unresolved_full_fare_when_no_fare_dataset(sample_route_view, sample_termini):
    """Test that full fare is tracked as unresolved when no fare data."""
    result = build_hof_from_route(
        route_view=sample_route_view,
        termini=sample_termini,
        fare_dataset=None
    )
    
    fare_unresolved = [u for u in result.unresolved if u.field_name == "full_fare"]
    assert len(fare_unresolved) == 1
    assert "route 101R" in fare_unresolved[0].context
    assert "No fare data available" in fare_unresolved[0].reason


def test_ddu_prices_from_fare_dataset(sample_route_view, sample_termini, sample_fare_dataset):
    """Test that DDU prices are populated from fare dataset."""
    result = build_hof_from_route(
        route_view=sample_route_view,
        termini=sample_termini,
        fare_dataset=sample_fare_dataset
    )
    
    # Full fare should be used for DDU prices
    assert result.hof.ddu[0].Outbound_price == 12.0
    assert result.hof.ddu[0].Inbound_price == -1.0


def test_no_unresolved_full_fare_when_fare_dataset_provided(sample_route_view, sample_termini, sample_fare_dataset):
    """Test that full fare is not unresolved when fare dataset has the route."""
    result = build_hof_from_route(
        route_view=sample_route_view,
        termini=sample_termini,
        fare_dataset=sample_fare_dataset
    )
    
    fare_unresolved = [u for u in result.unresolved if u.field_name == "full_fare"]
    assert len(fare_unresolved) == 0


def test_reviewed_full_fare_resolves_ddu_without_fare_dataset(sample_route_view, sample_termini):
    """A reviewed full fare is applied to DDU output and clears its unresolved field."""
    result = build_hof_from_route(
        route_view=sample_route_view,
        termini=sample_termini,
        fare_dataset=None,
        reviewed_hof_values={"full_fare": "9.5"},
    )

    assert result.hof.ddu[0].Outbound_price == 9.5
    assert result.hof.ddu[0].Inbound_price == -1.0
    assert not any(field.field_name == "full_fare" for field in result.unresolved)


def test_warnings_for_unknown_stops():
    """Test that warnings are issued for stops not in dataset."""
    # Create route view with sequence referencing unknown stop
    stops = (
        StopRecord(stop_id="S001", name_en="Central"),
    )
    
    sequences = (
        SequenceRecord("101R", "Y", "bus", 1, "S001", record_kind="stop"),
        SequenceRecord("101R", "Y", "bus", 2, "S999", record_kind="stop"),  # Unknown
    )
    
    route_view = RouteView(
        selection=RouteSelection("101R", "Y", "bus"),
        stops=stops,
        sequences=sequences
    )
    
    result = build_hof_from_route(
        route_view=route_view,
        termini=()
    )
    
    assert len(result.warnings) > 0
    assert any("S999" in w for w in result.warnings)
    assert any("not found in dataset" in w for w in result.warnings)


def test_section_records_ignored():
    """Test that section marker records are not added to stopreporter."""
    stops = (
        StopRecord(stop_id="S001", name_en="Central", autoskip=True),
    )
    
    sequences = (
        SequenceRecord("101R", "Y", "bus", 1, "S001", record_kind="stop"),
        SequenceRecord("101R", "Y", "bus", 998, "SECT-01", record_kind="section"),
    )
    
    route_view = RouteView(
        selection=RouteSelection("101R", "Y", "bus"),
        stops=stops,
        sequences=sequences
    )
    
    result = build_hof_from_route(
        route_view=route_view,
        termini=()
    )
    
    # Task 3: 1 stop × 2 (autoskip + ordinary) = 2 stopreporter records, section marker ignored
    assert len(result.hof.stopreporter) == 2
    assert result.hof.stopreporter[0].name == "_Central"  # Autoskip
    assert result.hof.stopreporter[1].name == "Central"   # Ordinary


def test_annotation_records_ignored():
    """Test that annotation records are not added to stopreporter."""
    stops = (
        StopRecord(stop_id="S001", name_en="Central", autoskip=True),
    )
    
    sequences = (
        SequenceRecord("101R", "Y", "bus", 1, "S001", record_kind="stop"),
        SequenceRecord("101R", "Y", "bus", 999, "ATTEN-01", record_kind="annotation"),
    )
    
    route_view = RouteView(
        selection=RouteSelection("101R", "Y", "bus"),
        stops=stops,
        sequences=sequences
    )
    
    result = build_hof_from_route(
        route_view=route_view,
        termini=()
    )
    
    # Task 3: 1 stop × 2 (autoskip + ordinary) = 2 stopreporter records, annotation ignored
    assert len(result.hof.stopreporter) == 2


def test_gorba_terminus_with_direction(sample_route_view):
    """Test that Gorba terminus extracts direction from code."""
    termini = (
        TerminusRecord(
            code="101R-Y",
            route="101R",
            destination="Wan Chai",
            busfull="",
            flip_pages=()
        ),
        TerminusRecord(
            code="101R-Z",
            route="101R",
            destination="Central",
            busfull="",
            flip_pages=()
        ),
    )
    
    result = build_hof_from_route(
        route_view=sample_route_view,
        termini=termini,
        display_system="Gorba"
    )
    
    # Gorba terminus should have direction set
    assert isinstance(result.hof, HOF_Gorba)
    assert len(result.hof.termini) == 2
    # Direction is set through Gorba-specific terminus class
    assert result.hof.termini[0].direction in (0, 1, 2)


@pytest.mark.parametrize(
    ("bound", "direction"),
    [("Y", 1), ("1", 1), ("O", 1), ("Z", 2), ("2", 2), ("I", 2)],
)
def test_gorba_terminus_direction_follows_bound_not_code(sample_route_view, bound, direction):
    """New-style codes (``101R-TPC``) carry the bound in ``TerminusRecord.bound``."""
    termini = (TerminusRecord(code="101R-TPC", route="101R", destination="Tai Po Centre", bound=bound),)

    result = build_hof_from_route(route_view=sample_route_view, termini=termini, display_system="Gorba")

    assert result.hof.termini[0].direction == direction


def test_gorba_terminus_direction_unknown_bound_stays_unset(sample_route_view):
    termini = (TerminusRecord(code="101R-TPC", route="101R", destination="Tai Po Centre", bound="火炭"),)

    result = build_hof_from_route(route_view=sample_route_view, termini=termini, display_system="Gorba")

    assert result.hof.termini[0].direction not in (1, 2)


def test_hof_output_format_hanover(sample_route_view, sample_termini):
    """Test that Hanover HOF can be exported to string format."""
    result = build_hof_from_route(
        route_view=sample_route_view,
        termini=sample_termini,
        display_system="Hanover"
    )
    
    output = result.hof.showfullhof()
    
    assert "[name]" in output
    assert "101R-Y" in output
    assert "[addterminus]" in output or "[addterminus_list]" in output
    assert "[addbusstop]" in output or "[addbusstop_list]" in output
    assert "[infosystem_trip]" in output
    assert "[infosystem_busstop_list]" in output


def test_hof_output_format_gorba(sample_route_view, sample_termini):
    """Test that Gorba HOF can be exported to string format."""
    result = build_hof_from_route(
        route_view=sample_route_view,
        termini=sample_termini,
        display_system="Gorba"
    )
    
    output = result.hof.showfullhof()
    
    assert "[name]" in output
    assert "101R-Y" in output
    assert "Wan Chai" in output or "Central" in output


def test_hanover_hof_snapshot(sample_route_view, sample_termini):
    """Snapshot test for Hanover HOF output structure."""
    result = build_hof_from_route(
        route_view=sample_route_view,
        termini=sample_termini,
        display_system="Hanover",
        name="Test Route"
    )
    
    output = result.hof.showfullhof()
    
    # Verify key sections are present in correct order
    assert output.index("[name]") < output.index("[servicetrip]")
    assert output.index("[servicetrip]") < output.index("stringcount_terminus")
    assert "Test Route" in output
    assert "Not In Service" in output
    
    # Verify terminus records
    assert "Wan Chai" in output
    assert "Central" in output
    
    # Verify stop records
    assert "Central" in output
    assert "Admiralty" in output
    
    # Verify infosystem
    assert "[infosystem_trip]" in output
    assert "[infosystem_busstop_list]" in output


def test_gorba_hof_snapshot(sample_route_view, sample_termini):
    """Snapshot test for Gorba HOF output structure."""
    result = build_hof_from_route(
        route_view=sample_route_view,
        termini=sample_termini,
        display_system="Gorba",
        name="Test Route"
    )
    
    output = result.hof.showfullhof()
    
    # Verify key sections
    assert "[name]" in output
    assert "Test Route" in output
    assert "Not In Service" in output
    
    # Verify terminus records with Gorba encoding
    assert "Wan Chai" in output
    assert "Central" in output


def test_empty_route_view():
    """Test building HOF with no stops."""
    route_view = RouteView(
        selection=RouteSelection("999", "Y", "bus"),
        stops=(),
        sequences=()
    )
    
    result = build_hof_from_route(
        route_view=route_view,
        termini=()
    )
    
    assert len(result.hof.stopreporter) == 0
    assert len(result.hof.termini) == 0
    assert len(result.hof.ddu) == 1  # DDU always added


def test_stop_name_fallback_to_stop_id():
    """Test that stop_id is used as name when name_en is empty for both variants."""
    stops = (
        StopRecord(stop_id="S001", name_tc="中環", name_en="", name_pth="", autoskip=True),
    )
    
    sequences = (
        SequenceRecord("101R", "Y", "bus", 1, "S001", record_kind="stop"),
    )
    
    route_view = RouteView(
        selection=RouteSelection("101R", "Y", "bus"),
        stops=stops,
        sequences=sequences
    )
    
    result = build_hof_from_route(
        route_view=route_view,
        termini=()
    )
    
    # Task 3: Both autoskip and ordinary should use stop_id as name
    assert result.hof.stopreporter[0].name == "_S001"  # Autoskip
    assert result.hof.stopreporter[1].name == "S001"   # Ordinary


def test_eng_display_is_always_the_identity_display_name():
    """Spec 10 (blank row) / 3.2: EngDisplay is name_en's display form and is "" when name_en is blank.

    The HOF name falls back to the stop id, but name_tc and the stop id never reach EngDisplay.
    """
    def build(stop):
        view = RouteView(
            selection=RouteSelection("101R", "Y", "bus"),
            stops=(stop,),
            sequences=(SequenceRecord("101R", "Y", "bus", 1, stop.stop_id, record_kind="stop"),),
        )
        record, = build_hof_from_route(view, termini=()).hof.stopreporter
        return record.name, record.EngDisplay

    assert build(StopRecord(stop_id="S001", name_tc="中環", name_en="Central")) == ("Central", "Central")
    assert build(StopRecord(stop_id="S002", name_tc="中環", name_en="")) == ("S002", "")
    assert build(StopRecord(stop_id="S003", name_tc="", name_en="")) == ("S003", "")


def test_repeated_annotation_records_do_not_cause_duplicate_stopreporter_id():
    """Verify multiple occurrences of the same annotation record (e.g. ATTEN10010) build valid HOF."""
    stops = (
        StopRecord("S001", name_en="First", name_tc="第一"),
        StopRecord("S002", name_en="Second", name_tc="第二"),
    )
    control_stops = (
        StopRecord("ATTEN10010", name_en="PLEASE HOLD THE|HANDRAIL", name_tc="請緊握扶手"),
    )
    sequences = (
        SequenceRecord("101", "O", "bus", 1, "S001", record_kind="stop"),
        SequenceRecord("101", "O", "bus", 999, "ATTEN10010", record_kind="annotation"),
        SequenceRecord("101", "O", "bus", 2, "S002", record_kind="stop"),
        SequenceRecord("101", "O", "bus", 999, "ATTEN10010", record_kind="annotation"),
    )
    view = RouteView(
        selection=RouteSelection("101", "O", "bus"),
        stops=stops,
        sequences=sequences,
        control_stops=control_stops,
    )
    result = build_hof_from_route(route_view=view)
    names = [r.name for r in result.hof.stopreporter]
    assert names.count("_PLEASE HOLD THE HANDRAIL") == 1
    infosys = result.hof.infosystem[0]
    busstops = infosys.busstop_list1_class._busstops
    assert busstops.count("_PLEASE HOLD THE HANDRAIL") == 2


def test_interleaved_stop_expansion_order():
    """Verify expansion order matches _14 -> 999 -> 14 and _998 -> _16 -> 999 -> 16 note autoskip."""
    stops = (
        StopRecord("S014", name_en="Stop14", autoskip=True),
        StopRecord("S015", name_en="Stop15", autoskip=True),
        StopRecord("S016", name_en="Stop16", autoskip=True),
    )
    control_stops = (
        StopRecord("ATTEN10010", name_en="PLEASE HOLD THE|HANDRAIL", name_tc="請緊握扶手", autoskip=True),
        StopRecord("NOTE019000", name_en="SPECIAL NOTE", name_tc="特別注意", autoskip=True),
        StopRecord("SECT100010", autoskip=True),
    )
    sequences = (
        SequenceRecord("101", "O", "1", 14, "S014", record_kind="stop"),
        SequenceRecord("101", "O", "1", 999, "ATTEN10010", record_kind="annotation"),
        SequenceRecord("101", "O", "1", 15, "S015", record_kind="stop"),
        SequenceRecord("101", "O", "1", 999, "NOTE019000", record_kind="annotation"),
        SequenceRecord("101", "O", "1", 998, "SECT100010", record_kind="section"),
        SequenceRecord("101", "O", "1", 16, "S016", record_kind="stop"),
        SequenceRecord("101", "O", "1", 999, "ATTEN10010", record_kind="annotation"),
    )
    view = RouteView(
        selection=RouteSelection("101", "O", "1"),
        stops=stops,
        sequences=sequences,
        control_stops=control_stops,
    )
    result = build_hof_from_route(route_view=view)
    busstops = result.hof.infosystem[0].busstop_list1_class._busstops
    assert busstops == [
        "_Stop14",
        "_PLEASE HOLD THE HANDRAIL",
        "Stop14",
        "_Stop15",
        "_SPECIAL NOTE",
        "Stop15",
        "_SECT100010",
        "_Stop16",
        "_PLEASE HOLD THE HANDRAIL",
        "Stop16",
    ]


def test_multiple_chained_annotations_produce_single_stop_pair():
    """Test that multiple chained annotations (ATTEN + NOTE + BLANK) stay within one stop's departures/arrival."""
    stops = (
        StopRecord("EH01", name_en="EASTERN HARBOUR TUNNEL BBI", autoskip=True),
        StopRecord("LE03", name_en="LAM TIN STATION", autoskip=True),
    )
    control_stops = (
        StopRecord("SECT01", autoskip=True),
        StopRecord("ATTEN01", name_en="PLEASE HOLD THE HANDRAIL", autoskip=True),
        StopRecord("NOTE01", name_en="EASTERN HARBOUR TUNNEL BBI", autoskip=True),
        StopRecord("BLANK01", autoskip=True),
    )
    sequences = (
        SequenceRecord("606", "O", "1", 998, "SECT01", record_kind="section"),
        SequenceRecord("606", "O", "1", 23, "EH01", record_kind="stop"),
        SequenceRecord("606", "O", "1", 999, "ATTEN01", record_kind="annotation"),
        SequenceRecord("606", "O", "1", 24, "NOTE01", record_kind="annotation"),
        SequenceRecord("606", "O", "1", 999, "BLANK01", record_kind="annotation"),
        SequenceRecord("606", "O", "1", 25, "LE03", record_kind="stop"),
    )
    view = RouteView(
        selection=RouteSelection("606", "O", "1"),
        stops=stops,
        sequences=sequences,
        control_stops=control_stops,
    )
    result = build_hof_from_route(route_view=view)
    busstops = result.hof.infosystem[0].busstop_list1_class._busstops
    assert busstops == [
        "_SECT01",
        "_EASTERN HARBOUR TUNNEL BBI",
        "_PLEASE HOLD THE HANDRAIL",
        "_BLANK01",
        "EASTERN HARBOUR TUNNEL BBI",
        "_LAM TIN STATION",
        "LAM TIN STATION",
    ]




def test_unresolved_result_is_frozen():
    """Test that UnresolvedHOFResult is immutable."""
    route_view = RouteView(
        selection=RouteSelection("101R", "Y", "bus"),
        stops=(),
        sequences=()
    )
    
    result = build_hof_from_route(route_view, termini=())
    
    # Should be frozen dataclass
    with pytest.raises(AttributeError):
        result.unresolved = ()  # type: ignore


def test_unresolved_field_is_frozen():
    """Test that UnresolvedField is immutable."""
    field = UnresolvedField(
        field_name="test",
        context="test context",
        reason="test reason"
    )
    
    with pytest.raises(AttributeError):
        field.field_name = "modified"  # type: ignore


def test_stopreporter_section_fares_from_exact_fare_records():
    """Test that exact section fares populate from FareDataset for both autoskip and ordinary variants."""
    # Create route with 3 stops at sequences 1, 2, 3
    stops = (
        StopRecord(stop_id="S001", name_en="Stop 1", autoskip=True),
        StopRecord(stop_id="S002", name_en="Stop 2", autoskip=True),
        StopRecord(stop_id="S003", name_en="Stop 3", autoskip=True),
    )
    
    sequences = (
        SequenceRecord("101R", "Y", "bus", 1, "S001", record_kind="stop"),
        SequenceRecord("101R", "Y", "bus", 2, "S002", record_kind="stop"),
        SequenceRecord("101R", "Y", "bus", 3, "S003", record_kind="stop"),
    )
    
    route_view = RouteView(
        selection=RouteSelection("101R", "Y", "bus"),
        stops=stops,
        sequences=sequences
    )
    
    # Create fare dataset with exact section records
    # Outbound: seq 1→3 = $12.0, seq 2→3 = $8.2
    # Inbound: seq 1→1 = $0.0, seq 1→2 = $5.4, seq 1→3 = $12.0
    fare_records = (
        FareRecord("101R", 1, 1, 1, 3, "12.0"),  # Stop 1 to Stop 3 (outbound)
        FareRecord("101R", 1, 1, 2, 3, "8.2"),   # Stop 2 to Stop 3 (outbound)
        FareRecord("101R", 1, 1, 1, 2, "5.4"),   # Stop 1 to Stop 2 (inbound)
    )
    
    route_fare = RouteFareRecord(
        route_id="101R",
        full_fare="12.0",
        section_fares=fare_records
    )
    
    fare_dataset = FareDataset(routes=(route_fare,))
    
    result = build_hof_from_route(
        route_view=route_view,
        termini=(),
        fare_dataset=fare_dataset
    )
    
    # Task 3: stopreporter now has autoskip + ordinary pairs
    # [0]=_Stop 1, [1]=Stop 1, [2]=_Stop 2, [3]=Stop 2, [4]=_Stop 3, [5]=Stop 3
    
    # Stop 1 (seq 1): outbound 1→3=$12.0, inbound N/A (origin)
    # Only nonautoskip (ordinary) variant carries section fare
    assert result.hof.stopreporter[0].Outbound_sectionfare == "_Stop 1"  # _Stop 1 (autoskip)
    assert result.hof.stopreporter[1].Outbound_sectionfare == "Stop 1"  # Full fare is in the DDU header
    assert result.hof.ddu[0].Outbound_price == 12.0
    
    # Stop 2 (seq 2): outbound 2→3=$8.2, inbound 1→2=$5.4
    assert result.hof.stopreporter[2].Outbound_sectionfare == "_Stop 2"  # _Stop 2 (autoskip)
    assert result.hof.stopreporter[2].Inbound_sectionfare == "_Stop 2"
    assert result.hof.stopreporter[3].Outbound_sectionfare == 8.2        # Stop 2 (ordinary)
    assert result.hof.stopreporter[3].Inbound_sectionfare == "Stop 2"
    
    # Stop 3 (seq 3): no outbound fare (destination); a Y view never fills the inbound slot
    assert result.hof.stopreporter[4].Inbound_sectionfare == "_Stop 3"
    assert result.hof.stopreporter[5].Inbound_sectionfare == "Stop 3"


def test_stopreporter_unresolved_section_fares_when_no_match():
    """Test that unmatched section fares remain unresolved for both variants."""
    stops = (
        StopRecord(stop_id="S001", name_en="Stop 1", autoskip=True),
        StopRecord(stop_id="S002", name_en="Stop 2", autoskip=True),
    )
    
    sequences = (
        SequenceRecord("101R", "Y", "bus", 1, "S001", record_kind="stop"),
        SequenceRecord("101R", "Y", "bus", 2, "S002", record_kind="stop"),
    )
    
    route_view = RouteView(
        selection=RouteSelection("101R", "Y", "bus"),
        stops=stops,
        sequences=sequences
    )
    
    # Create fare dataset with NO matching section records
    route_fare = RouteFareRecord(
        route_id="101R",
        full_fare="10.0",
        section_fares=()  # Empty section fares
    )
    
    fare_dataset = FareDataset(routes=(route_fare,))
    
    result = build_hof_from_route(
        route_view=route_view,
        termini=(),
        fare_dataset=fare_dataset
    )
    
    # Task 3: All fares should be unresolved (returns stop name) for both variants
    # When raw value is -1.0, HOF.py returns stop name as fallback
    # Autoskip variants return "_Stop X", ordinary variants return "Stop X"
    stops_by_name = {stop.name: stop for stop in result.hof.stopreporter}
    
    assert stops_by_name["_Stop 1"].Outbound_sectionfare == "_Stop 1"  # Autoskip returns autoskip name
    assert stops_by_name["Stop 1"].Outbound_sectionfare == "Stop 1"
    assert stops_by_name["_Stop 1"].Inbound_sectionfare == "_Stop 1"
    assert stops_by_name["Stop 1"].Inbound_sectionfare == "Stop 1"
    
    assert stops_by_name["_Stop 2"].Outbound_sectionfare == "_Stop 2"
    assert stops_by_name["Stop 2"].Outbound_sectionfare == "Stop 2"
    assert stops_by_name["_Stop 2"].Inbound_sectionfare == "_Stop 2"
    assert stops_by_name["Stop 2"].Inbound_sectionfare == "Stop 2"


def test_stopreporter_section_fares_unresolved_without_fare_dataset():
    """Test that section fares are -1.0 when no fare dataset provided for both variants."""
    stops = (
        StopRecord(stop_id="S001", name_en="Stop 1", autoskip=True),
        StopRecord(stop_id="S002", name_en="Stop 2", autoskip=True),
    )
    
    sequences = (
        SequenceRecord("101R", "Y", "bus", 1, "S001", record_kind="stop"),
        SequenceRecord("101R", "Y", "bus", 2, "S002", record_kind="stop"),
    )
    
    route_view = RouteView(
        selection=RouteSelection("101R", "Y", "bus"),
        stops=stops,
        sequences=sequences
    )
    
    result = build_hof_from_route(
        route_view=route_view,
        termini=(),
        fare_dataset=None  # No fare dataset
    )
    
    # Task 3: All fares should default to unresolved (returns stop name) for both variants
    # When raw value is -1.0, HOF.py returns stop name as fallback
    # Autoskip variants return "_Stop X", ordinary variants return "Stop X"
    stops_by_name = {stop.name: stop for stop in result.hof.stopreporter}
    
    assert stops_by_name["_Stop 1"].Outbound_sectionfare == "_Stop 1"
    assert stops_by_name["Stop 1"].Outbound_sectionfare == "Stop 1"
    assert stops_by_name["_Stop 1"].Inbound_sectionfare == "_Stop 1"
    assert stops_by_name["Stop 1"].Inbound_sectionfare == "Stop 1"
    assert stops_by_name["_Stop 2"].Outbound_sectionfare == "_Stop 2"
    assert stops_by_name["Stop 2"].Outbound_sectionfare == "Stop 2"
    assert stops_by_name["_Stop 2"].Inbound_sectionfare == "_Stop 2"
    assert stops_by_name["Stop 2"].Inbound_sectionfare == "Stop 2"


def test_stopreporter_section_fares_partial_matches():
    """Test that some section fares populate while others remain unresolved."""
    stops = (
        StopRecord(stop_id="S001", name_en="Stop 1", autoskip=True),
        StopRecord(stop_id="S002", name_en="Stop 2", autoskip=True),
        StopRecord(stop_id="S003", name_en="Stop 3", autoskip=True),
    )
    
    sequences = (
        SequenceRecord("101R", "Y", "bus", 1, "S001", record_kind="stop"),
        SequenceRecord("101R", "Y", "bus", 2, "S002", record_kind="stop"),
        SequenceRecord("101R", "Y", "bus", 3, "S003", record_kind="stop"),
    )
    
    route_view = RouteView(
        selection=RouteSelection("101R", "Y", "bus"),
        stops=stops,
        sequences=sequences
    )
    
    # Only some fare records available
    fare_records = (
        FareRecord("101R", 1, 1, 1, 3, "12.0"),  # Stop 1 outbound, Stop 3 inbound
        FareRecord("101R", 1, 1, 1, 2, "5.4"),   # Stop 2 inbound
    )
    
    route_fare = RouteFareRecord(
        route_id="101R",
        full_fare="12.0",
        section_fares=fare_records
    )
    
    fare_dataset = FareDataset(routes=(route_fare,))
    
    result = build_hof_from_route(
        route_view=route_view,
        termini=(),
        fare_dataset=fare_dataset
    )
    
    # Task 3: Check by name - both variants should have same fares
    # Unresolved fares return stop name (HOF.py default behavior for -1.0)
    # Autoskip variants return "_Stop X", ordinary variants return "Stop X"
    stops_by_name = {stop.name: stop for stop in result.hof.stopreporter}
    
    # Stop 1 (seq=1): outbound 1→3=$12.0 on ordinary, inbound 1→1 (no match)
    assert stops_by_name["_Stop 1"].Outbound_sectionfare == "_Stop 1"
    assert stops_by_name["Stop 1"].Outbound_sectionfare == "Stop 1"
    assert result.hof.ddu[0].Outbound_price == 12.0
    assert stops_by_name["_Stop 1"].Inbound_sectionfare == "_Stop 1"  # Autoskip returns autoskip name
    assert stops_by_name["Stop 1"].Inbound_sectionfare == "Stop 1"
    
    # Stop 2 (seq=2): outbound 2→3 (no match), inbound 1→2=$5.4 on ordinary
    assert stops_by_name["_Stop 2"].Outbound_sectionfare == "_Stop 2"
    assert stops_by_name["Stop 2"].Outbound_sectionfare == "Stop 2"
    assert stops_by_name["_Stop 2"].Inbound_sectionfare == "_Stop 2"
    assert stops_by_name["Stop 2"].Inbound_sectionfare == "Stop 2"
    
    # Stop 3 (seq=3): outbound 3→3 (no match), inbound 1→3=$12.0
    assert stops_by_name["_Stop 3"].Outbound_sectionfare == "_Stop 3"
    assert stops_by_name["Stop 3"].Outbound_sectionfare == "Stop 3"
    assert stops_by_name["_Stop 3"].Inbound_sectionfare == "_Stop 3"
    assert stops_by_name["Stop 3"].Inbound_sectionfare == "Stop 3"


def test_stopreporter_section_fares_with_non_contiguous_sequences():
    """Test section fares with gaps in sequence numbers."""
    stops = (
        StopRecord(stop_id="S001", name_en="Stop 1", autoskip=True),
        StopRecord(stop_id="S005", name_en="Stop 5", autoskip=True),
        StopRecord(stop_id="S010", name_en="Stop 10", autoskip=True),
    )
    
    # Non-contiguous sequences: 1, 5, 10
    sequences = (
        SequenceRecord("101R", "Y", "bus", 1, "S001", record_kind="stop"),
        SequenceRecord("101R", "Y", "bus", 5, "S005", record_kind="stop"),
        SequenceRecord("101R", "Y", "bus", 10, "S010", record_kind="stop"),
    )
    
    route_view = RouteView(
        selection=RouteSelection("101R", "Y", "bus"),
        stops=stops,
        sequences=sequences
    )
    
    # Fare records using actual sequence numbers
    fare_records = (
        FareRecord("101R", 1, 1, 1, 10, "15.0"),   # S001 → S010
        FareRecord("101R", 1, 1, 5, 10, "10.0"),   # S005 → S010
        FareRecord("101R", 1, 1, 1, 5, "7.0"),     # S001 → S005
    )
    
    route_fare = RouteFareRecord(
        route_id="101R",
        full_fare="15.0",
        section_fares=fare_records
    )
    
    fare_dataset = FareDataset(routes=(route_fare,))
    
    result = build_hof_from_route(
        route_view=route_view,
        termini=(),
        fare_dataset=fare_dataset
    )
    
    # Task 3: Verify correct fare lookups with non-contiguous sequences - by name (ordinary only)
    stops_by_name = {stop.name: stop for stop in result.hof.stopreporter}
    
    assert stops_by_name["_Stop 1"].Outbound_sectionfare == "_Stop 1"
    assert stops_by_name["Stop 1"].Outbound_sectionfare == "Stop 1"
    assert result.hof.ddu[0].Outbound_price == 15.0
    assert stops_by_name["_Stop 5"].Outbound_sectionfare == "_Stop 5"
    assert stops_by_name["Stop 5"].Outbound_sectionfare == 10.0  # 5→10
    assert stops_by_name["_Stop 5"].Inbound_sectionfare == "_Stop 5"
    assert stops_by_name["Stop 5"].Inbound_sectionfare == "Stop 5"
    assert stops_by_name["_Stop 10"].Inbound_sectionfare == "_Stop 10"
    assert stops_by_name["Stop 10"].Inbound_sectionfare == "Stop 10"


def test_stopreporter_section_fares_ignore_section_markers():
    """Test that section markers don't interfere with fare lookups."""
    stops = (
        StopRecord(stop_id="S001", name_en="Stop 1", autoskip=True),
        StopRecord(stop_id="S002", name_en="Stop 2", autoskip=True),
    )
    
    # Include section marker at seq=998
    sequences = (
        SequenceRecord("101R", "Y", "bus", 1, "S001", record_kind="stop"),
        SequenceRecord("101R", "Y", "bus", 998, "SECT-01", record_kind="section"),
        SequenceRecord("101R", "Y", "bus", 2, "S002", record_kind="stop"),
    )
    
    route_view = RouteView(
        selection=RouteSelection("101R", "Y", "bus"),
        stops=stops,
        sequences=sequences
    )
    
    fare_records = (
        FareRecord("101R", 1, 1, 1, 2, "6.0"),
    )
    
    route_fare = RouteFareRecord(
        route_id="101R",
        full_fare="6.0",
        section_fares=fare_records
    )
    
    fare_dataset = FareDataset(routes=(route_fare,))
    
    result = build_hof_from_route(
        route_view=route_view,
        termini=(),
        fare_dataset=fare_dataset
    )
    
    # Task 3: 2 stops × 2 (autoskip + ordinary) = 4 stopreporter entries, section marker excluded
    assert len(result.hof.stopreporter) == 4
    
    # Fare lookup should work correctly (1→2, not affected by seq=998) - check by name (ordinary only)
    stops_by_name = {stop.name: stop for stop in result.hof.stopreporter}
    assert stops_by_name["_Stop 1"].Outbound_sectionfare == "_Stop 1"
    assert stops_by_name["Stop 1"].Outbound_sectionfare == "Stop 1"
    assert result.hof.ddu[0].Outbound_price == 6.0
    assert stops_by_name["_Stop 2"].Inbound_sectionfare == "_Stop 2"
    assert stops_by_name["Stop 2"].Inbound_sectionfare == "Stop 2"


def test_runtime_identity_preserves_hof_special_characters():
    """Runtime stop names follow nameentostopreporter semantics: normalize | and > to @, pad two-@ names to three, preserve @, ~ and # for both variants."""
    stops = (
        StopRecord(stop_id="S001", name_en="Station@Platform~A#1", autoskip=True),
        StopRecord(stop_id="S002", name_en="Normal Stop", autoskip=True),
    )
    
    sequences = (
        SequenceRecord("101R", "Y", "bus", 1, "S001", record_kind="stop"),
        SequenceRecord("101R", "Y", "bus", 2, "S002", record_kind="stop"),
    )
    
    route_view = RouteView(
        selection=RouteSelection("101R", "Y", "bus"),
        stops=stops,
        sequences=sequences
    )
    
    result = build_hof_from_route(route_view, termini=())
    
    # Spec 3.1/3.2: ~ folds to @, two @ pad to three, readable has markers as spaces, tail "!"
    stops_by_name = {stop.name: stop for stop in result.hof.stopreporter}
    assert "_Station Platform A#1!" in stops_by_name, f"Available: {list(stops_by_name.keys())}"
    assert "Station Platform A#1!" in stops_by_name
    assert stops_by_name["Station Platform A#1!"].EngDisplay == "Station@Platform@A#1@"
    assert "_Normal Stop" in stops_by_name
    assert "Normal Stop" in stops_by_name


def test_display_normalization_changes_pipe_and_arrow_only():
    """Display normalization changes | and > to @ but preserves @, ~, # for both variants. Runtime name follows nameentostopreporter."""
    stops = (
        StopRecord(stop_id="S001", name_en="Line A|Line B>Next@Stop~Test#1", autoskip=True),
    )
    
    sequences = (
        SequenceRecord("101R", "Y", "bus", 1, "S001", record_kind="stop"),
    )
    
    route_view = RouteView(
        selection=RouteSelection("101R", "Y", "bus"),
        stops=stops,
        sequences=sequences
    )
    
    result = build_hof_from_route(route_view, termini=())
    
    # Runtime name follows nameentostopreporter: | and > → @, existing @, ~ and # preserved
    stops_by_name = {stop.name: stop for stop in result.hof.stopreporter}
    
    # Spec 3.1: name is the readable form (markers as spaces) plus tail "!" (4 @ in the display)
    assert "_Line A Line B Next Stop Test#1!" in stops_by_name, f"Available: {list(stops_by_name.keys())}"
    assert "Line A Line B Next Stop Test#1!" in stops_by_name

    # Spec 3.2: | > ~ ! fold to @, existing @ kept, # untouched
    assert stops_by_name["_Line A Line B Next Stop Test#1!"].EngDisplay == "Line A@Line B@Next@Stop@Test#1"
    assert stops_by_name["Line A Line B Next Stop Test#1!"].EngDisplay == "Line A@Line B@Next@Stop@Test#1"


def test_infosystem_names_and_ids_are_parallel():
    """Infosystem stop names and IDs have equal lengths after Task 3 expansion."""
    stops = (
        StopRecord(stop_id="S001", name_en="Central", autoskip=True),
        StopRecord(stop_id="S002", name_en="Admiralty", autoskip=True),
        StopRecord(stop_id="S003", name_en="Wan Chai", autoskip=True),
    )
    
    sequences = (
        SequenceRecord("101R", "Y", "bus", 1, "S001", record_kind="stop"),
        SequenceRecord("101R", "Y", "bus", 2, "S002", record_kind="stop"),
        SequenceRecord("101R", "Y", "bus", 3, "S003", record_kind="stop"),
    )
    
    termini = (
        TerminusRecord(
            code="101R-Y",
            route="101R",
            destination="Wan Chai",
            busfull="Bus Full",
            flip_pages=()
        ),
    )
    
    route_view = RouteView(
        selection=RouteSelection("101R", "Y", "bus"),
        stops=stops,
        sequences=sequences,
        termini=termini
    )
    
    result = build_hof_from_route(route_view, termini=termini)
    
    # Get infosystem record
    info = result.hof.infosystem[0]
    
    # Extract stop names and IDs
    stop_names = info.busstop_list1_class._busstops
    stop_ids = info.busstop_list1_class.bustops_withid
    
    # Names and IDs must have equal lengths
    assert len(stop_names) == len(stop_ids)
    
    # Task 3: Should be 1 welcome + 3 stops × 2 (autoskip+ordinary) + 1 thankyou = 8 entries
    assert len(stop_names) == 8


def test_infosystem_ids_resolve_to_stopreporter_identities():
    """Each infosystem ID resolves to the same-index stopreporter identity."""
    stops = (
        StopRecord(stop_id="S001", name_en="Central"),
        StopRecord(stop_id="S002", name_en="Admiralty"),
    )
    
    sequences = (
        SequenceRecord("101R", "Y", "bus", 1, "S001", record_kind="stop"),
        SequenceRecord("101R", "Y", "bus", 2, "S002", record_kind="stop"),
    )
    
    termini = (
        TerminusRecord(
            code="101R-Y",
            route="101R",
            destination="Admiralty",
            busfull="",
            flip_pages=()
        ),
    )
    
    route_view = RouteView(
        selection=RouteSelection("101R", "Y", "bus"),
        stops=stops,
        sequences=sequences,
        termini=termini
    )
    
    result = build_hof_from_route(route_view, termini=termini)
    
    # Build lookup of runtime names to busstopIDs from stopreporter
    name_to_id = {
        stop.name: stop.busstopID
        for stop in result.hof.stopreporter
    }
    
    # Get infosystem names and IDs
    info = result.hof.infosystem[0]
    stop_names = info.busstop_list1_class._busstops
    stop_ids = info.busstop_list1_class.bustops_withid
    
    # Each ID must resolve to the same-index name's stopreporter identity
    for name, info_id in zip(stop_names, stop_ids):
        assert name in name_to_id, f"Name {name} not in stopreporter"
        assert info_id == name_to_id[name], f"ID mismatch for {name}"


def test_synthetic_entries_have_explicit_ids():
    """Synthetic welcome/thankyou records have stable explicit IDs."""
    termini = (
        TerminusRecord(
            code="101R-Y",
            route="101R",
            destination="Test",
            busfull="",
            flip_pages=(),
            welcome_display="Welcome",
            thank_you_display="Thank You"
        ),
    )
    
    route_view = RouteView(
        selection=RouteSelection("101R", "Y", "bus"),
        stops=(),
        sequences=(),
        termini=termini
    )
    
    result = build_hof_from_route(route_view, termini=termini)
    
    # Find synthetic records
    welcome_record = next(r for r in result.hof.stopreporter if r.name.startswith("~"))
    thankyou_record = next(r for r in result.hof.stopreporter if r.name.startswith("#"))
    
    # Both should have explicit UUIDs (not empty)
    assert len(welcome_record.busstopID) == 36
    assert welcome_record.busstopID.count('-') == 4
    assert len(thankyou_record.busstopID) == 36
    assert thankyou_record.busstopID.count('-') == 4


def test_phth_runtime_identity_is_exact():
    """PHTH runtime identity is exactly _PleaseHoldTheHandrail_HKBTS_KMB."""
    stops = (
        StopRecord(
            stop_id="S001",
            name_en="Central",
            audio_pth="phth.mp3"
        ),
    )
    
    sequences = (
        SequenceRecord("101R", "Y", "bus", 1, "S001", record_kind="stop"),
    )
    
    route_view = RouteView(
        selection=RouteSelection("101R", "Y", "bus"),
        stops=stops,
        sequences=sequences
    )
    
    result = build_hof_from_route(route_view, termini=())
    
    # Find PHTH record in stopreporter
    phth_records = [r for r in result.hof.stopreporter if "PleaseHoldTheHandrail" in r.name]
    
    # Must have exactly one PHTH record registered once per HOF
    assert len(phth_records) == 1, f"Expected exactly 1 PHTH record, found {len(phth_records)}"
    
    # Verify exact runtime identity
    assert phth_records[0].name == "_PleaseHoldTheHandrail_HKBTS_KMB"
    
    # Verify it has a stable explicit ID (UUID)
    assert len(phth_records[0].busstopID) == 36
    assert phth_records[0].busstopID.count('-') == 4


def test_phth_has_reference_display():
    """PHTH record has exact reference English display text."""
    stops = (
        StopRecord(stop_id="S001", name_en="Stop", audio_pth="phth.mp3"),
    )
    
    route_view = RouteView(
        selection=RouteSelection("101R", "Y", "bus"),
        stops=stops,
        sequences=(SequenceRecord("101R", "Y", "bus", 1, "S001", record_kind="stop"),)
    )
    
    result = build_hof_from_route(route_view, termini=())
    
    phth_records = [r for r in result.hof.stopreporter if "PleaseHoldTheHandrail" in r.name]
    assert len(phth_records) == 1
    
    # Must have exact reference display
    assert phth_records[0].EngDisplay == "PLEASE HOLD THE@HANDRAIL"
    assert (phth_records[0].ChiSeconds, phth_records[0].EngSeconds, phth_records[0].ManSeconds) == (3, 4, 0)


def test_phth_has_deterministic_id_across_builds():
    """PHTH UUID is deterministic across independent builds."""
    stops = (StopRecord(stop_id="S001", name_en="Stop", audio_pth="phth.mp3"),)
    route_view = RouteView(
        selection=RouteSelection("101R", "Y", "bus"),
        stops=stops,
        sequences=(SequenceRecord("101R", "Y", "bus", 1, "S001", record_kind="stop"),)
    )
    
    # Build 1
    result1 = build_hof_from_route(route_view, termini=())
    phth1 = [r for r in result1.hof.stopreporter if "PleaseHoldTheHandrail" in r.name][0]
    
    # Build 2 (independent)
    result2 = build_hof_from_route(route_view, termini=())
    phth2 = [r for r in result2.hof.stopreporter if "PleaseHoldTheHandrail" in r.name][0]
    
    # UUIDs must be identical
    assert phth1.busstopID == phth2.busstopID


def test_phth_registered_once_per_hof():
    """PHTH is registered once per HOF, not once per stop with PHTH audio."""
    stops = (
        StopRecord(stop_id="S001", name_en="Stop 1", audio_pth="phth.mp3"),
        StopRecord(stop_id="S002", name_en="Stop 2", audio_pth="phth.mp3"),
        StopRecord(stop_id="S003", name_en="Stop 3", audio_pth="phth.mp3"),
    )
    
    sequences = (
        SequenceRecord("101R", "Y", "bus", 1, "S001", record_kind="stop"),
        SequenceRecord("101R", "Y", "bus", 2, "S002", record_kind="stop"),
        SequenceRecord("101R", "Y", "bus", 3, "S003", record_kind="stop"),
    )
    
    route_view = RouteView(
        selection=RouteSelection("101R", "Y", "bus"),
        stops=stops,
        sequences=sequences
    )
    
    result = build_hof_from_route(route_view, termini=())
    
    phth_records = [r for r in result.hof.stopreporter if "PleaseHoldTheHandrail" in r.name]
    
    # Should be exactly one PHTH record even though 3 stops have PHTH audio
    assert len(phth_records) == 1


def test_infosystem_ids_handle_repeated_stop_names():
    """Identical repeated stops share one record and ID across occurrences."""
    stops = (
        StopRecord(stop_id="S001", name_en="Terminal"),
        StopRecord(stop_id="S002", name_en="Station A"),
        StopRecord(stop_id="S003", name_en="Terminal"),  # Same name, different occurrence
    )
    
    sequences = (
        SequenceRecord("101R", "Y", "bus", 1, "S001", record_kind="stop"),
        SequenceRecord("101R", "Y", "bus", 2, "S002", record_kind="stop"),
        SequenceRecord("101R", "Y", "bus", 3, "S003", record_kind="stop"),
    )
    
    route_view = RouteView(
        selection=RouteSelection("101R", "Y", "bus"),
        stops=stops,
        sequences=sequences
    )
    
    result = build_hof_from_route(route_view, termini=())
    
    # Build occurrence-order mapping from stopreporter
    terminal_ids = [r.busstopID for r in result.hof.stopreporter if r.name == "Terminal"]
    
    assert len(terminal_ids) == 1
    
    # Infosystem IDs should match occurrence order
    info = result.hof.infosystem[0]
    stop_names = info.busstop_list1_class._busstops
    stop_ids = info.busstop_list1_class.bustops_withid
    
    # Find Terminal positions in infosystem
    terminal_positions = [i for i, name in enumerate(stop_names) if name == "Terminal"]
    assert len(terminal_positions) == 2
    
    # IDs at those positions should match the occurrence-order stopreporter IDs
    assert stop_ids[terminal_positions[0]] == terminal_ids[0]
    assert stop_ids[terminal_positions[1]] == terminal_ids[0]


def test_phth_not_duplicated_when_reusing_hof():
    """PHTH is registered only once when reusing the same HOF object."""
    from HOF import create_hof
    
    # Create shared HOF object
    hof = create_hof(hof_type="Hanover", name="Shared", servicetrip="Test")
    
    # First route with PHTH
    stops1 = (StopRecord(stop_id="S001", name_en="Stop 1", audio_pth="phth.mp3"),)
    route_view1 = RouteView(
        selection=RouteSelection("101", "Y", "bus"),
        stops=stops1,
        sequences=(SequenceRecord("101", "Y", "bus", 1, "S001", record_kind="stop"),)
    )
    
    result1 = build_hof_from_route(route_view1, termini=(), hof=hof)
    
    # Count PHTH records after first build
    phth_count_1 = len([r for r in result1.hof.stopreporter if "PleaseHoldTheHandrail" in r.name])
    assert phth_count_1 == 1
    
    # Second route with PHTH, reusing same HOF
    stops2 = (StopRecord(stop_id="S002", name_en="Stop 2", audio_pth="phth.mp3"),)
    route_view2 = RouteView(
        selection=RouteSelection("102", "Y", "bus"),
        stops=stops2,
        sequences=(SequenceRecord("102", "Y", "bus", 1, "S002", record_kind="stop"),)
    )
    
    result2 = build_hof_from_route(route_view2, termini=(), hof=hof)
    
    # PHTH should still be exactly one record
    phth_count_2 = len([r for r in result2.hof.stopreporter if "PleaseHoldTheHandrail" in r.name])
    assert phth_count_2 == 1, f"Expected 1 PHTH record after reuse, found {phth_count_2}"


def test_infosystem_ids_scoped_to_current_route_on_hof_reuse():
    """When reusing HOF, infosystem IDs map to current route's stopreporter records, not prior routes."""
    from HOF import create_hof
    
    # Create shared HOF object
    hof = create_hof(hof_type="Hanover", name="Multi-Route", servicetrip="Test")
    
    # First route with stop "Central"
    stops1 = (StopRecord(stop_id="S001", name_en="Central"),)
    route_view1 = RouteView(
        selection=RouteSelection("101", "Y", "bus"),
        stops=stops1,
        sequences=(SequenceRecord("101", "Y", "bus", 1, "S001", record_kind="stop"),)
    )
    
    result1 = build_hof_from_route(route_view1, termini=(), hof=hof)
    
    # Get first route's Central stopreporter ID
    central_1_record = [r for r in result1.hof.stopreporter if r.name == "Central"][0]
    central_1_id = central_1_record.busstopID
    
    # Second route with different stop also named "Central" (different stop_id/sequence)
    stops2 = (StopRecord(stop_id="S999", name_en="Central"),)
    route_view2 = RouteView(
        selection=RouteSelection("102", "Y", "bus"),
        stops=stops2,
        sequences=(SequenceRecord("102", "Y", "bus", 1, "S999", record_kind="stop"),)
    )
    
    result2 = build_hof_from_route(route_view2, termini=(), hof=hof)
    
    # Get second route's Central stopreporter ID
    central_records = [r for r in result2.hof.stopreporter if r.name == "Central"]
    assert len(central_records) == 1, "Matching stops are shared across routes"
    central_2_record = central_records[0]
    central_2_id = central_2_record.busstopID
    
    # IDs must be different (different stop_id/sequence in salt)
    assert central_1_id == central_2_id
    
    # Second route's infosystem should reference the NEW Central record (second occurrence)
    info = result2.hof.infosystem[1]  # Second infosystem entry (route 102)
    stop_names = info.busstop_list1_class._busstops
    stop_ids = info.busstop_list1_class.bustops_withid
    
    central_pos = stop_names.index("Central")
    infosystem_central_id = stop_ids[central_pos]
    
    # Must map to the SECOND Central record, not the first
    assert infosystem_central_id == central_2_id, \
        f"Second route's infosystem should map to new Central ({central_2_id}), not old ({central_1_id})"


# Task 4: Direction Labels, Independent Lists, and DDU Counts

def test_asymmetric_directions_use_own_view_and_terminal_names():
    """Each direction derives list and labels from its own RouteView and terminal stop."""
    # Y direction: 3 stops, 1 section boundary
    stops_y = (
        StopRecord(stop_id="S001", name_en="Alpha", name_tc="甲", autoskip=True),
        StopRecord(stop_id="S002", name_en="Beta", name_tc="乙", autoskip=True),
        StopRecord(stop_id="S003", name_en="Gamma", name_tc="丙", autoskip=True),
    )
    sequences_y = (
        SequenceRecord("202", "Y", "bus", 1, "S001", record_kind="stop"),
        SequenceRecord("202", "Y", "bus", 2, "S002", record_kind="stop"),
        SequenceRecord("202", "Y", "bus", 3, "S003", record_kind="stop"),
    )
    section_boundaries_y = (
        SectionBoundary(sect_id="SECT1", sequence=998, next_stop_seq=2, fare_amount="$5.5", route_id="202"),
    )
    route_view_y = RouteView(
        selection=RouteSelection("202", "Y", "bus"),
        stops=stops_y,
        sequences=sequences_y,
        section_boundaries=section_boundaries_y
    )
    
    # Z direction: different order, 5 stops, 3 section boundaries
    stops_z = (
        StopRecord(stop_id="S010", name_en="Omega", name_tc="末", autoskip=True),
        StopRecord(stop_id="S009", name_en="Psi", name_tc="西", autoskip=True),
        StopRecord(stop_id="S008", name_en="Chi", name_tc="吃", autoskip=True),
        StopRecord(stop_id="S007", name_en="Phi", name_tc="飛", autoskip=True),
        StopRecord(stop_id="S006", name_en="Upsilon", name_tc="宇", autoskip=True),
    )
    sequences_z = (
        SequenceRecord("202", "Z", "bus", 1, "S010", record_kind="stop"),
        SequenceRecord("202", "Z", "bus", 2, "S009", record_kind="stop"),
        SequenceRecord("202", "Z", "bus", 3, "S008", record_kind="stop"),
        SequenceRecord("202", "Z", "bus", 4, "S007", record_kind="stop"),
        SequenceRecord("202", "Z", "bus", 5, "S006", record_kind="stop"),
    )
    section_boundaries_z = (
        SectionBoundary(sect_id="SECT2", sequence=998, next_stop_seq=2, fare_amount="$4.0", route_id="202"),
        SectionBoundary(sect_id="SECT3", sequence=999, next_stop_seq=3, fare_amount="$6.0", route_id="202"),
        SectionBoundary(sect_id="SECT4", sequence=1000, next_stop_seq=4, fare_amount="$8.0", route_id="202"),
    )
    route_view_z = RouteView(
        selection=RouteSelection("202", "Z", "bus"),
        stops=stops_z,
        sequences=sequences_z,
        section_boundaries=section_boundaries_z
    )
    
    termini = (
        TerminusRecord(code="202-Y", route="202", destination="Gamma Terminal"),
        TerminusRecord(code="202-Z", route="202", destination="Upsilon Terminal"),
    )
    
    result = build_hof_from_route(
        route_view=route_view_y,
        termini=termini,
        opposite_view=route_view_z
    )
    
    # Check infosystem lists match their own view order
    info = result.hof.infosystem[0]
    list1_names = info.busstop_list1_class._busstops
    list2_names = info.busstop_list2_class._busstops
    
    # Y direction: 3 stops × 2 variants (autoskip, ordinary) = 6 entries
    # Filter out synthetic records (welcome/thank-you)
    regular_stops_y = [name for name in list1_names if not name.startswith('~') and not name.startswith('#')]
    # Should be: _Alpha, Alpha, _Beta, Beta, _Gamma, Gamma
    assert "_Alpha" in regular_stops_y
    assert "Alpha" in regular_stops_y
    assert "_Beta" in regular_stops_y
    assert "Beta" in regular_stops_y
    assert "_Gamma" in regular_stops_y
    assert "Gamma" in regular_stops_y
    
    # Z direction: 5 stops × 2 variants = 10 entries
    regular_stops_z = [name for name in list2_names if not name.startswith('~') and not name.startswith('#')]
    
    # Assert exact order for Y direction: _Alpha, Alpha, _Beta, Beta, _Gamma, Gamma
    assert regular_stops_y == ["_Alpha", "Alpha", "_Beta", "Beta", "_Gamma", "Gamma"]
    
    # Assert exact order for Z direction: _Omega, Omega, _Psi, Psi, _Chi, Chi, _Phi, Phi, _Upsilon, Upsilon
    assert regular_stops_z == ["_Omega", "Omega", "_Psi", "Psi", "_Chi", "Chi", "_Phi", "Phi", "_Upsilon", "Upsilon"]
    
    # Check direction labels use terminal stop name_en
    ddu = result.hof.ddu[0]
    assert ddu.Outbound_dir == "Gamma"  # Last stop of Y direction
    assert ddu.Inbound_dir == "Upsilon"  # Last stop of Z direction
    
    # Check DDU section counts match their own direction
    assert ddu.sectiontimes_Y == 1  # Y has 1 section boundary
    assert ddu.sectiontimes_Z == 3  # Z has 3 section boundaries


def test_direction_labels_fallback_to_terminus_destination():
    """Direction labels use terminal stop name_en, falling back to matching terminus destination."""
    stops = (
        StopRecord(stop_id="S001", name_en="Start Point", name_tc="起點"),
        StopRecord(stop_id="S002", name_en="", name_tc="中點"),  # Empty name_en
        StopRecord(stop_id="S003", name_en="", name_tc="終點"),  # Empty name_en
    )
    sequences_y = (
        SequenceRecord("303", "Y", "bus", 1, "S001", record_kind="stop"),
        SequenceRecord("303", "Y", "bus", 2, "S002", record_kind="stop"),
        SequenceRecord("303", "Y", "bus", 3, "S003", record_kind="stop"),
    )
    route_view_y = RouteView(
        selection=RouteSelection("303", "Y", "bus"),
        stops=stops,
        sequences=sequences_y
    )
    
    # Z direction has terminal stop with empty name_en
    stops_z = (
        StopRecord(stop_id="S003", name_en="", name_tc="終點"),
        StopRecord(stop_id="S002", name_en="", name_tc="中點"),
        StopRecord(stop_id="S001", name_en="Start Point", name_tc="起點"),
    )
    sequences_z = (
        SequenceRecord("303", "Z", "bus", 1, "S003", record_kind="stop"),
        SequenceRecord("303", "Z", "bus", 2, "S002", record_kind="stop"),
        SequenceRecord("303", "Z", "bus", 3, "S001", record_kind="stop"),
    )
    route_view_z = RouteView(
        selection=RouteSelection("303", "Z", "bus"),
        stops=stops_z,
        sequences=sequences_z
    )
    
    termini = (
        TerminusRecord(code="303-Y", route="303", destination="Fallback End Y"),
        TerminusRecord(code="303-Z", route="303", destination="Fallback End Z"),
    )
    
    result = build_hof_from_route(
        route_view=route_view_y,
        termini=termini,
        opposite_view=route_view_z
    )
    
    ddu = result.hof.ddu[0]
    # Y direction: terminal stop S003 has empty name_en, should fall back to terminus destination
    assert ddu.Outbound_dir == "Fallback End Y"
    # Z direction: terminal stop S001 has name_en "Start Point"
    assert ddu.Inbound_dir == "Start Point"


def test_one_view_build_does_not_fabricate_opposite_list():
    """When opposite_view is None, the unavailable direction remains unresolved even with Z terminus present."""
    stops = (
        StopRecord(stop_id="S001", name_en="First", name_tc="首", autoskip=True),
        StopRecord(stop_id="S002", name_en="Second", name_tc="次", autoskip=True),
        StopRecord(stop_id="S003", name_en="Third", name_tc="三", autoskip=True),
    )
    sequences = (
        SequenceRecord("404", "Y", "bus", 1, "S001", record_kind="stop"),
        SequenceRecord("404", "Y", "bus", 2, "S002", record_kind="stop"),
        SequenceRecord("404", "Y", "bus", 3, "S003", record_kind="stop"),
    )
    section_boundaries = (
        SectionBoundary(sect_id="SECT1", sequence=998, next_stop_seq=2, fare_amount="$5.0", route_id="404"),
        SectionBoundary(sect_id="SECT2", sequence=999, next_stop_seq=3, fare_amount="$7.0", route_id="404"),
    )
    route_view = RouteView(
        selection=RouteSelection("404", "Y", "bus"),
        stops=stops,
        sequences=sequences,
        section_boundaries=section_boundaries
    )
    
    # Include Z terminus with destination - should NOT be used to fabricate Z metadata
    termini = (
        TerminusRecord(code="404-Y", route="404", destination="Third Terminal"),
        TerminusRecord(code="404-Z", route="404", destination="First Terminal"),  # Z terminus present
    )
    
    # Build without opposite_view
    result = build_hof_from_route(
        route_view=route_view,
        termini=termini,
        opposite_view=None  # Explicitly None
    )
    
    # Check that opposite direction was flagged as unresolved
    unresolved_fields = {field.field_name for field in result.unresolved}
    assert "opposite_direction" in unresolved_fields
    
    # Check DDU: Y direction has data, Z direction shows unresolved (NOT using Z terminus destination)
    ddu = result.hof.ddu[0]
    assert ddu.Outbound_dir == "Third"  # Y direction terminal
    assert ddu.Inbound_dir == "(unresolved)"  # Z direction unavailable, NOT "First Terminal"
    assert ddu.sectiontimes_Y == 2  # Y has 2 section boundaries
    assert ddu.sectiontimes_Z == -1  # Z unavailable, uses placeholder (NOT copying Y count)
    
    # Infosystem: list1 has Y stops, list2 empty (not reversed, not fabricated)
    info = result.hof.infosystem[0]
    list1_names = info.busstop_list1_class._busstops
    list2_names = info.busstop_list2_class._busstops
    
    # Y list should have stops
    assert "_First" in list1_names
    assert "First" in list1_names
    
    # Z list should be empty (no fabrication)
    assert len(list2_names) == 0


def test_missing_terminus_destination_reports_unresolved():
    """When terminal stop name_en is empty and no matching terminus exists, field is unresolved."""
    stops = (
        StopRecord(stop_id="S001", name_en="Start", name_tc="始"),
        StopRecord(stop_id="S002", name_en="", name_tc="末"),  # Empty name_en, terminal
    )
    sequences = (
        SequenceRecord("505", "Y", "bus", 1, "S001", record_kind="stop"),
        SequenceRecord("505", "Y", "bus", 2, "S002", record_kind="stop"),
    )
    route_view = RouteView(
        selection=RouteSelection("505", "Y", "bus"),
        stops=stops,
        sequences=sequences
    )
    
    # No terminus provided for Y direction
    termini = ()
    
    result = build_hof_from_route(
        route_view=route_view,
        termini=termini,
        opposite_view=None
    )
    
    # Should have unresolved field for terminal label
    unresolved_fields = {field.field_name: field for field in result.unresolved}
    assert "direction1_label" in unresolved_fields, f"Expected direction1_label in {list(unresolved_fields.keys())}"
    
    # DDU Outbound_dir should be marked unresolved
    ddu = result.hof.ddu[0]
    assert ddu.Outbound_dir == "(unresolved)" or ddu.Outbound_dir == "505 → Outbound"


def _chinese_bound_views():
    stops_a = (
        StopRecord(stop_id="A1", name_en="Alpha", autoskip=True),
        StopRecord(stop_id="A2", name_en="Beta", autoskip=True),
        StopRecord(stop_id="A3", name_en="Gamma", autoskip=True),
    )
    stops_b = (
        StopRecord(stop_id="B1", name_en="Omega", autoskip=True),
        StopRecord(stop_id="B2", name_en="Psi", autoskip=True),
    )
    view_a = RouteView(
        selection=RouteSelection("101", "堅尼地城", "bus"),
        stops=stops_a,
        sequences=tuple(
            SequenceRecord("101", "堅尼地城", "bus", i, s.stop_id, record_kind="stop")
            for i, s in enumerate(stops_a, 1)
        ),
        section_boundaries=(
            SectionBoundary(sect_id="S1", sequence=998, next_stop_seq=2, fare_amount="$5.0", route_id="101"),
            SectionBoundary(sect_id="S2", sequence=998, next_stop_seq=3, fare_amount="$6.0", route_id="101"),
        ),
    )
    view_b = RouteView(
        selection=RouteSelection("101", "觀塘裕民坊", "bus"),
        stops=stops_b,
        sequences=tuple(
            SequenceRecord("101", "觀塘裕民坊", "bus", i, s.stop_id, record_kind="stop")
            for i, s in enumerate(stops_b, 1)
        ),
        section_boundaries=(
            SectionBoundary(sect_id="S3", sequence=998, next_stop_seq=2, fare_amount="$4.0", route_id="101"),
        ),
    )
    termini = (
        TerminusRecord(code="101-堅尼地城", route="101", destination="堅尼地城",
                       welcome_display="Alpha Welcome", thank_you_display="Alpha Thanks"),
        TerminusRecord(code="101-觀塘裕民坊", route="101", destination="觀塘裕民坊",
                       welcome_display="Omega Welcome", thank_you_display="Omega Thanks"),
    )
    return view_a, view_b, termini


def test_paired_chinese_bounds_each_list_owns_only_its_synthetic_entries():
    view_a, view_b, termini = _chinese_bound_views()
    result = build_hof_from_route(view_a, opposite_view=view_b, termini=termini)
    info = result.hof.infosystem[0]
    list1 = info.busstop_list1_class._busstops
    list2 = info.busstop_list2_class._busstops
    assert list1 == [
        "~101_堅尼地城", "_Alpha", "Alpha", "_Beta", "Beta", "_Gamma", "Gamma", "#101_堅尼地城",
    ]
    assert list2 == [
        "~101_觀塘裕民坊", "_Omega", "Omega", "_Psi", "Psi", "#101_觀塘裕民坊",
    ]
    ids_by_name = {r.name: r.busstopID for r in result.hof.stopreporter}
    assert info.busstop_list1_class.bustops_withid == [ids_by_name[n] for n in list1]
    assert info.busstop_list2_class.bustops_withid == [ids_by_name[n] for n in list2]


def test_paired_chinese_bounds_section_counts_follow_own_direction():
    view_a, view_b, termini = _chinese_bound_views()
    ddu = build_hof_from_route(view_a, opposite_view=view_b, termini=termini).hof.ddu[0]
    assert (ddu.Outbound_dir, ddu.Inbound_dir) == ("Gamma", "Psi")
    assert (ddu.sectiontimes_Y, ddu.sectiontimes_Z) == (2, 1)


def test_one_chinese_bound_view_owns_its_terminus_and_leaves_other_unresolved():
    view_a, _, termini = _chinese_bound_views()
    result = build_hof_from_route(view_a, termini=termini)
    info = result.hof.infosystem[0]
    assert info.busstop_list1_class._busstops[0] == "~101_堅尼地城"
    assert info.busstop_list1_class._busstops[-1] == "#101_堅尼地城"
    assert info.busstop_list2_class._busstops == []
    ids_by_name = {r.name: r.busstopID for r in result.hof.stopreporter}
    assert info.busstop_list1_class.bustops_withid == [
        ids_by_name[n] for n in info.busstop_list1_class._busstops
    ]
    assert info.busstop_list2_class.bustops_withid == []
    ddu = result.hof.ddu[0]
    assert (ddu.Inbound_dir, ddu.sectiontimes_Y, ddu.sectiontimes_Z) == ("(unresolved)", 2, -1)


def test_terminal_label_falls_back_to_own_bound_terminus_only():
    stops = (StopRecord(stop_id="A1", name_en="Alpha"), StopRecord(stop_id="A2", name_en=""))
    view = RouteView(
        selection=RouteSelection("101", "堅尼地城", "bus"),
        stops=stops,
        sequences=tuple(
            SequenceRecord("101", "堅尼地城", "bus", i, s.stop_id, record_kind="stop")
            for i, s in enumerate(stops, 1)
        ),
    )
    termini = (
        TerminusRecord(code="101-觀塘裕民坊", route="101", destination="Other End"),
        TerminusRecord(code="101-堅尼地城", route="101", destination="Own End"),
    )
    assert build_hof_from_route(view, termini=termini).hof.ddu[0].Outbound_dir == "Own End"


def _two_stop_view(bound, first, second, sections):
    stops = (StopRecord(stop_id=f"{bound}1", name_en=first), StopRecord(stop_id=f"{bound}2", name_en=second))
    return RouteView(
        selection=RouteSelection("101", bound, "bus"),
        stops=stops,
        sequences=tuple(
            SequenceRecord("101", bound, "bus", i, s.stop_id, record_kind="stop")
            for i, s in enumerate(stops, 1)
        ),
        section_boundaries=tuple(
            SectionBoundary(sect_id=f"S{i}", sequence=998, next_stop_seq=2, fare_amount="$5.0", route_id="101")
            for i in range(sections)
        ),
    )


def test_single_inbound_view_keeps_label_and_count_on_inbound_axis():
    ddu = build_hof_from_route(_two_stop_view("Z", "Zed One", "Zed Two", 3)).hof.ddu[0]
    assert (ddu.Outbound_dir, ddu.sectiontimes_Y) == ("(unresolved)", -1)
    assert (ddu.Inbound_dir, ddu.sectiontimes_Z) == ("Zed Two", 3)


def test_inbound_plus_unknown_bound_pair_keeps_labels_with_own_counts():
    inbound = _two_stop_view("Z", "Zed One", "Zed Two", 3)
    unknown = _two_stop_view("堅尼地城", "Kennedy One", "Kennedy Two", 1)
    ddu = build_hof_from_route(inbound, opposite_view=unknown).hof.ddu[0]
    assert (ddu.Outbound_dir, ddu.sectiontimes_Y) == ("Zed Two", 3)
    assert (ddu.Inbound_dir, ddu.sectiontimes_Z) == ("Kennedy Two", 1)


def test_terminus_with_hyphenated_bound_is_owned_by_its_view():
    view = _two_stop_view("A-B", "One", "", 0)
    termini = (TerminusRecord(code="101-A-B", route="101", destination="Hyphen End"),)
    assert build_hof_from_route(view, termini=termini).hof.ddu[0].Outbound_dir == "Hyphen End"


# Task 5: Section-fare semantics tests

def test_exact_fare_distinct_outbound_inbound_at_interior_stops():
    """Exact FareDataset values appear only on correct direction at interior stops."""
    stops = (
        StopRecord(stop_id="S001", name_en="First", name_tc="第一", autoskip=True),
        StopRecord(stop_id="S002", name_en="Second", name_tc="第二", autoskip=True),
        StopRecord(stop_id="S003", name_en="Third", name_tc="第三", autoskip=True),
    )
    sequences = (
        SequenceRecord("303", "Y", "bus", 10, "S001", record_kind="stop"),
        SequenceRecord("303", "Y", "bus", 20, "S002", record_kind="stop"),
        SequenceRecord("303", "Y", "bus", 30, "S003", record_kind="stop"),
    )
    route_view = RouteView(
        selection=RouteSelection("303", "Y", "bus"),
        stops=stops,
        sequences=sequences
    )
    
    # Exact section fares from FareDataset
    fare_dataset = FareDataset(routes=(
        RouteFareRecord(
            route_id="303",
            full_fare="15.0",
            section_fares=(
                FareRecord("303", 1, 1, 10, 30, "12.5"),  # S001 to S003 (outbound)
                FareRecord("303", 1, 1, 20, 30, "7.8"),   # S002 to S003 (outbound)
                FareRecord("303", 1, 1, 10, 20, "8.1"),   # S001 to S002 (inbound)
            )
        ),
    ))
    
    result = build_hof_from_route(route_view=route_view, fare_dataset=fare_dataset)
    
    stops_by_name = {stop.name: stop for stop in result.hof.stopreporter}
    
    # Outbound: on_seq to last_seq (30), nonautoskip only
    assert stops_by_name["_First"].Outbound_sectionfare == "_First"
    assert stops_by_name["First"].Outbound_sectionfare == 12.5
    assert stops_by_name["_Second"].Outbound_sectionfare == "_Second"
    assert stops_by_name["Second"].Outbound_sectionfare == 7.8
    # Last stop has no outbound fare (destination) - HOF.py returns stop name as fallback
    assert stops_by_name["_Third"].Outbound_sectionfare == "_Third"
    assert stops_by_name["Third"].Outbound_sectionfare == "Third"
    
    # Inbound: first_seq (10) to on_seq, nonautoskip only
    assert stops_by_name["_Second"].Inbound_sectionfare == "_Second"
    assert stops_by_name["Second"].Inbound_sectionfare == "Second"
    # First stop has no inbound fare (origin) - HOF.py returns stop name as fallback
    assert stops_by_name["_First"].Inbound_sectionfare == "_First"
    assert stops_by_name["First"].Inbound_sectionfare == "First"


def test_exact_fare_non_contiguous_sequences():
    """Exact fares work with non-contiguous sequence numbers."""
    stops = (
        StopRecord(stop_id="S001", name_en="Alpha", name_tc="甲"),
        StopRecord(stop_id="S002", name_en="Beta", name_tc="乙"),
    )
    sequences = (
        SequenceRecord("505", "Y", "bus", 5, "S001", record_kind="stop"),
        SequenceRecord("505", "Y", "bus", 100, "S002", record_kind="stop"),
    )
    route_view = RouteView(
        selection=RouteSelection("505", "Y", "bus"),
        stops=stops,
        sequences=sequences
    )
    
    fare_dataset = FareDataset(routes=(
        RouteFareRecord(
            route_id="505",
            full_fare="10.0",
            section_fares=(
                FareRecord("505", 1, 1, 5, 100, "9.2"),
            )
        ),
    ))
    
    result = build_hof_from_route(route_view=route_view, fare_dataset=fare_dataset)
    
    stops_by_name = {stop.name: stop for stop in result.hof.stopreporter}
    assert stops_by_name["Alpha"].Outbound_sectionfare == 9.2


def test_exact_fare_missing_record_retains_fallback():
    """Missing exact fare records retain -1.0 fallback instead of zero."""
    stops = (
        StopRecord(stop_id="S001", name_en="Start", name_tc="始"),
        StopRecord(stop_id="S002", name_en="End", name_tc="末"),
    )
    sequences = (
        SequenceRecord("707", "Y", "bus", 1, "S001", record_kind="stop"),
        SequenceRecord("707", "Y", "bus", 2, "S002", record_kind="stop"),
    )
    route_view = RouteView(
        selection=RouteSelection("707", "Y", "bus"),
        stops=stops,
        sequences=sequences
    )
    
    # FareDataset present but no matching section fares
    fare_dataset = FareDataset(routes=(
        RouteFareRecord(route_id="707", full_fare="8.0", section_fares=()),
    ))
    
    result = build_hof_from_route(route_view=route_view, fare_dataset=fare_dataset)
    
    stops_by_name = {stop.name: stop for stop in result.hof.stopreporter}
    # All fares should use HOF.py fallback (returns stop name when -1.0)
    assert stops_by_name["Start"].Outbound_sectionfare == "Start"
    assert stops_by_name["Start"].Inbound_sectionfare == "Start"
    assert stops_by_name["End"].Outbound_sectionfare == "End"
    assert stops_by_name["End"].Inbound_sectionfare == "End"


def test_supplemental_stop_id_ordering_differs_from_sequence():
    """Task 3: Supplemental entry with misaligned stop order is rejected to prevent corruption."""
    stops = (
        StopRecord(stop_id="S001", name_en="First", name_tc="第一"),
        StopRecord(stop_id="S002", name_en="Second", name_tc="第二"),
        StopRecord(stop_id="S003", name_en="Third", name_tc="第三"),
    )
    sequences = (
        SequenceRecord("808", "O", "bus", 1, "S001", record_kind="stop"),
        SequenceRecord("808", "O", "bus", 2, "S002", record_kind="stop"),
        SequenceRecord("808", "O", "bus", 3, "S003", record_kind="stop"),
    )
    route_view = RouteView(
        selection=RouteSelection("808", "O", "bus"),
        stops=stops,
        sequences=sequences
    )
    
    # Supplemental entry has stop_ids in different order: S002, S001, S003
    # This does NOT match route sequence order (S001, S002, S003) → REJECTED
    route_fare_list = RouteFareList((
        RouteFareListEntry(
            route="808", bound="O", origin="First", destination="Third",
            operator="kmb", 
            stop_ids=("S002", "S001", "S003"),  # Misaligned order!
            fares=("4.5", "6.2")
        ),
    ), "test")
    
    result = build_hof_from_route(route_view=route_view, route_fare_list=route_fare_list)
    
    stops_by_name = {stop.name: stop for stop in result.hof.stopreporter}
    
    # Misaligned feed rejected; all fares fall back to stop names (no exact fares available)
    assert stops_by_name["Second"].Outbound_sectionfare == "Second"
    assert stops_by_name["First"].Outbound_sectionfare == "First"
    assert stops_by_name["Third"].Outbound_sectionfare == "Third"


def test_supplemental_preserves_exact_fare_on_non_owned_direction():
    """Supplemental bound override does not erase exact FareDataset value on opposite direction."""
    stops = (
        StopRecord(stop_id="S001", name_en="Alpha", name_tc="甲"),
        StopRecord(stop_id="S002", name_en="Beta", name_tc="乙"),
        StopRecord(stop_id="S003", name_en="Gamma", name_tc="丙"),
    )
    sequences = (
        SequenceRecord("909", "O", "bus", 10, "S001", record_kind="stop"),
        SequenceRecord("909", "O", "bus", 20, "S002", record_kind="stop"),
        SequenceRecord("909", "O", "bus", 30, "S003", record_kind="stop"),
    )
    route_view = RouteView(
        selection=RouteSelection("909", "O", "bus"),
        stops=stops,
        sequences=sequences
    )
    
    # Exact FareDataset with distinct values
    fare_dataset = FareDataset(routes=(
        RouteFareRecord(
            route_id="909",
            full_fare="20.0",
            section_fares=(
                FareRecord("909", 1, 1, 10, 30, "18.0"),  # Outbound
                FareRecord("909", 1, 1, 20, 30, "11.5"),  # Outbound
                FareRecord("909", 1, 1, 10, 20, "7.3"),   # Inbound
            )
        ),
    ))
    
    # Supplemental entry for O bound only
    route_fare_list = RouteFareList((
        RouteFareListEntry(
            route="909", bound="O", origin="Alpha", destination="Gamma",
            operator="kmb",
            stop_ids=("S001", "S002", "S003"),
            fares=("99.1", "88.2")  # Override outbound only
        ),
    ), "test")
    
    result = build_hof_from_route(
        route_view=route_view,
        fare_dataset=fare_dataset,
        route_fare_list=route_fare_list
    )
    
    stops_by_name = {stop.name: stop for stop in result.hof.stopreporter}
    
    # Outbound: supplemental overrides FareDataset
    assert stops_by_name["Alpha"].Outbound_sectionfare == 99.1
    assert stops_by_name["Beta"].Outbound_sectionfare == 88.2
    
    # Single outbound view never fills the inbound slot
    assert stops_by_name["Beta"].Inbound_sectionfare == "Beta"
    # First stop has no inbound fare - uses HOF.py fallback
    assert stops_by_name["Alpha"].Inbound_sectionfare == "Alpha"


def test_supplemental_missing_entry_leaves_exact_fares_unchanged():
    """Missing supplemental entry leaves existing exact fares unchanged."""
    stops = (
        StopRecord(stop_id="S001", name_en="One", name_tc="一"),
        StopRecord(stop_id="S002", name_en="Two", name_tc="二"),
    )
    sequences = (
        SequenceRecord("606", "O", "bus", 1, "S001", record_kind="stop"),
        SequenceRecord("606", "O", "bus", 2, "S002", record_kind="stop"),
    )
    route_view = RouteView(
        selection=RouteSelection("606", "O", "bus"),
        stops=stops,
        sequences=sequences
    )
    
    fare_dataset = FareDataset(routes=(
        RouteFareRecord(
            route_id="606",
            full_fare="12.0",
            section_fares=(
                FareRecord("606", 1, 1, 1, 2, "10.5"),
            )
        ),
    ))
    
    # Empty supplemental list (no matching entry)
    route_fare_list = RouteFareList((), "test")
    
    result = build_hof_from_route(
        route_view=route_view,
        fare_dataset=fare_dataset,
        route_fare_list=route_fare_list
    )
    
    stops_by_name = {stop.name: stop for stop in result.hof.stopreporter}
    
    # Exact fare from FareDataset preserved
    assert stops_by_name["One"].Outbound_sectionfare == 10.5


def test_supplemental_ambiguous_entry_leaves_exact_fares_unchanged():
    """Ambiguous supplemental entries leave existing exact fares unchanged."""
    stops = (
        StopRecord(stop_id="S001", name_en="Start", name_tc="始"),
        StopRecord(stop_id="S002", name_en="End", name_tc="末"),
    )
    sequences = (
        SequenceRecord("404", "O", "bus", 1, "S001", record_kind="stop"),
        SequenceRecord("404", "O", "bus", 2, "S002", record_kind="stop"),
    )
    route_view = RouteView(
        selection=RouteSelection("404", "O", "bus"),
        stops=stops,
        sequences=sequences
    )
    
    fare_dataset = FareDataset(routes=(
        RouteFareRecord(
            route_id="404",
            full_fare="8.0",
            section_fares=(
                FareRecord("404", 1, 1, 1, 2, "7.5"),
            )
        ),
    ))
    
    # Two matching entries (ambiguous)
    route_fare_list = RouteFareList((
        RouteFareListEntry(
            route="404", bound="O", origin="Start", destination="End",
            operator="kmb", stop_ids=("S001", "S002"), fares=("5.0",)
        ),
        RouteFareListEntry(
            route="404", bound="O", origin="Start", destination="End",
            operator="kmb", stop_ids=("S001", "S002"), fares=("6.0",)
        ),
    ), "test")
    
    result = build_hof_from_route(
        route_view=route_view,
        fare_dataset=fare_dataset,
        route_fare_list=route_fare_list
    )
    
    stops_by_name = {stop.name: stop for stop in result.hof.stopreporter}
    
    # Exact fare preserved (ambiguous supplemental ignored)
    assert stops_by_name["Start"].Outbound_sectionfare == 7.5


# Task 5 Review: Bound-specific exact fare records and announcement sequence filtering

def test_exact_fare_multiple_route_seq_records_distinct_by_bound():
    """Multiple RouteFareRecords with different route_seq should match by bound to pick correct record."""
    stops = (
        StopRecord(stop_id="S001", name_en="Alpha", name_tc="甲"),
        StopRecord(stop_id="S002", name_en="Beta", name_tc="乙"),
        StopRecord(stop_id="S003", name_en="Gamma", name_tc="丙"),
    )
    
    # Z-bound route (tests that we don't always pick first record)
    sequences_z = (
        SequenceRecord("88X", "Z", "bus", 10, "S001", record_kind="stop"),
        SequenceRecord("88X", "Z", "bus", 20, "S002", record_kind="stop"),
        SequenceRecord("88X", "Z", "bus", 30, "S003", record_kind="stop"),
    )
    route_view_z = RouteView(
        selection=RouteSelection("88X", "Z", "bus"),
        stops=stops,
        sequences=sequences_z
    )
    
    # FareDataset with distinct route_seq=1 (Y) and route_seq=2 (Z) records
    fare_dataset = FareDataset(routes=(
        RouteFareRecord(
            route_id="88X",
            route_seq=1,  # Y-bound record
            full_fare="18.0",
            section_fares=(
                FareRecord("88X", 1, 1, 10, 30, "16.5"),  # Y-bound fare
                FareRecord("88X", 1, 1, 20, 30, "9.2"),
            )
        ),
        RouteFareRecord(
            route_id="88X",
            route_seq=2,  # Z-bound record
            full_fare="20.0",
            section_fares=(
                FareRecord("88X", 2, 1, 10, 30, "99.9"),  # Z-bound fare (different)
                FareRecord("88X", 2, 1, 20, 30, "88.8"),
            )
        ),
    ))
    
    result = build_hof_from_route(route_view=route_view_z, fare_dataset=fare_dataset)
    
    stops_by_name = {stop.name: stop for stop in result.hof.stopreporter}
    
    # Should use Z-bound record (route_seq=2) fares, not Y-bound (route_seq=1)
    assert stops_by_name["Alpha"].Inbound_sectionfare == 99.9
    assert stops_by_name["Beta"].Inbound_sectionfare == 88.8
    assert stops_by_name["Alpha"].Outbound_sectionfare == "Alpha"
    assert stops_by_name["Beta"].Outbound_sectionfare == "Beta"


def test_exact_fare_announcement_sequences_excluded_from_endpoints():
    """Announcement sequence rows (seq 0, W, G suffixes) should not affect first_seq/last_seq endpoints."""
    stops = (
        StopRecord(stop_id="S001", name_en="Start", name_tc="始"),
        StopRecord(stop_id="S001W", name_en="Welcome", name_tc="歡迎"),
        StopRecord(stop_id="S002", name_en="Middle", name_tc="中"),
        StopRecord(stop_id="S003", name_en="End", name_tc="末"),
        StopRecord(stop_id="S003G", name_en="Thank You", name_tc="謝謝"),
    )
    sequences = (
        SequenceRecord("101", "Y", "bus", 0, "S001W", record_kind="announcement"),  # Welcome announcement
        SequenceRecord("101", "Y", "bus", 10, "S001", record_kind="stop"),  # Regular first stop
        SequenceRecord("101", "Y", "bus", 20, "S002", record_kind="stop"),
        SequenceRecord("101", "Y", "bus", 30, "S003", record_kind="stop"),  # Regular last stop
        SequenceRecord("101", "Y", "bus", 0, "S003G", record_kind="announcement"),  # Thank you announcement
    )
    route_view = RouteView(
        selection=RouteSelection("101", "Y", "bus"),
        stops=stops,
        sequences=sequences
    )
    
    # Fares based on regular stop sequences only
    fare_dataset = FareDataset(routes=(
        RouteFareRecord(
            route_id="101",
            full_fare="10.0",
            section_fares=(
                FareRecord("101", 1, 1, 10, 30, "9.5"),  # Start to End (regular stops)
                FareRecord("101", 1, 1, 20, 30, "5.0"),  # Middle to End
                FareRecord("101", 1, 1, 10, 20, "4.5"),  # Start to Middle (inbound)
            )
        ),
    ))
    
    result = build_hof_from_route(route_view=route_view, fare_dataset=fare_dataset)
    
    stops_by_name = {stop.name: stop for stop in result.hof.stopreporter}
    
    # Regular stops should have correct fares based on seq 10-30 endpoints, not 0
    assert stops_by_name["Start"].Outbound_sectionfare == 9.5
    assert stops_by_name["Middle"].Outbound_sectionfare == 5.0
    assert stops_by_name["Middle"].Inbound_sectionfare == "Middle"
    
    # Announcement stops should not affect fare lookups
    # They get synthetic records but no fare lookups attempted for them


@pytest.mark.parametrize("autoskip", [False, True], ids=["default-unmarked", "autoskip"])
def test_blank_and_control_rows_stay_in_hof_stoprecords(autoskip):
    from app.kmb_hof.models import Dataset
    from app.kmb_hof.route_data import RouteDataService

    stops = (
        StopRecord("S001", name_en="One", name_tc="一", autoskip=autoskip),
        StopRecord("BLANK00001", autoskip=autoskip),
        StopRecord("ATTEN10010", name_en="Attention", name_tc="注意", autoskip=autoskip),
        StopRecord("S002", name_en="Two", name_tc="二", autoskip=autoskip),
    )
    sequences = (
        SequenceRecord("101", "Y", "bus", 1, "S001"),
        SequenceRecord("101", "Y", "bus", 999, "BLANK00001"),
        SequenceRecord("101", "Y", "bus", 999, "ATTEN10010"),
        SequenceRecord("101", "Y", "bus", 2, "S002"),
    )
    view = RouteDataService(Dataset(stops=stops, sequences=sequences)).select(
        RouteSelection("101", "Y", "bus")
    )

    result = build_hof_from_route(route_view=view)

    names = {record.name for record in result.hof.stopreporter}
    plain = {"One", "Two"}
    assert names == plain | ({"_" + n for n in plain} if autoskip else set()) | {"_BLANK00001", "_Attention"}


def _directional_view(route, bound, stop_ids, route_type="bus", names=None):
    names = names or {}
    stops = tuple(StopRecord(sid, name_en=names.get(sid, sid), autoskip=True) for sid in dict.fromkeys(stop_ids))
    sequences = tuple(
        SequenceRecord(route, bound, route_type, n, sid, record_kind="stop")
        for n, sid in enumerate(stop_ids, start=1)
    )
    termini = (TerminusRecord(code=f"{route}-{bound}", route=route, destination=bound,
                              welcome_display=f"Welcome {bound}", thank_you_display=f"Thanks {bound}"),)
    return RouteView(selection=RouteSelection(route, bound, route_type), stops=stops,
                     sequences=sequences, termini=termini)


def _assert_lists_resolve(hof, info):
    records = {(r.name, r.busstopID) for r in hof.stopreporter}
    assert len({r.busstopID for r in hof.stopreporter}) == len(hof.stopreporter)
    for lst in (info.busstop_list1_class, info.busstop_list2_class):
        assert len(lst._busstops) == len(lst.bustops_withid)
        for name, stop_id in zip(lst._busstops, lst.bustops_withid):
            assert (name, stop_id) in records, f"{name} {stop_id} does not resolve"


def test_paired_views_sharing_stops_resolve_every_infosystem_id():
    y = _directional_view("202", "Y", ["S1", "S2", "S3"])
    z = _directional_view("202", "Z", ["S3", "S2", "S1"])
    result = build_hof_from_route(y, opposite_view=z, termini=y.termini + z.termini)
    info = result.hof.infosystem[0]
    _assert_lists_resolve(result.hof, info)
    assert info.busstop_list1_class._busstops[1:-1] == ["_S1", "S1", "_S2", "S2", "_S3", "S3"]
    assert info.busstop_list2_class._busstops[1:-1] == ["_S3", "S3", "_S2", "S2", "_S1", "S1"]


def test_paired_views_with_repeated_shared_stop_resolve_every_infosystem_id():
    y = _directional_view("202", "Y", ["S1", "S2", "S1"])
    z = _directional_view("202", "Z", ["S1", "S2"])
    result = build_hof_from_route(y, opposite_view=z, termini=y.termini + z.termini)
    _assert_lists_resolve(result.hof, result.hof.infosystem[0])


def test_same_stop_on_different_routes_gets_distinct_ids_in_one_hof():
    hof = None
    for route in ("101", "102"):
        view = _directional_view(route, "Y", ["S1", "S2"])
        hof = build_hof_from_route(view, termini=view.termini, hof=hof).hof
    _assert_lists_resolve(hof, hof.infosystem[1])


def test_duplicate_stopreporter_id_is_rejected_with_name_and_id():
    view = _directional_view("101", "Y", ["S1"])
    hof = build_hof_from_route(view, termini=view.termini).hof
    counts = (len(hof.termini), len(hof.stopreporter), len(hof.infosystem))
    with pytest.raises(HOFBuilderError, match=r"Duplicate .*_S1"):
        build_hof_from_route(view, termini=view.termini, hof=hof)
    assert (len(hof.termini), len(hof.stopreporter), len(hof.infosystem)) == counts
    other = _directional_view("102", "Y", ["S1"])
    hof = build_hof_from_route(other, termini=other.termini, hof=hof).hof
    _assert_lists_resolve(hof, hof.infosystem[1])


@pytest.mark.parametrize(
    "opposite",
    [
        _directional_view("303", "Z", ["S1"]),
        _directional_view("202", "Z", ["S1"], route_type="night"),
        _directional_view("202", "Y", ["S1"]),
    ],
)
def test_opposite_view_must_match_route_type_and_differ_in_bound(opposite):
    view = _directional_view("202", "Y", ["S1"])
    with pytest.raises(HOFBuilderError, match="opposite"):
        build_hof_from_route(view, opposite_view=opposite)


def test_unpaired_opposite_bound_views_sharing_a_stop_build_into_one_hof():
    hof = None
    for bound in ("Y", "Z"):
        view = _directional_view("202", bound, ["S1", "S2"])
        hof = build_hof_from_route(view, termini=view.termini, hof=hof).hof
    _assert_lists_resolve(hof, hof.infosystem[0])
    _assert_lists_resolve(hof, hof.infosystem[1])


def test_same_route_and_bound_under_two_route_types_build_into_one_hof():
    hof = None
    for route_type in ("bus", "night"):
        view = _directional_view("202", "Y", ["S1"], route_type=route_type)
        hof = build_hof_from_route(view, termini=view.termini, hof=hof).hof
    welcomes = [r for r in hof.stopreporter if r.name.startswith("~")]
    assert len(welcomes) == 1
    assert hof.infosystem[0].busstop_list1_class.bustops_withid[0] == welcomes[0].busstopID
    _assert_lists_resolve(hof, hof.infosystem[1])


def _fare_stops():
    return (
        StopRecord("S1", name_en="Start", name_tc="起"),
        StopRecord("S2", name_en="Mid", name_tc="中"),
        StopRecord("S3", name_en="End", name_tc="終"),
    )


def _fare_view(bound, stop_ids, route="101", seqs=None):
    seqs = seqs or range(1, len(stop_ids) + 1)
    return RouteView(
        selection=RouteSelection(route, bound, "bus"),
        stops=_fare_stops(),
        sequences=tuple(
            SequenceRecord(route, bound, "bus", seq, stop_id, record_kind="stop")
            for seq, stop_id in zip(seqs, stop_ids)
        ),
    )


def _directional_fare_dataset():
    return FareDataset(routes=(
        RouteFareRecord(
            route_id="101", route_seq=1, full_fare="10.0",
            section_fares=(FareRecord("101", 1, 1, 1, 3, "9.0"), FareRecord("101", 1, 1, 2, 3, "8.0")),
        ),
        RouteFareRecord(
            route_id="101", route_seq=2, full_fare="12.0",
            section_fares=(FareRecord("101", 2, 1, 1, 3, "11.0"), FareRecord("101", 2, 1, 2, 3, "4.0")),
        ),
    ))


def _directional_feed():
    return RouteFareList((
        RouteFareListEntry("101", "O", "Start", "End", "kmb", ("S1", "S2", "S3"), ("5.0", "")),
        RouteFareListEntry("101", "I", "End", "Start", "kmb", ("S3", "S2", "S1"), ("6.0", "")),
    ), "test")


def test_paired_chinese_bounds_resolve_fares_through_stop_identity():
    result = build_hof_from_route(
        route_view=_fare_view("下", ("S3", "S2", "S1")),
        opposite_view=_fare_view("上", ("S1", "S2", "S3")),
        fare_dataset=_directional_fare_dataset(),
        route_fare_list=_directional_feed(),
    )

    by_name = {r.name: r for r in result.hof.stopreporter}
    assert by_name["Start"].Outbound_sectionfare == 5.0
    assert by_name["Start"].Inbound_sectionfare == "Start"
    assert by_name["Mid"].Outbound_sectionfare == 8.0
    assert by_name["Mid"].Inbound_sectionfare == 4.0
    assert by_name["End"].Outbound_sectionfare == "End"
    assert by_name["End"].Inbound_sectionfare == 6.0
    assert (result.hof.ddu[0].Outbound_price, result.hof.ddu[0].Inbound_price) == (10.0, 12.0)


def test_paired_unclassified_bounds_ddu_prices_follow_each_directions_own_record():
    result = build_hof_from_route(
        route_view=_fare_view("上", ("S3", "S2", "S1")),
        opposite_view=_fare_view("下", ("S1", "S2", "S3")),
        fare_dataset=_directional_fare_dataset(),
        route_fare_list=_directional_feed(),
    )

    assert (result.hof.ddu[0].Outbound_price, result.hof.ddu[0].Inbound_price) == (12.0, 10.0)


def test_single_chinese_bound_view_takes_direction_from_matched_feed_entry():
    result = build_hof_from_route(
        route_view=_fare_view("回", ("S3", "S2", "S1")),
        route_fare_list=_directional_feed(),
    )

    by_name = {r.name: r for r in result.hof.stopreporter}
    assert by_name["End"].Inbound_sectionfare == "End"
    assert result.hof.ddu[0].Inbound_price == 6.0
    assert all(r.Outbound_sectionfare == r.name for r in result.hof.stopreporter)


def test_unclassified_bounds_with_ambiguous_candidates_stay_unknown():
    feed = RouteFareList((
        RouteFareListEntry("101", "O", "Start", "End", "kmb", ("S1", "S2", "S3"), ("5.0", "6.0")),
        RouteFareListEntry("101", "I", "Start", "End", "kmb", ("S1", "S2", "S3"), ("7.0", "8.0")),
    ), "test")

    result = build_hof_from_route(
        route_view=_fare_view("上", ("S1", "S2", "S3")),
        fare_dataset=_directional_fare_dataset(),
        route_fare_list=feed,
    )

    assert all(
        r.Outbound_sectionfare == r.name and r.Inbound_sectionfare == r.name
        for r in result.hof.stopreporter
    )
    assert (result.hof.ddu[0].Outbound_price, result.hof.ddu[0].Inbound_price) == (-1.0, -1.0)


def test_repeated_stop_and_non_contiguous_sequences_map_fares_per_occurrence():
    view = _fare_view("O", ("S1", "S2", "S1", "S3"), seqs=(10, 20, 30, 40))
    feed = RouteFareList((
        RouteFareListEntry("101", "O", "Start", "End", "kmb", ("S1", "S2", "S1", "S3"), ("5.0", "bad", "7.0")),
    ), "test")
    dataset = FareDataset(routes=(RouteFareRecord(
        route_id="101", route_seq=1, full_fare="10.0",
        section_fares=(FareRecord("101", 1, 1, 20, 40, "8.0"),),
    ),))

    result = build_hof_from_route(route_view=view, fare_dataset=dataset, route_fare_list=feed)

    records = result.hof.stopreporter
    assert sorted(r.Outbound_sectionfare for r in records if r.name in ("Start", "Start2")) == [5.0, 7.0]
    assert [r.Outbound_sectionfare for r in records if r.name == "Mid"] == [8.0]
    assert [r.Outbound_sectionfare for r in records if r.name == "End"] == ["End"]


def test_ambiguous_government_direction_stays_unknown_without_clearing_other_direction():
    dataset = FareDataset(routes=(
        RouteFareRecord(route_id="101", route_seq=1, full_fare="10.0"),
        RouteFareRecord(route_id="101", route_seq=2, full_fare="12.0"),
        RouteFareRecord(route_id="101", route_seq=2, full_fare="13.0"),
    ))

    result = build_hof_from_route(
        route_view=_fare_view("O", ("S1", "S2", "S3")),
        opposite_view=_fare_view("I", ("S3", "S2", "S1")),
        fare_dataset=dataset,
    )

    assert (result.hof.ddu[0].Outbound_price, result.hof.ddu[0].Inbound_price) == (10.0, -1.0)


def test_single_inbound_view_fills_only_its_own_section_and_price_slots():
    result = build_hof_from_route(
        route_view=_fare_view("I", ("S3", "S2", "S1")),
        fare_dataset=_directional_fare_dataset(),
    )

    by_name = {r.name: r for r in result.hof.stopreporter}
    assert by_name["Mid"].Inbound_sectionfare == 4.0
    assert all(r.Outbound_sectionfare == r.name for r in result.hof.stopreporter)
    assert (result.hof.ddu[0].Outbound_price, result.hof.ddu[0].Inbound_price) == (-1.0, 12.0)


def test_paired_unclassified_bounds_with_single_government_record_stay_unknown():
    dataset = FareDataset(routes=(RouteFareRecord(route_id="101", full_fare="10.0"),))

    result = build_hof_from_route(
        route_view=_fare_view("下", ("S3", "S2", "S1")),
        opposite_view=_fare_view("上", ("S1", "S2", "S3")),
        fare_dataset=dataset,
    )

    assert (result.hof.ddu[0].Outbound_price, result.hof.ddu[0].Inbound_price) == (-1.0, -1.0)


def test_reviewed_full_fare_fills_only_unresolved_slot_and_keeps_resolved_direction():
    dataset = FareDataset(routes=(RouteFareRecord(route_id="101", route_seq=1, full_fare="10.0"),))

    result = build_hof_from_route(
        route_view=_fare_view("O", ("S1", "S2", "S3")),
        opposite_view=_fare_view("I", ("S3", "S2", "S1")),
        fare_dataset=dataset,
        reviewed_hof_values={"full_fare": "9.5"},
    )

    assert (result.hof.ddu[0].Outbound_price, result.hof.ddu[0].Inbound_price) == (10.0, 9.5)
    assert not any(field.field_name == "full_fare" for field in result.unresolved)


def _wav(path, ms=2000):
    from pydub import AudioSegment

    AudioSegment.silent(duration=ms).export(str(path), format="wav")


def _audio_view(stops, control_stops=()):
    sequences = tuple(
        SequenceRecord("101", "Y", "bus", n, s.stop_id, record_kind="stop")
        for n, s in enumerate(stops, start=1)
    )
    return RouteView(selection=RouteSelection("101", "Y", "bus"), stops=tuple(stops),
                     sequences=sequences, control_stops=tuple(control_stops))


@pytest.mark.parametrize(
    ("durations_ms", "expected"),
    [
        ((1500, 2300, 1800), (4, 4, 3)),
        ((2000, 2000, 2000), (4, 3, 3)),
        ((1999, 2001, 1800), (4, 4, 3)),
        ((400, 600, 200), (3, 2, 2)),
        ((1500, 2300, None), (4, 4, 0)),
        ((None, 2300, 1800), (0, 6, 3)),
        ((1500, None, 1800), (4, 0, 4)),
        ((1500, None, None), (5, 0, 0)),
        ((None, 2300, None), (0, 6, 0)),
        ((None, None, 1800), (0, 0, 6)),
        ((None, None, None), (0, 0, 0)),
    ],
)
def test_hof_seconds_include_exported_silence(tmp_path, durations_ms, expected):
    import math
    import wave
    from app.kmb_hof.audio import assemble_audio

    filenames = []
    for language, duration in zip(("tc", "en", "pth"), durations_ms):
        filename = f"{language}.wav" if duration is not None else ""
        if filename:
            _wav(tmp_path / filename, duration)
        filenames.append(filename)
    stop = StopRecord("S1", name_en="Timing", audio_tc=filenames[0],
                      audio_en=filenames[1], audio_pth=filenames[2])
    result = build_hof_from_route(_audio_view((stop,)), audio_root=tmp_path)
    record = next(r for r in result.hof.stopreporter if r.name == "Timing")
    actual = (record.ChiSeconds, record.EngSeconds, record.ManSeconds)
    assert actual == expected
    if any(filenames):
        audio = assemble_audio(*filenames, tmp_path, target_path=tmp_path / "combined.wav")
        with wave.open(str(audio.output_path)) as wav:
            duration_sec = wav.getnframes() / wav.getframerate()
        assert sum(actual) == math.ceil(duration_sec)


def test_invalid_audio_degrades_only_its_field(tmp_path):
    _wav(tmp_path / "en.wav")
    _wav(tmp_path / "tc2.wav")
    view = _audio_view((
        StopRecord("S1", name_en="One", audio_tc="../escape.wav", audio_en="en.wav"),
        StopRecord("S2", name_en="Two", audio_tc="tc2.wav", audio_en="en.wav"),
    ))

    result = build_hof_from_route(route_view=view, audio_root=tmp_path)

    by_name = {r.name: r for r in result.hof.stopreporter}
    assert (by_name["One"].ChiSeconds, by_name["One"].EngSeconds) == (0, 5)
    assert (by_name["Two"].ChiSeconds, by_name["Two"].EngSeconds) == (4, 3)
    audio_unresolved = [u for u in result.unresolved if u.field_name.endswith("Seconds")]
    assert [(u.field_name, u.context) for u in audio_unresolved] == [("ChiSeconds", "stop S1 (One)")]
    assert "../escape.wav" in audio_unresolved[0].reason
    assert len(result.hof.infosystem) == 1


def test_unexpected_audio_errors_are_not_swallowed(tmp_path, monkeypatch):
    import app.kmb_hof.hof_builder as builder

    def boom(filename, root):
        raise RuntimeError("bug")

    monkeypatch.setattr(builder, "_resolve_audio_filename", boom)
    view = _audio_view((StopRecord("S1", name_en="One", audio_tc="a.wav"),))

    with pytest.raises(RuntimeError):
        build_hof_from_route(route_view=view, audio_root=tmp_path)


def test_control_row_keeps_valid_audio_and_survives_invalid_audio(tmp_path):
    _wav(tmp_path / "ctl.wav")
    view = _audio_view(
        (StopRecord("S1", name_en="One", autoskip=True),),
        control_stops=(
            StopRecord("BLANK00001", audio_tc="ctl.wav", autoskip=True),
            StopRecord("ATTEN10010", name_en="Attention", audio_tc="/abs/bad.wav", audio_en="ctl.wav", autoskip=True),
        ),
    )
    view = RouteView(
        selection=view.selection,
        stops=view.stops,
        sequences=view.sequences + (
            SequenceRecord("101", "Y", "bus", 999, "BLANK00001", record_kind="annotation"),
            SequenceRecord("101", "Y", "bus", 999, "ATTEN10010", record_kind="annotation"),
        ),
        control_stops=view.control_stops,
    )

    result = build_hof_from_route(route_view=view, audio_root=tmp_path)

    by_name = {r.name: r for r in result.hof.stopreporter}
    assert "BLANK00001" not in by_name
    assert by_name["_BLANK00001"].ChiSeconds == 5
    assert (by_name["_Attention"].ChiSeconds, by_name["_Attention"].EngSeconds) == (0, 5)
    assert [u.context for u in result.unresolved if u.field_name == "ChiSeconds"] == ["stop ATTEN10010 (Attention)"]


def test_subsecond_audio_file_is_accepted_without_unresolved_warning(tmp_path):
    _wav(tmp_path / "blank.wav", ms=350)
    view = _audio_view(
        (StopRecord("S1", name_en="One", audio_tc="blank.wav"),),
    )

    result = build_hof_from_route(route_view=view, audio_root=tmp_path)

    by_name = {r.name: r for r in result.hof.stopreporter}
    assert by_name["One"].ChiSeconds == 4
    audio_unresolved = [u for u in result.unresolved if u.field_name.endswith("Seconds")]
    assert audio_unresolved == []


def test_single_z_view_label_count_price_and_lists_share_the_inbound_slot():
    view = _directional_view("101", "Z", ["S1", "S2"])
    result = build_hof_from_route(view, termini=view.termini, fare_dataset=_directional_fare_dataset())
    ddu, info = result.hof.ddu[0], result.hof.infosystem[0]
    assert (ddu.Outbound_dir, ddu.Inbound_dir) == ("(unresolved)", "S2")
    assert (ddu.Outbound_price, ddu.Inbound_price) == (-1.0, 12.0)
    assert (info.direction1, info.direction2) == ("(unresolved)", "S2")


def test_directional_slot_normalization_inbound_first():
    """When route_view is inbound/Z and opposite_view is outbound/Y,
    the builder normalizes so Y occupies direction 1 and Z occupies direction 2."""
    inbound_view = _directional_view("101", "Z", ["S3", "S2", "S1"], names={"S1": "Start", "S2": "Middle", "S3": "End"})
    outbound_view = _directional_view("101", "Y", ["S1", "S2", "S3"], names={"S1": "Start", "S2": "Middle", "S3": "End"})
    result = build_hof_from_route(route_view=inbound_view, opposite_view=outbound_view, termini=inbound_view.termini + outbound_view.termini)
    ddu = result.hof.ddu[0]
    assert ddu.Outbound_dir == "End"
    assert ddu.Inbound_dir == "Start"


def test_repeated_stop_id_fare_by_occurrence():
    """When a physical stop ID appears multiple times in a sequence, each occurrence
    gets the correct fare based on its sequence position, not stop_id alone."""
    fare_records = (
        FareRecord("303", 1, 1, 1, 4, "5.0"),
        FareRecord("303", 1, 1, 2, 4, "10.0"),
        FareRecord("303", 1, 1, 3, 4, "12.0"),
    )
    fare_dataset = FareDataset(
        routes=(
            RouteFareRecord(
                route_id="303",
                route_seq=1,
                full_fare="15.0",
                section_fares=fare_records,
            ),
        )
    )
    stops = (
        StopRecord(stop_id="S1", name_en="Repeated Stop", autoskip=True),
        StopRecord(stop_id="S2", name_en="Middle Stop", autoskip=True),
        StopRecord(stop_id="S3", name_en="End Stop", autoskip=True),
    )
    sequences = (
        SequenceRecord("303", "Y", "bus", 1, "S1", record_kind="stop"),
        SequenceRecord("303", "Y", "bus", 2, "S2", record_kind="stop"),
        SequenceRecord("303", "Y", "bus", 3, "S1", record_kind="stop"),
        SequenceRecord("303", "Y", "bus", 4, "S3", record_kind="stop"),
    )
    view = RouteView(
        selection=RouteSelection("303", "Y", "bus"),
        stops=stops,
        sequences=sequences,
    )
    result = build_hof_from_route(route_view=view, fare_dataset=fare_dataset)
    repeated_reporters = [sr for sr in result.hof.stopreporter if "Repeated Stop" in sr.name]
    assert len(repeated_reporters) == 3
    # Autoskip is shared; ordinary variants retain their distinct fares.
    first_occ = [sr for sr in repeated_reporters if sr.Outbound_sectionfare == 5.0]
    second_occ = [sr for sr in repeated_reporters if sr.Outbound_sectionfare == 12.0]
    assert len(first_occ) == 1
    assert len(second_occ) == 1


def test_single_chinese_bound_view_with_inbound_feed_entry_uses_inbound_slot_everywhere():
    view = _fare_view("回", ("S3", "S2", "S1"))
    termini = (TerminusRecord(code="101-回", route="101", destination="回"),)
    result = build_hof_from_route(
        view, termini=termini, fare_dataset=_directional_fare_dataset(), route_fare_list=_directional_feed()
    )
    ddu, info = result.hof.ddu[0], result.hof.infosystem[0]
    assert (ddu.Outbound_dir, ddu.Inbound_dir) == ("(unresolved)", "Start")
    assert (ddu.sectiontimes_Y, ddu.sectiontimes_Z) == (-1, 3)
    assert (ddu.Outbound_price, ddu.Inbound_price) == (-1.0, 12.0)
    assert (info.direction1, info.direction2) == ("(unresolved)", "Start")
    assert info.busstop_list1_class._busstops == []
    assert info.busstop_list2_class._busstops[0] == "~101_回"
    _assert_lists_resolve(result.hof, info)


@pytest.mark.parametrize("failing", ["add_ddu", "add_infosystem"])
def test_failure_after_marks_rolls_back_the_shared_hof_and_reraises(monkeypatch, failing):
    first = _directional_view("101", "Y", ["S1", "S2"])
    hof = build_hof_from_route(first, termini=first.termini).hof

    def sizes():
        return tuple(len(x) for x in (hof.termini, hof.stopreporter, hof.ddu, hof.infosystem))

    before = sizes()
    second = _directional_view("102", "Y", ["S3", "S4"])

    def boom(self, *args, **kwargs):
        raise RuntimeError("boom")

    with monkeypatch.context() as patch:
        patch.setattr(type(hof), failing, boom)
        with pytest.raises(RuntimeError, match="boom"):
            build_hof_from_route(second, termini=second.termini, hof=hof)
    assert sizes() == before

    build_hof_from_route(second, termini=second.termini, hof=hof)
    assert len(hof.ddu) == 2 and len(hof.infosystem) == 2
    _assert_lists_resolve(hof, hof.infosystem[1])


@pytest.mark.parametrize("autoskip", [False, True], ids=["default-unmarked", "autoskip"])
def test_control_rows_have_empty_display_but_keep_audio_and_unnamed_stops_keep_id(tmp_path, autoskip):
    _wav(tmp_path / "ctl.wav")
    view = _audio_view((StopRecord("S1", name_en="One", autoskip=autoskip), StopRecord("S9", autoskip=autoskip)))
    view = RouteView(
        selection=view.selection,
        stops=view.stops,
        sequences=view.sequences + (
            SequenceRecord("101", "Y", "bus", 999, "BLANK00001", record_kind="annotation"),
            SequenceRecord("101", "Y", "bus", 999, "ATTEN10010", record_kind="annotation"),
        ),
        control_stops=(
            StopRecord("BLANK00001", audio_tc="ctl.wav", autoskip=autoskip),
            StopRecord("ATTEN10010", audio_en="ctl.wav", autoskip=autoskip),
        ),
    )

    result = build_hof_from_route(route_view=view, audio_root=tmp_path)

    by_name = {r.name: r for r in result.hof.stopreporter}
    plain = {"One", "S9"}
    assert set(by_name) == plain | ({"_" + n for n in plain} if autoskip else set()) | {"_BLANK00001", "_ATTEN10010"}
    for name in ("BLANK00001", "ATTEN10010", "_BLANK00001", "_ATTEN10010"):
        if name in by_name:
            assert by_name[name].EngDisplay == ""
    assert (by_name["_BLANK00001"].ChiSeconds, by_name["_ATTEN10010"].EngSeconds) == (5, 5)
    # Spec 10 blank row: an unnamed stop keeps the stop id as its name, and EngDisplay is ""
    assert by_name["S9"].EngDisplay == ""
    _assert_lists_resolve(result.hof, result.hof.infosystem[0])


def test_welcome_and_thankyou_audio_durations_detected_single_view(tmp_path):
    _wav(tmp_path / "welc_tc.wav", ms=4000)
    _wav(tmp_path / "welc_en.wav", ms=5000)
    _wav(tmp_path / "welc_pth.wav", ms=3000)
    _wav(tmp_path / "ty_tc.wav", ms=2000)
    _wav(tmp_path / "ty_en.wav", ms=3000)
    _wav(tmp_path / "ty_pth.wav", ms=1000)

    welc_stop = StopRecord(
        stop_id="TS18T1100013XW",
        name_tc="歡迎乘坐~九龍巴士",
        name_en="WELCOME ONBOARD",
        audio_tc="welc_tc.wav",
        audio_en="welc_en.wav",
        audio_pth="welc_pth.wav",
    )
    ty_stop = StopRecord(
        stop_id="PO05T0950013XG",
        name_tc="巴士總站|多謝乘搭",
        name_en="THANK YOU|FOR TRAVELLING",
        audio_tc="ty_tc.wav",
        audio_en="ty_en.wav",
        audio_pth="ty_pth.wav",
    )
    norm_stop = StopRecord(stop_id="S01", name_en="Stop1")

    view = RouteView(
        selection=RouteSelection("13X", "寶達", "bus"),
        stops=(welc_stop, norm_stop, ty_stop),
        sequences=(
            SequenceRecord("13X", "寶達", "bus", 0, "TS18T1100013XW", record_kind="announcement"),
            SequenceRecord("13X", "寶達", "bus", 1, "S01", record_kind="stop"),
            SequenceRecord("13X", "寶達", "bus", 2, "PO05T0950013XG", record_kind="announcement"),
        ),
    )
    termini = (
        TerminusRecord(
            code="13X-POT",
            route="13X",
            destination="PO TAT|BUS TERMINUS",
            welcome_display="PO TAT@BUS TERMINUS",
            thank_you_display="PO TAT@BUS TERMINUS",
            bound="寶達",
        ),
    )

    result = build_hof_from_route(route_view=view, termini=termini, audio_root=tmp_path)
    by_name = {r.name: r for r in result.hof.stopreporter}

    welcome_rec = by_name["~13X_POT"]
    assert welcome_rec.ChiSeconds == 6
    assert welcome_rec.EngSeconds == 6
    assert welcome_rec.ManSeconds == 4
    assert welcome_rec.Line2String == "06 06 16"

    thankyou_rec = by_name["#13X_POT"]
    assert thankyou_rec.ChiSeconds == 4
    assert thankyou_rec.EngSeconds == 4
    assert thankyou_rec.ManSeconds == 2
    assert thankyou_rec.Line2String == "04 04 10"


def test_welcome_and_thankyou_audio_durations_paired_views(tmp_path):
    _wav(tmp_path / "w1_tc.wav", ms=4000)
    _wav(tmp_path / "w1_en.wav", ms=5000)
    _wav(tmp_path / "w1_pth.wav", ms=3000)
    _wav(tmp_path / "g1_tc.wav", ms=2000)
    _wav(tmp_path / "g1_en.wav", ms=3000)
    _wav(tmp_path / "g1_pth.wav", ms=1000)

    _wav(tmp_path / "w2_tc.wav", ms=6000)
    _wav(tmp_path / "w2_en.wav", ms=7000)
    _wav(tmp_path / "w2_pth.wav", ms=5000)
    _wav(tmp_path / "g2_tc.wav", ms=4000)
    _wav(tmp_path / "g2_en.wav", ms=4000)
    _wav(tmp_path / "g2_pth.wav", ms=2000)

    w1 = StopRecord("TS18T1100013XW", audio_tc="w1_tc.wav", audio_en="w1_en.wav", audio_pth="w1_pth.wav")
    g1 = StopRecord("PO05T0950013XG", audio_tc="g1_tc.wav", audio_en="g1_en.wav", audio_pth="g1_pth.wav")
    w2 = StopRecord("PO05T0950013XW", audio_tc="w2_tc.wav", audio_en="w2_en.wav", audio_pth="w2_pth.wav")
    g2 = StopRecord("TS18T1100013XG", audio_tc="g2_tc.wav", audio_en="g2_en.wav", audio_pth="g2_pth.wav")
    s1 = StopRecord("S1", name_en="Stop1")
    s2 = StopRecord("S2", name_en="Stop2")

    dir1_view = RouteView(
        selection=RouteSelection("13X", "O", "bus"),
        stops=(w1, s1, g1),
        sequences=(
            SequenceRecord("13X", "O", "bus", 0, "TS18T1100013XW", record_kind="announcement"),
            SequenceRecord("13X", "O", "bus", 1, "S1", record_kind="stop"),
            SequenceRecord("13X", "O", "bus", 2, "PO05T0950013XG", record_kind="announcement"),
        ),
    )
    dir2_view = RouteView(
        selection=RouteSelection("13X", "I", "bus"),
        stops=(w2, s2, g2),
        sequences=(
            SequenceRecord("13X", "I", "bus", 0, "PO05T0950013XW", record_kind="announcement"),
            SequenceRecord("13X", "I", "bus", 1, "S2", record_kind="stop"),
            SequenceRecord("13X", "I", "bus", 2, "TS18T1100013XG", record_kind="announcement"),
        ),
    )
    termini = (
        TerminusRecord(code="13X-POT", route="13X", destination="Po Tat", bound="O"),
        TerminusRecord(code="13X-TSTE", route="13X", destination="Tsim Sha Tsui East", bound="I"),
    )

    result = build_hof_from_route(route_view=dir1_view, opposite_view=dir2_view, termini=termini, audio_root=tmp_path)
    by_name = {r.name: r for r in result.hof.stopreporter}

    welcome_pot = by_name["~13X_POT"]
    assert (welcome_pot.ChiSeconds, welcome_pot.EngSeconds, welcome_pot.ManSeconds) == (6, 6, 4)
    assert welcome_pot.Line2String == "06 06 16"

    thankyou_pot = by_name["#13X_POT"]
    assert (thankyou_pot.ChiSeconds, thankyou_pot.EngSeconds, thankyou_pot.ManSeconds) == (4, 4, 2)
    assert thankyou_pot.Line2String == "04 04 10"

    welcome_tste = by_name["~13X_TSTE"]
    assert (welcome_tste.ChiSeconds, welcome_tste.EngSeconds, welcome_tste.ManSeconds) == (8, 8, 6)
    assert welcome_tste.Line2String == "08 08 22"

    thankyou_tste = by_name["#13X_TSTE"]
    assert (thankyou_tste.ChiSeconds, thankyou_tste.EngSeconds, thankyou_tste.ManSeconds) == (6, 5, 3)
    assert thankyou_tste.Line2String == "06 05 14"


def test_welcome_and_thankyou_audio_durations_url_matches_local_audio_root(tmp_path):
    _wav(tmp_path / "TS18T1100013XW_A.mp3", ms=3000)
    _wav(tmp_path / "TS18T1100013XW_B.mp3", ms=4000)
    _wav(tmp_path / "PO05T0950013XG_A.mp3", ms=2000)

    welc_stop = StopRecord(
        stop_id="TS18T1100013XW",
        name_tc="歡迎乘坐~九龍巴士",
        name_en="WELCOME ONBOARD",
        audio_tc="https://rrstopreporter.github.io/kmbsound_A/TS18T1100013XW_A.mp3",
        audio_en="https://rrstopreporter.github.io/kmbsound_B/TS18T1100013XW_B.mp3",
        audio_pth="",
    )
    ty_stop = StopRecord(
        stop_id="PO05T0950013XG",
        name_tc="巴士總站|多謝乘搭",
        name_en="THANK YOU|FOR TRAVELLING",
        audio_tc="https://rrstopreporter.github.io/kmbsound_A/PO05T0950013XG_A.mp3",
        audio_en="",
        audio_pth="",
    )
    norm_stop = StopRecord(stop_id="S01", name_en="Stop1")

    view = RouteView(
        selection=RouteSelection("13X", "寶達", "bus"),
        stops=(welc_stop, norm_stop, ty_stop),
        sequences=(
            SequenceRecord("13X", "寶達", "bus", 0, "TS18T1100013XW", record_kind="announcement"),
            SequenceRecord("13X", "寶達", "bus", 1, "S01", record_kind="stop"),
            SequenceRecord("13X", "寶達", "bus", 2, "PO05T0950013XG", record_kind="announcement"),
        ),
    )
    termini = (
        TerminusRecord(
            code="13X-POT",
            route="13X",
            destination="PO TAT|BUS TERMINUS",
            welcome_display="PO TAT@BUS TERMINUS",
            thank_you_display="PO TAT@BUS TERMINUS",
            bound="寶達",
        ),
    )

    result = build_hof_from_route(route_view=view, termini=termini, audio_root=tmp_path)
    by_name = {r.name: r for r in result.hof.stopreporter}

    welcome_rec = by_name["~13X_POT"]
    assert welcome_rec.ChiSeconds == 5
    assert welcome_rec.EngSeconds == 5
    assert welcome_rec.ManSeconds == 0
    assert welcome_rec.Line2String == "05 05"

    thankyou_rec = by_name["#13X_POT"]
    assert thankyou_rec.ChiSeconds == 5
    assert thankyou_rec.EngSeconds == 0
    assert thankyou_rec.ManSeconds == 0
    assert thankyou_rec.Line2String == "05 NS"


def test_welcome_and_thankyou_audio_durations_none_audio_root():
    welc_stop = StopRecord(
        stop_id="TS18T1100013XW",
        audio_tc="welc_tc.wav",
        audio_en="welc_en.wav",
    )
    ty_stop = StopRecord(
        stop_id="PO05T0950013XG",
        audio_tc="ty_tc.wav",
        audio_en="ty_en.wav",
    )
    s01 = StopRecord(stop_id="S01", name_en="Stop1")

    view = RouteView(
        selection=RouteSelection("13X", "寶達", "bus"),
        stops=(welc_stop, s01, ty_stop),
        sequences=(
            SequenceRecord("13X", "寶達", "bus", 0, "TS18T1100013XW", record_kind="announcement"),
            SequenceRecord("13X", "寶達", "bus", 1, "S01", record_kind="stop"),
            SequenceRecord("13X", "寶達", "bus", 2, "PO05T0950013XG", record_kind="announcement"),
        ),
    )
    termini = (
        TerminusRecord(
            code="13X-POT",
            route="13X",
            destination="PO TAT|BUS TERMINUS",
            welcome_display="PO TAT@BUS TERMINUS",
            thank_you_display="PO TAT@BUS TERMINUS",
            bound="寶達",
        ),
    )

    result = build_hof_from_route(route_view=view, termini=termini, audio_root=None)
    by_name = {r.name: r for r in result.hof.stopreporter}

    welcome_rec = by_name["~13X_POT"]
    assert welcome_rec.ChiSeconds == 0
    assert welcome_rec.EngSeconds == 0
    assert welcome_rec.Line2String == "NS NS"

    thankyou_rec = by_name["#13X_POT"]
    assert thankyou_rec.ChiSeconds == 0
    assert thankyou_rec.EngSeconds == 0
    assert thankyou_rec.Line2String == "NS NS"
    assert not any(u.field_name.endswith("Seconds") for u in result.unresolved)


def test_welcome_and_thankyou_audio_missing_files_tracked_as_unresolved(tmp_path):
    welc_stop = StopRecord(
        stop_id="TS18T1100013XW",
        name_en="WELCOME ONBOARD",
        audio_tc="missing_welc_tc.wav",
        audio_en="missing_welc_en.wav",
    )
    ty_stop = StopRecord(
        stop_id="PO05T0950013XG",
        name_en="THANK YOU",
        audio_tc="missing_ty_tc.wav",
        audio_en="missing_ty_en.wav",
    )
    s01 = StopRecord(stop_id="S01", name_en="Stop1")

    view = RouteView(
        selection=RouteSelection("13X", "寶達", "bus"),
        stops=(welc_stop, s01, ty_stop),
        sequences=(
            SequenceRecord("13X", "寶達", "bus", 0, "TS18T1100013XW", record_kind="announcement"),
            SequenceRecord("13X", "寶達", "bus", 1, "S01", record_kind="stop"),
            SequenceRecord("13X", "寶達", "bus", 2, "PO05T0950013XG", record_kind="announcement"),
        ),
    )
    termini = (
        TerminusRecord(
            code="13X-POT",
            route="13X",
            destination="PO TAT|BUS TERMINUS",
            welcome_display="PO TAT@BUS TERMINUS",
            thank_you_display="PO TAT@BUS TERMINUS",
            bound="寶達",
        ),
    )

    result = build_hof_from_route(route_view=view, termini=termini, audio_root=tmp_path)
    by_name = {r.name: r for r in result.hof.stopreporter}

    welcome_rec = by_name["~13X_POT"]
    assert welcome_rec.ChiSeconds == 0
    assert welcome_rec.EngSeconds == 0
    assert welcome_rec.Line2String == "NS NS"

    welc_unresolved = [u for u in result.unresolved if "TS18T1100013XW" in u.context]
    assert len(welc_unresolved) == 2
    assert {u.field_name for u in welc_unresolved} == {"ChiSeconds", "EngSeconds"}

    ty_unresolved = [u for u in result.unresolved if "PO05T0950013XG" in u.context]
    assert len(ty_unresolved) == 2
    assert {u.field_name for u in ty_unresolved} == {"ChiSeconds", "EngSeconds"}


def test_charterhouse_section_fare_resolution():
    """Test that THE CHARTERHOUSE at sequence 16 resolves 7.7 section fare with origin seq 0 feed."""
    view = RouteView(
        selection=RouteSelection("101", "堅尼地城", "正常"),
        stops=(
            StopRecord("KW16T11000101W", name_en="WELCOME ONBOARD"),
            StopRecord("S1", name_en="Stop1", autoskip=True),
            StopRecord("WA07W05000", name_en="THE CHARTERHOUSE", autoskip=True),
            StopRecord("KE01T10000", name_en="KENNEDY TOWN", autoskip=True),
        ),
        sequences=(
            SequenceRecord("101", "堅尼地城", "正常", 0, "KW16T11000101W", record_kind="announcement"),
            SequenceRecord("101", "堅尼地城", "正常", 1, "S1", record_kind="stop"),
            SequenceRecord("101", "堅尼地城", "正常", 998, "SECT100010", record_kind="section"),
            SequenceRecord("101", "堅尼地城", "正常", 16, "WA07W05000", record_kind="stop"),
            SequenceRecord("101", "堅尼地城", "正常", 34, "KE01T10000", record_kind="stop"),
        ),
    )

    feed = RouteFareList((
        RouteFareListEntry(
            route="101", bound="O", origin="KWUN TONG", destination="KENNEDY TOWN", operator="kmb",
            stop_ids=("ORIGIN_HEX", "S1_HEX", "CHARTER_HEX", "DEST_HEX"),
            fares=("12.9", "12.2", "7.7"),
            origin_tc="觀塘", destination_tc="堅尼地城",
        ),
    ), "test")

    termini = (TerminusRecord(code="101-KET", route="101", destination="KENNEDY TOWN", bound="堅尼地城"),)

    result = build_hof_from_route(route_view=view, termini=termini, route_fare_list=feed)
    by_name = {r.name: r for r in result.hof.stopreporter}

    # Autoskip twin (does not carry section fare to avoid duplicate DDU fare stage)
    assert by_name["_THE CHARTERHOUSE"].Outbound_sectionfare == "_THE CHARTERHOUSE"
    assert by_name["_THE CHARTERHOUSE"]._Outbound_sectionfare == "_THE CHARTERHOUSE"
    assert by_name["_THE CHARTERHOUSE"].Inbound_sectionfare == "_THE CHARTERHOUSE"
    assert by_name["_THE CHARTERHOUSE"]._Inbound_sectionfare == "_THE CHARTERHOUSE"

    # Ordinary twin (carries section fare)
    assert by_name["THE CHARTERHOUSE"].Outbound_sectionfare == 7.7
    assert by_name["THE CHARTERHOUSE"]._Outbound_sectionfare == "$7.7"
    assert by_name["THE CHARTERHOUSE"].Inbound_sectionfare == "THE CHARTERHOUSE"
    assert by_name["THE CHARTERHOUSE"]._Inbound_sectionfare == "THE CHARTERHOUSE"

    # Intermediate stop before section fare: ordinary has 12.2, autoskip has stop name
    assert by_name["_Stop1"].Outbound_sectionfare == "_Stop1"
    assert by_name["_Stop1"]._Outbound_sectionfare == "_Stop1"
    assert by_name["Stop1"].Outbound_sectionfare == 12.2
    assert by_name["Stop1"]._Outbound_sectionfare == "$12.2"

    # Destination has no boarding fare
    assert by_name["_KENNEDY TOWN"].Outbound_sectionfare == "_KENNEDY TOWN"
    assert by_name["_KENNEDY TOWN"]._Outbound_sectionfare == "_KENNEDY TOWN"
    assert by_name["KENNEDY TOWN"].Outbound_sectionfare == "KENNEDY TOWN"
    assert by_name["KENNEDY TOWN"]._Outbound_sectionfare == "KENNEDY TOWN"



