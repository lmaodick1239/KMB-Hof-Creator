"""Tests for the three remaining HOF builder conformance gaps.

Gap 1: Directional slot normalization - outbound/Y/O/1 → direction 1, inbound/Z/I/2 → direction 2
Gap 2: Opposite-view fare resolution - resolve actual fares instead of -1.0
Gap 3: Terminus filtering by direction - each direction list gets only its applicable termini
"""

import pytest

from HOF import HOF_Hanover
from app.kmb_hof.hof_builder import build_hof_from_route
from app.kmb_hof.models import (
    FareDataset,
    FareRecord,
    RouteFareRecord,
    RouteSelection,
    RouteView,
    SequenceRecord,
    StopRecord,
    TerminusRecord,
)


def test_directional_slot_normalization_inbound_first():
    """Gap 1: When route_view is inbound/Z and opposite_view is outbound/Y,
    the builder must normalize so Y occupies direction 1 and Z occupies direction 2,
    regardless of which view is passed first."""
    
    # Create inbound view (Z)
    inbound_stops = (
        StopRecord(stop_id="S003", name_en="End", name_tc="末"),
        StopRecord(stop_id="S002", name_en="Middle", name_tc="中"),
        StopRecord(stop_id="S001", name_en="Start", name_tc="始"),
    )
    inbound_sequences = (
        SequenceRecord("101", "Z", "bus", 1, "S003", record_kind="stop"),
        SequenceRecord("101", "Z", "bus", 2, "S002", record_kind="stop"),
        SequenceRecord("101", "Z", "bus", 3, "S001", record_kind="stop"),
    )
    inbound_view = RouteView(
        selection=RouteSelection("101", "Z", "bus"),
        stops=inbound_stops,
        sequences=inbound_sequences
    )
    
    # Create outbound view (Y)
    outbound_stops = (
        StopRecord(stop_id="S001", name_en="Start", name_tc="始"),
        StopRecord(stop_id="S002", name_en="Middle", name_tc="中"),
        StopRecord(stop_id="S003", name_en="End", name_tc="末"),
    )
    outbound_sequences = (
        SequenceRecord("101", "Y", "bus", 1, "S001", record_kind="stop"),
        SequenceRecord("101", "Y", "bus", 2, "S002", record_kind="stop"),
        SequenceRecord("101", "Y", "bus", 3, "S003", record_kind="stop"),
    )
    outbound_view = RouteView(
        selection=RouteSelection("101", "Y", "bus"),
        stops=outbound_stops,
        sequences=outbound_sequences
    )
    
    # Termini with direction codes
    termini = (
        TerminusRecord(code="101-Y", route="101", destination="End", busfull="", flip_pages=()),
        TerminusRecord(code="101-Z", route="101", destination="Start", busfull="", flip_pages=()),
    )
    
    # Pass inbound (Z) as route_view, outbound (Y) as opposite_view
    # The builder should normalize: Y → dir1, Z → dir2
    result = build_hof_from_route(
        route_view=inbound_view,
        opposite_view=outbound_view,
        termini=termini
    )
    
    hof = result.hof
    
    # Direction 1 (busstop_list1) should contain outbound/Y stops in Y order
    # Direction 2 (busstop_list2) should contain inbound/Z stops in Z order
    infosys = hof.infosystem[0]
    
    # Extract actual stop names (ignoring autoskip/PHTH expansion for this test)
    dir1_names = [name for name in infosys.busstop_list1_class._busstops if not name.startswith('_') and not name.startswith('~') and not name.startswith('#')]
    dir2_names = [name for name in infosys.busstop_list2_class._busstops if not name.startswith('_') and not name.startswith('~') and not name.startswith('#')]
    
    # Direction 1 should have outbound order: Start, Middle, End
    assert "Start" in dir1_names
    assert "End" in dir1_names
    assert dir1_names.index("Start") < dir1_names.index("End")
    
    # Direction 2 should have inbound order: End, Middle, Start
    assert "End" in dir2_names
    assert "Start" in dir2_names
    assert dir2_names.index("End") < dir2_names.index("Start")
    
    # DDU labels should match: Y=End, Z=Start
    ddu = hof.ddu[0]
    assert ddu.Outbound_dir == "End"  # Y direction terminal
    assert ddu.Inbound_dir == "Start"  # Z direction terminal


