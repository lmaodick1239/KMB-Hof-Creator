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

    assert [stop.Outbound_sectionfare for stop in result.hof.stopreporter[:3]] == [6.1, 9.3, "Wan Chai"]
    assert [stop.Inbound_sectionfare for stop in result.hof.stopreporter[:3]] == ["Central", "Admiralty", "Wan Chai"]
    assert result.hof.ddu[0].Outbound_price == 12.0
    assert result.hof.ddu[0].Inbound_price == 12.0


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

    assert [stop.Outbound_sectionfare for stop in result.hof.stopreporter[:3]] == ["Central", "Admiralty", "Wan Chai"]
    assert [stop.Inbound_sectionfare for stop in result.hof.stopreporter[:3]] == [6.1, 9.3, "Wan Chai"]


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

    assert [stop.Outbound_sectionfare for stop in result.hof.stopreporter[:3]] == ["Central", "Admiralty", "Wan Chai"]
    assert [stop.Inbound_sectionfare for stop in result.hof.stopreporter[:3]] == ["Central", "Admiralty", "Wan Chai"]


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
            audio_pth=""
        ),
        StopRecord(
            stop_id="S002",
            name_tc="金鐘",
            name_en="Admiralty",
            name_pth="",
            audio_tc="admiralty_tc.mp3",
            audio_en="admiralty_en.mp3",
            audio_pth="phth.mp3"
        ),
        StopRecord(
            stop_id="S003",
            name_tc="灣仔",
            name_en="Wan Chai",
            name_pth="",
            audio_tc="wanchai_tc.mp3",
            audio_en="wanchai_en.mp3",
            audio_pth=""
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
    """Test that stopreporter records are added for each served stop."""
    result = build_hof_from_route(
        route_view=sample_route_view,
        termini=sample_termini
    )
    
    # 3 stops + 2 welcome + 2 thank-you = 7 stopreporter records
    assert len(result.hof.stopreporter) == 7
    
    # First 3 should be regular stops
    assert result.hof.stopreporter[0].name == "Central"
    assert result.hof.stopreporter[1].name == "Admiralty"
    assert result.hof.stopreporter[2].name == "Wan Chai"


def test_terminal_announcement_stops_are_not_duplicated_with_synthetic_records():
    """Workbook W/G announcements are represented by synthetic HOF records once."""
    stops = (
        StopRecord("ORIGIN", name_en="Origin"),
        StopRecord("TERMINAL", name_en="Terminal"),
        StopRecord("ORIGIN101W", name_en="WELCOME ONBOARD"),
        StopRecord("TERMINAL101G", name_en="THANK YOU|FOR TRAVELLING"),
    )
    route_view = RouteView(
        selection=RouteSelection("101", "Terminal", "正常"),
        stops=stops,
        sequences=(
            SequenceRecord("101", "Terminal", "正常", 0, "ORIGIN101W", start="ORIGIN"),
            SequenceRecord("101", "Terminal", "正常", 1, "ORIGIN"),
            SequenceRecord("101", "Terminal", "正常", 2, "TERMINAL"),
            SequenceRecord("101", "Terminal", "正常", 3, "TERMINAL101G", start="TERMINAL"),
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
    assert names == ["Origin", "Terminal", "~101_101-Terminal", "#101_101-Terminal"]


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
    """Test that stopreporter EngDisplay uses stop name_en."""
    result = build_hof_from_route(
        route_view=sample_route_view,
        termini=sample_termini
    )
    
    assert result.hof.stopreporter[0].EngDisplay == "Central"
    assert result.hof.stopreporter[1].EngDisplay == "Admiralty"
    assert result.hof.stopreporter[2].EngDisplay == "Wan Chai"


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
    assert result.hof.ddu[0].sectiontimes_Z == 0


def test_infosystem_records_added(sample_route_view, sample_termini):
    """Test that infosystem records are added."""
    result = build_hof_from_route(
        route_view=sample_route_view,
        termini=sample_termini
    )
    
    assert len(result.hof.infosystem) == 1
    assert result.hof.infosystem[0].route == "101R"


def test_infosystem_stop_lists_populated(sample_route_view, sample_termini):
    """Test that infosystem stop lists are populated."""
    result = build_hof_from_route(
        route_view=sample_route_view,
        termini=sample_termini
    )
    
    info = result.hof.infosystem[0]
    assert len(info.busstop_list1_class._busstops) == 7
    assert info.busstop_list1_class._busstops[0] == "~101R_101R-Z"
    assert info.busstop_list1_class._busstops[2] == "Central"
    assert info.busstop_list1_class._busstops[-1] == "#101R_101R-Z"


def test_infosystem_direction_names_from_termini(sample_route_view, sample_termini):
    """Test that infosystem direction names come from terminus destinations."""
    result = build_hof_from_route(
        route_view=sample_route_view,
        termini=sample_termini
    )
    
    info = result.hof.infosystem[0]
    assert info.direction1 == "Wan Chai"
    assert info.direction2 == "Central"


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
    assert result.hof.stopreporter[0].ChiSeconds == 0
    assert result.hof.stopreporter[0].EngSeconds == 0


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
    assert result.hof.ddu[0].Inbound_price == 12.0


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
    assert result.hof.ddu[0].Inbound_price == 9.5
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
        StopRecord(stop_id="S001", name_en="Central"),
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
    
    # Only 1 stop should be added, section marker ignored
    assert len(result.hof.stopreporter) == 1
    assert result.hof.stopreporter[0].name == "Central"


def test_annotation_records_ignored():
    """Test that annotation records are not added to stopreporter."""
    stops = (
        StopRecord(stop_id="S001", name_en="Central"),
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
    
    # Only 1 stop should be added, annotation ignored
    assert len(result.hof.stopreporter) == 1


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
    """Test that stop_id is used as name when name_en is empty."""
    stops = (
        StopRecord(stop_id="S001", name_tc="中環", name_en="", name_pth=""),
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
    
    # Should use stop_id as name
    assert result.hof.stopreporter[0].name == "S001"


def test_eng_display_fallback_chain():
    """Test EngDisplay fallback: name_en -> name_tc -> stop_id."""
    # Test 1: name_en present
    stops1 = (StopRecord(stop_id="S001", name_tc="中環", name_en="Central"),)
    route_view1 = RouteView(
        selection=RouteSelection("101R", "Y", "bus"),
        stops=stops1,
        sequences=(SequenceRecord("101R", "Y", "bus", 1, "S001", record_kind="stop"),)
    )
    result1 = build_hof_from_route(route_view1, termini=())
    assert result1.hof.stopreporter[0].EngDisplay == "Central"
    
    # Test 2: name_en empty, name_tc present
    stops2 = (StopRecord(stop_id="S002", name_tc="中環", name_en=""),)
    route_view2 = RouteView(
        selection=RouteSelection("101R", "Y", "bus"),
        stops=stops2,
        sequences=(SequenceRecord("101R", "Y", "bus", 1, "S002", record_kind="stop"),)
    )
    result2 = build_hof_from_route(route_view2, termini=())
    assert result2.hof.stopreporter[0].EngDisplay == "中環"
    
    # Test 3: Both empty, use stop_id
    stops3 = (StopRecord(stop_id="S003", name_tc="", name_en=""),)
    route_view3 = RouteView(
        selection=RouteSelection("101R", "Y", "bus"),
        stops=stops3,
        sequences=(SequenceRecord("101R", "Y", "bus", 1, "S003", record_kind="stop"),)
    )
    result3 = build_hof_from_route(route_view3, termini=())
    assert result3.hof.stopreporter[0].EngDisplay == "S003"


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
    """Test that exact section fares populate from FareDataset."""
    # Create route with 3 stops at sequences 1, 2, 3
    stops = (
        StopRecord(stop_id="S001", name_en="Stop 1"),
        StopRecord(stop_id="S002", name_en="Stop 2"),
        StopRecord(stop_id="S003", name_en="Stop 3"),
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
    
    # Stop 1 (seq 1): outbound 1→3=$12.0, inbound N/A (origin)
    assert result.hof.stopreporter[0].Outbound_sectionfare == 12.0
    # Inbound for first stop should be unresolved (no fare record for 1→1)
    
    # Stop 2 (seq 2): outbound 2→3=$8.2, inbound 1→2=$5.4
    assert result.hof.stopreporter[1].Outbound_sectionfare == 8.2
    assert result.hof.stopreporter[1].Inbound_sectionfare == 5.4
    
    # Stop 3 (seq 3): outbound N/A (destination), inbound 1→3=$12.0
    # Outbound for last stop should be unresolved (no fare record for 3→3)
    assert result.hof.stopreporter[2].Inbound_sectionfare == 12.0


def test_stopreporter_unresolved_section_fares_when_no_match():
    """Test that unmatched section fares remain unresolved."""
    stops = (
        StopRecord(stop_id="S001", name_en="Stop 1"),
        StopRecord(stop_id="S002", name_en="Stop 2"),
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
    
    # All section fares should be unresolved (returns stop name, not numeric)
    # When raw value is -1.0, HOF.py returns stop name as fallback
    assert result.hof.stopreporter[0].Outbound_sectionfare == "Stop 1"
    assert result.hof.stopreporter[0].Inbound_sectionfare == "Stop 1"
    assert result.hof.stopreporter[1].Outbound_sectionfare == "Stop 2"
    assert result.hof.stopreporter[1].Inbound_sectionfare == "Stop 2"
    
    # Should have unresolved entries
    section_unresolved = [
        u for u in result.unresolved
        if "sectionfare" in u.field_name.lower()
    ]
    assert len(section_unresolved) > 0
    assert any("No fare record" in u.reason for u in section_unresolved)


def test_stopreporter_section_fares_unresolved_without_fare_dataset():
    """Test that section fares are -1.0 when no fare dataset provided."""
    stops = (
        StopRecord(stop_id="S001", name_en="Stop 1"),
        StopRecord(stop_id="S002", name_en="Stop 2"),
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
    
    # All section fares should default to unresolved (returns stop name)
    # When raw value is -1.0, HOF.py returns stop name as fallback
    assert result.hof.stopreporter[0].Outbound_sectionfare == "Stop 1"
    assert result.hof.stopreporter[0].Inbound_sectionfare == "Stop 1"
    assert result.hof.stopreporter[1].Outbound_sectionfare == "Stop 2"
    assert result.hof.stopreporter[1].Inbound_sectionfare == "Stop 2"


def test_stopreporter_section_fares_partial_matches():
    """Test that some section fares populate while others remain unresolved."""
    stops = (
        StopRecord(stop_id="S001", name_en="Stop 1"),
        StopRecord(stop_id="S002", name_en="Stop 2"),
        StopRecord(stop_id="S003", name_en="Stop 3"),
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
    
    # Stop 1 (seq=1): outbound 1→3=$12.0, inbound 1→1 (no match)
    assert result.hof.stopreporter[0].Outbound_sectionfare == 12.0
    # Unresolved fares return stop name (HOF.py default behavior for -1.0)
    assert result.hof.stopreporter[0].Inbound_sectionfare == "Stop 1"
    
    # Stop 2 (seq=2): outbound 2→3 (no match), inbound 1→2=$5.4
    assert result.hof.stopreporter[1].Outbound_sectionfare == "Stop 2"
    assert result.hof.stopreporter[1].Inbound_sectionfare == 5.4
    
    # Stop 3 (seq=3): outbound 3→3 (no match), inbound 1→3=$12.0
    assert result.hof.stopreporter[2].Outbound_sectionfare == "Stop 3"
    assert result.hof.stopreporter[2].Inbound_sectionfare == 12.0


def test_stopreporter_section_fares_with_non_contiguous_sequences():
    """Test section fares with gaps in sequence numbers."""
    stops = (
        StopRecord(stop_id="S001", name_en="Stop 1"),
        StopRecord(stop_id="S005", name_en="Stop 5"),
        StopRecord(stop_id="S010", name_en="Stop 10"),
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
    
    # Verify correct fare lookups with non-contiguous sequences
    assert result.hof.stopreporter[0].Outbound_sectionfare == 15.0  # 1→10
    assert result.hof.stopreporter[1].Outbound_sectionfare == 10.0  # 5→10
    assert result.hof.stopreporter[1].Inbound_sectionfare == 7.0    # 1→5
    assert result.hof.stopreporter[2].Inbound_sectionfare == 15.0   # 1→10


def test_stopreporter_section_fares_ignore_section_markers():
    """Test that section markers don't interfere with fare lookups."""
    stops = (
        StopRecord(stop_id="S001", name_en="Stop 1"),
        StopRecord(stop_id="S002", name_en="Stop 2"),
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
    
    # Only 2 stopreporter entries (section marker excluded)
    assert len(result.hof.stopreporter) == 2
    
    # Fare lookup should work correctly (1→2, not affected by seq=998)
    assert result.hof.stopreporter[0].Outbound_sectionfare == 6.0
    assert result.hof.stopreporter[1].Inbound_sectionfare == 6.0
