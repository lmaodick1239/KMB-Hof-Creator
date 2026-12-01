"""Direction slots, paired fares, and announcement ownership in built HOFs."""

import pytest

from app.kmb_hof.hof_builder import build_hof_from_route
from app.kmb_hof.models import (
    FareDataset,
    FareRecord,
    RouteFareRecord,
    RouteSelection,
    RouteView,
    SectionBoundary,
    SequenceRecord,
    StopRecord,
    TerminusRecord,
)


@pytest.mark.parametrize("out_bound, in_bound", [("Y", "Z"), ("O", "I"), ("1", "2")])
@pytest.mark.parametrize("inbound_first", [False, True], ids=["outbound-first", "inbound-first"])
def test_direction_slots_follow_bounds_regardless_of_input_order(out_bound, in_bound, inbound_first):
    stops = (StopRecord("S1", name_en="Start"), StopRecord("S2", name_en="Middle"), StopRecord("S3", name_en="End"))
    outbound = RouteView(
        RouteSelection("101", out_bound, "bus"), stops=stops,
        sequences=tuple(SequenceRecord("101", out_bound, "bus", n, stop.stop_id) for n, stop in enumerate(stops, 1)),
        section_boundaries=(SectionBoundary("OUT1", 998, 2, "$5", "101"), SectionBoundary("OUT2", 999, 3, "$6", "101")),
    )
    inbound = RouteView(
        RouteSelection("101", in_bound, "bus"), stops=stops,
        sequences=tuple(SequenceRecord("101", in_bound, "bus", n, stop.stop_id) for n, stop in enumerate(reversed(stops), 1)),
        section_boundaries=(SectionBoundary("IN1", 998, 2, "$7", "101"),),
    )
    termini = tuple(TerminusRecord(f"101-{bound}", "101", dest) for bound, dest in [(out_bound, "End"), (in_bound, "Start")])
    first, second = (inbound, outbound) if inbound_first else (outbound, inbound)
    hof = build_hof_from_route(first, opposite_view=second, termini=termini).hof
    info, ddu = hof.infosystem[0], hof.ddu[0]

    assert info.busstop_list1_class._busstops == [f"~101_{out_bound}", "Start", "Middle", "End", f"#101_{out_bound}"]
    assert info.busstop_list2_class._busstops == [f"~101_{in_bound}", "End", "Middle", "Start", f"#101_{in_bound}"]
    assert (info.direction1, info.direction2) == ("End", "Start")
    assert (ddu.Outbound_dir, ddu.Inbound_dir) == ("End", "Start")
    assert (ddu.sectiontimes_Y, ddu.sectiontimes_Z) == (2, 1)
    by_id = {stop.busstopID: stop.name for stop in hof.stopreporter}
    for stop_list in (info.busstop_list1_class, info.busstop_list2_class):
        assert len(stop_list._busstops) == len(stop_list.bustops_withid)
        assert [by_id[stop_id] for stop_id in stop_list.bustops_withid] == stop_list._busstops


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