def test_directional_slot_normalization_with_o_i_bounds():
    """Gap 1: Bound normalization should work with O/I bounds as well as Y/Z."""
    
    # Create views with O/I bounds
    outbound_stops = (
        StopRecord(stop_id="S001", name_en="Alpha", name_tc="甲"),
        StopRecord(stop_id="S002", name_en="Beta", name_tc="乙"),
    )
    outbound_sequences = (
        SequenceRecord("202", "O", "bus", 1, "S001", record_kind="stop"),
        SequenceRecord("202", "O", "bus", 2, "S002", record_kind="stop"),
    )
    outbound_view = RouteView(
        selection=RouteSelection("202", "O", "bus"),
        stops=outbound_stops,
        sequences=outbound_sequences
    )
    
    inbound_stops = (
        StopRecord(stop_id="S002", name_en="Beta", name_tc="乙"),
        StopRecord(stop_id="S001", name_en="Alpha", name_tc="甲"),
    )
    inbound_sequences = (
        SequenceRecord("202", "I", "bus", 1, "S002", record_kind="stop"),
        SequenceRecord("202", "I", "bus", 2, "S001", record_kind="stop"),
    )
    inbound_view = RouteView(
        selection=RouteSelection("202", "I", "bus"),
        stops=inbound_stops,
        sequences=inbound_sequences
    )
    
    # Pass I as route_view, O as opposite_view
    # Should normalize: O → dir1, I → dir2
    result = build_hof_from_route(
        route_view=inbound_view,
        opposite_view=outbound_view,
        termini=()
    )
    
    infosys = result.hof.infosystem[0]
    dir1_names = [name for name in infosys.busstop_list1_class._busstops if not name.startswith('_') and not name.startswith('~') and not name.startswith('#')]
    dir2_names = [name for name in infosys.busstop_list2_class._busstops if not name.startswith('_') and not name.startswith('~') and not name.startswith('#')]
    
    # Direction 1 should have O order: Alpha, Beta
    assert dir1_names.index("Alpha") < dir1_names.index("Beta")
    
    # Direction 2 should have I order: Beta, Alpha
    assert dir2_names.index("Beta") < dir2_names.index("Alpha")


def test_opposite_view_stopreporter_fare_resolution():
    """Gap 2: Opposite-view stopreporters must resolve their own fares,
    not receive -1.0 placeholders."""
    
    # Create views with different fares
    outbound_stops = (
        StopRecord(stop_id="S001", name_en="StopA", name_tc="A", autoskip=True),
        StopRecord(stop_id="S002", name_en="StopB", name_tc="B", autoskip=True),
        StopRecord(stop_id="S003", name_en="StopC", name_tc="C", autoskip=True),
    )
    outbound_sequences = (
        SequenceRecord("303", "Y", "bus", 1, "S001", record_kind="stop"),
        SequenceRecord("303", "Y", "bus", 2, "S002", record_kind="stop"),
        SequenceRecord("303", "Y", "bus", 3, "S003", record_kind="stop"),
    )
    outbound_view = RouteView(
        selection=RouteSelection("303", "Y", "bus"),
        stops=outbound_stops,
        sequences=outbound_sequences
    )
    
    inbound_stops = (
        StopRecord(stop_id="S003", name_en="StopC", name_tc="C", autoskip=True),
        StopRecord(stop_id="S002", name_en="StopB", name_tc="B", autoskip=True),
        StopRecord(stop_id="S001", name_en="StopA", name_tc="A", autoskip=True),
    )
    inbound_sequences = (
        SequenceRecord("303", "Z", "bus", 1, "S003", record_kind="stop"),
        SequenceRecord("303", "Z", "bus", 2, "S002", record_kind="stop"),
        SequenceRecord("303", "Z", "bus", 3, "S001", record_kind="stop"),
    )
    inbound_view = RouteView(
        selection=RouteSelection("303", "Z", "bus"),
        stops=inbound_stops,
        sequences=inbound_sequences
    )
    
    # Create fare dataset with different fares for Y and Z
    fare_dataset = FareDataset(routes=(
        RouteFareRecord(
            route_id="303",
            full_fare="15.0",
            section_fares=(
                # Outbound (route_seq=1) fares - Y/O/1 direction
                FareRecord("303", 1, 1, 1, 3, "10.0"),  # S001 (seq=1) to S003 (seq=3)
                FareRecord("303", 1, 1, 2, 3, "6.0"),   # S002 (seq=2) to S003 (seq=3)
                # Inbound (route_seq=2) fares - Z/I/2 direction
                FareRecord("303", 2, 1, 1, 3, "12.0"),  # S003 (seq=1) to S001 (seq=3)
                FareRecord("303", 2, 1, 2, 3, "7.5"),   # S002 (seq=2) to S001 (seq=3)
            )
        ),
    ))
    
    result = build_hof_from_route(
        route_view=outbound_view,
        opposite_view=inbound_view,
        fare_dataset=fare_dataset
    )
    
    # Build stopreporter lookup by name
    stops_by_name = {stop.name: stop for stop in result.hof.stopreporter}
    
    # Check that nonautoskip (ordinary) variants carry section fares, while autoskip carries stop name (-1.0)
    # Outbound direction (Y/route_seq=1) uses Outbound_sectionfare
    assert stops_by_name["_StopA"].Outbound_sectionfare == "_StopA"
    assert stops_by_name["StopA"].Outbound_sectionfare == 10.0
    assert stops_by_name["_StopB"].Outbound_sectionfare == "_StopB"
    assert stops_by_name["StopB"].Outbound_sectionfare == 6.0
    
    # Inbound direction (Z/route_seq=2) uses Inbound_sectionfare
    # These are for the opposite view and should NOT be -1.0 on ordinary variant
    assert stops_by_name["_StopC"].Inbound_sectionfare == "_StopC"
    assert stops_by_name["StopC"].Inbound_sectionfare == 12.0
    assert stops_by_name["_StopB"].Inbound_sectionfare == "_StopB"
    assert stops_by_name["StopB"].Inbound_sectionfare == 7.5


def test_terminus_synthetic_filtering_by_direction():
    """Gap 3: Each direction list should include only its applicable
    welcome/thank-you terminus synthetic entries, not both directions'."""
    
    # Create paired views
    outbound_stops = (
        StopRecord(stop_id="S001", name_en="North", name_tc="北", autoskip=True),
        StopRecord(stop_id="S002", name_en="South", name_tc="南", autoskip=True),
    )
    outbound_sequences = (
        SequenceRecord("404", "Y", "bus", 1, "S001", record_kind="stop"),
        SequenceRecord("404", "Y", "bus", 2, "S002", record_kind="stop"),
    )
    outbound_view = RouteView(
        selection=RouteSelection("404", "Y", "bus"),
        stops=outbound_stops,
        sequences=outbound_sequences
    )
    
    inbound_stops = (
        StopRecord(stop_id="S002", name_en="South", name_tc="南", autoskip=True),
        StopRecord(stop_id="S001", name_en="North", name_tc="北", autoskip=True),
    )
    inbound_sequences = (
        SequenceRecord("404", "Z", "bus", 1, "S002", record_kind="stop"),
        SequenceRecord("404", "Z", "bus", 2, "S001", record_kind="stop"),
    )
    inbound_view = RouteView(
        selection=RouteSelection("404", "Z", "bus"),
        stops=inbound_stops,
        sequences=inbound_sequences
    )
    
    # Create termini with distinct codes
    termini = (
        TerminusRecord(code="404-Y", route="404", destination="South", busfull="", flip_pages=()),
        TerminusRecord(code="404-Z", route="404", destination="North", busfull="", flip_pages=()),
    )
    
    result = build_hof_from_route(
        route_view=outbound_view,
        opposite_view=inbound_view,
        termini=termini
    )
    
    infosys = result.hof.infosystem[0]
    
    # Direction 1 should have only Y terminus synthetic entries
    dir1_synthetics = [name for name in infosys.busstop_list1_class._busstops if name.startswith('~') or name.startswith('#')]
    assert any("404_Y" in name for name in dir1_synthetics), "Direction 1 should have Y terminus entries"
    assert not any("404_Z" in name for name in dir1_synthetics), "Direction 1 should NOT have Z terminus entries"
    
    # Direction 2 should have only Z terminus synthetic entries
    dir2_synthetics = [name for name in infosys.busstop_list2_class._busstops if name.startswith('~') or name.startswith('#')]
    assert any("404_Z" in name for name in dir2_synthetics), "Direction 2 should have Z terminus entries"
    assert not any("404_Y" in name for name in dir2_synthetics), "Direction 2 should NOT have Y terminus entries"
    
    # Each direction should have exactly 2 synthetic entries (welcome and thank-you)
    assert len(dir1_synthetics) == 2, f"Direction 1 should have exactly 2 synthetics, got {len(dir1_synthetics)}: {dir1_synthetics}"
    assert len(dir2_synthetics) == 2, f"Direction 2 should have exactly 2 synthetics, got {len(dir2_synthetics)}: {dir2_synthetics}"
