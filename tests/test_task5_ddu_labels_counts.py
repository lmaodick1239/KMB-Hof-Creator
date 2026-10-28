"""
Task 5: Test DDU direction labels from endpoint stops and independent section counts.

Requirements:
1. DDU direction labels use opposite endpoint stop's name_en (last stop in each direction)
2. Fallback to terminus.destination only when endpoint metadata unavailable
3. DDU sectiontimes_Y/Z map to Y/O/1 and Z/I/2 bounds independently
4. When opposite view missing, leave unresolved (not copied or placeholder)
5. Preserve busfull, flip-page order/empty slots, RTID
"""

import pytest
from app.kmb_hof.hof_builder import build_hof_from_route
from app.kmb_hof.models import (
    RouteView, RouteSelection, StopRecord, SequenceRecord, 
    TerminusRecord, SectionBoundary
)


def test_ddu_direction_labels_from_endpoint_stops():
    """
    DDU direction labels should use the last stop's name_en from each direction,
    not terminus.destination, when endpoint metadata is available.
    """
    # Outbound: S001 → S002 → S003 (endpoint is S003: "Wan Chai")
    # Inbound: S004 → S005 → S006 (endpoint is S006: "Central Station")
    stops = (
        StopRecord(stop_id="S001", name_en="Admiralty", name_tc="金鐘"),
        StopRecord(stop_id="S002", name_en="Queensway", name_tc="金鐘道"),
        StopRecord(stop_id="S003", name_en="Wan Chai", name_tc="灣仔"),
        StopRecord(stop_id="S004", name_en="Causeway Bay", name_tc="銅鑼灣"),
        StopRecord(stop_id="S005", name_en="Hennessy Road", name_tc="軒尼詩道"),
        StopRecord(stop_id="S006", name_en="Central Station", name_tc="中環站"),
    )
    
    # Outbound sequences
    sequences_outbound = (
        SequenceRecord("101", "O", "bus", 1, "S001", record_kind="stop"),
        SequenceRecord("101", "O", "bus", 2, "S002", record_kind="stop"),
        SequenceRecord("101", "O", "bus", 3, "S003", record_kind="stop"),
    )
    
    # Inbound sequences
    sequences_inbound = (
        SequenceRecord("101", "I", "bus", 1, "S004", record_kind="stop"),
        SequenceRecord("101", "I", "bus", 2, "S005", record_kind="stop"),
        SequenceRecord("101", "I", "bus", 3, "S006", record_kind="stop"),
    )
    
    view_outbound = RouteView(
        selection=RouteSelection("101", "O", "bus"),
        stops=stops,
        sequences=sequences_outbound
    )
    
    view_inbound = RouteView(
        selection=RouteSelection("101", "I", "bus"),
        stops=stops,
        sequences=sequences_inbound
    )
    
    # Terminus with DIFFERENT destinations (should be overridden by endpoint stops)
    termini = (
        TerminusRecord(
            route="101",
            code="101-O",
            destination="Old Outbound Terminus",  # Should NOT be used
            welcome_display="Welcome",
            thank_you_display="Thank You",
            busfull="Bus Full O",
            flip_pages=("1",)
        ),
        TerminusRecord(
            route="101",
            code="101-I",
            destination="Old Inbound Terminus",  # Should NOT be used
            welcome_display="Welcome Back",
            thank_you_display="Thanks",
            busfull="Bus Full I",
            flip_pages=("2",)
        ),
    )
    
    result = build_hof_from_route(
        route_view=view_outbound,
        opposite_view=view_inbound,
        termini=termini,
        fare_dataset=None,
        route_fare_list=None,
        audio_root=None
    )
    
    hof = result.hof
    
    # DDU direction labels should come from endpoint stops, NOT terminus.destination
    assert hof.ddu[0].Outbound_dir == "Wan Chai", \
        f"Expected outbound label from endpoint S003, got {hof.ddu[0].Outbound_dir}"
    
    assert hof.ddu[0].Inbound_dir == "Central Station", \
        f"Expected inbound label from endpoint S006, got {hof.ddu[0].Inbound_dir}"
    
    # Infosystem should also use endpoint-derived labels
    assert hof.infosystem[0].direction1 == "Wan Chai"
    assert hof.infosystem[0].direction2 == "Central Station"
    
    # Terminus records should preserve busfull and flip pages
    terminus_outbound = next(t for t in hof.termini if t.RTID == "000101+Old Outbound Terminus")
    terminus_inbound = next(t for t in hof.termini if t.RTID == "000101+Old Inbound Terminus")
    
    assert terminus_outbound.busfull == "Bus Full O"
    assert terminus_inbound.busfull == "Bus Full I"
    assert terminus_outbound.flip == ["1"]
    assert terminus_inbound.flip == ["2"]


def test_ddu_direction_labels_fallback_to_terminus_destination():
    """
    When endpoint stop has no name_en, DDU labels should fallback to 
    matching terminus.destination.
    """
    # Stops with missing name_en for endpoints
    stops = (
        StopRecord(stop_id="S001", name_en="First Stop", name_tc="第一站"),
        StopRecord(stop_id="S002", name_en="", name_tc="第二站"),  # Missing name_en!
        StopRecord(stop_id="S003", name_en="Third Stop", name_tc="第三站"),
        StopRecord(stop_id="S004", name_en="", name_tc="第四站"),  # Missing name_en!
    )
    
    sequences_outbound = (
        SequenceRecord("202", "O", "bus", 1, "S001", record_kind="stop"),
        SequenceRecord("202", "O", "bus", 2, "S002", record_kind="stop"),  # Endpoint missing name_en
    )
    
    sequences_inbound = (
        SequenceRecord("202", "I", "bus", 1, "S003", record_kind="stop"),
        SequenceRecord("202", "I", "bus", 2, "S004", record_kind="stop"),  # Endpoint missing name_en
    )
    
    view_outbound = RouteView(
        selection=RouteSelection("202", "O", "bus"),
        stops=stops,
        sequences=sequences_outbound
    )
    
    view_inbound = RouteView(
        selection=RouteSelection("202", "I", "bus"),
        stops=stops,
        sequences=sequences_inbound
    )
    
    termini = (
        TerminusRecord(
            route="202",
            code="202-O",
            destination="Terminus Outbound Dest",  # Should be used as fallback
            welcome_display="Welcome",
            thank_you_display="Thank You"
        ),
        TerminusRecord(
            route="202",
            code="202-I",
            destination="Terminus Inbound Dest",  # Should be used as fallback
            welcome_display="Welcome",
            thank_you_display="Thank You"
        ),
    )
    
    result = build_hof_from_route(
        route_view=view_outbound,
        opposite_view=view_inbound,
        termini=termini,
        fare_dataset=None,
        route_fare_list=None,
        audio_root=None
    )
    
    hof = result.hof
    
    # Should fallback to terminus.destination
    assert hof.ddu[0].Outbound_dir == "Terminus Outbound Dest"
    assert hof.ddu[0].Inbound_dir == "Terminus Inbound Dest"


def test_ddu_sectiontimes_map_by_bound_not_dir_order():
    """
    DDU sectiontimes_Y and sectiontimes_Z should map to Y/O/1 and Z/I/2 bounds
    independently, not blindly to dir1/dir2 order.
    
    When dir1=I and dir2=O, the counts should still map correctly:
    - sectiontimes_Y = count from O-bound view
    - sectiontimes_Z = count from I-bound view
    """
    stops = (
        StopRecord(stop_id="S001", name_en="Stop One"),
        StopRecord(stop_id="S002", name_en="Stop Two"),
        StopRecord(stop_id="S003", name_en="Stop Three"),
        StopRecord(stop_id="S004", name_en="Stop Four"),
        StopRecord(stop_id="S005", name_en="Stop Five"),
    )
    
    # Inbound has 3 stops, 2 section boundaries
    sequences_inbound = (
        SequenceRecord("303", "I", "bus", 1, "S001", record_kind="stop"),
        SequenceRecord("303", "I", "bus", 2, "S002", record_kind="stop"),
        SequenceRecord("303", "I", "bus", 3, "S003", record_kind="stop"),
    )
    
    section_boundaries_inbound = (
        SectionBoundary(sect_id="SECT1", sequence=998, next_stop_seq=2, fare_amount="$5.0", route_id="303"),
        SectionBoundary(sect_id="SECT2", sequence=999, next_stop_seq=3, fare_amount="$6.0", route_id="303"),
    )
    
    # Outbound has 5 stops, 4 section boundaries
    sequences_outbound = (
        SequenceRecord("303", "O", "bus", 1, "S001", record_kind="stop"),
        SequenceRecord("303", "O", "bus", 2, "S002", record_kind="stop"),
        SequenceRecord("303", "O", "bus", 3, "S003", record_kind="stop"),
        SequenceRecord("303", "O", "bus", 4, "S004", record_kind="stop"),
        SequenceRecord("303", "O", "bus", 5, "S005", record_kind="stop"),
    )
    
    section_boundaries_outbound = (
        SectionBoundary(sect_id="SECT1", sequence=998, next_stop_seq=2, fare_amount="$5.0", route_id="303"),
        SectionBoundary(sect_id="SECT2", sequence=999, next_stop_seq=3, fare_amount="$6.0", route_id="303"),
        SectionBoundary(sect_id="SECT3", sequence=1000, next_stop_seq=4, fare_amount="$7.0", route_id="303"),
        SectionBoundary(sect_id="SECT4", sequence=1001, next_stop_seq=5, fare_amount="$8.0", route_id="303"),
    )
    
    # dir1 = I (inbound, 2 boundaries)
    view_inbound = RouteView(
        selection=RouteSelection("303", "I", "bus"),
        stops=stops,
        sequences=sequences_inbound,
        section_boundaries=section_boundaries_inbound
    )
    
    # dir2 = O (outbound, 4 boundaries)
    view_outbound = RouteView(
        selection=RouteSelection("303", "O", "bus"),
        stops=stops,
        sequences=sequences_outbound,
        section_boundaries=section_boundaries_outbound
    )
    
    termini = (
        TerminusRecord(route="303", code="303-I", destination="Inbound End"),
        TerminusRecord(route="303", code="303-O", destination="Outbound End"),
    )
    
    result = build_hof_from_route(
        route_view=view_inbound,  # dir1 = I-bound
        opposite_view=view_outbound,  # dir2 = O-bound
        termini=termini,
        fare_dataset=None,
        route_fare_list=None,
        audio_root=None
    )
    
    hof = result.hof
    
    # sectiontimes_Y should map to O-bound (4 boundaries), NOT dir1
    # sectiontimes_Z should map to I-bound (2 boundaries), NOT dir2
    assert hof.ddu[0].sectiontimes_Y == 4, \
        f"Expected sectiontimes_Y=4 (O-bound count), got {hof.ddu[0].sectiontimes_Y}"
    
    assert hof.ddu[0].sectiontimes_Z == 2, \
        f"Expected sectiontimes_Z=2 (I-bound count), got {hof.ddu[0].sectiontimes_Z}"


def test_ddu_single_direction_leaves_opposite_unresolved():
    """
    When only one direction exists (opposite_view=None), the opposite side's
    sectiontime should be -1 (unresolved), not copied or set to 0.
    """
    stops = (
        StopRecord(stop_id="S001", name_en="First"),
        StopRecord(stop_id="S002", name_en="Second"),
        StopRecord(stop_id="S003", name_en="Third"),
    )
    
    sequences = (
        SequenceRecord("404", "O", "bus", 1, "S001", record_kind="stop"),
        SequenceRecord("404", "O", "bus", 2, "S002", record_kind="stop"),
        SequenceRecord("404", "O", "bus", 3, "S003", record_kind="stop"),
    )
    
    section_boundaries = (
        SectionBoundary(sect_id="SECT1", sequence=998, next_stop_seq=2, fare_amount="$5.0", route_id="404"),
        SectionBoundary(sect_id="SECT2", sequence=999, next_stop_seq=3, fare_amount="$6.0", route_id="404"),
    )
    
    view = RouteView(
        selection=RouteSelection("404", "O", "bus"),
        stops=stops,
        sequences=sequences,
        section_boundaries=section_boundaries
    )
    
    termini = (
        TerminusRecord(route="404", code="404-O", destination="Only Terminus"),
    )
    
    result = build_hof_from_route(
        route_view=view,
        opposite_view=None,  # Single direction only
        termini=termini,
        fare_dataset=None,
        route_fare_list=None,
        audio_root=None
    )
    
    hof = result.hof
    
    # O-bound maps to sectiontimes_Y
    assert hof.ddu[0].sectiontimes_Y == 2, \
        f"Expected sectiontimes_Y=2 (O-bound), got {hof.ddu[0].sectiontimes_Y}"
    
    # No I-bound: sectiontimes_Z should be -1 (unresolved)
    assert hof.ddu[0].sectiontimes_Z == -1, \
        f"Expected sectiontimes_Z=-1 (no opposite view), got {hof.ddu[0].sectiontimes_Z}"
    
    # Direction label for opposite should be unresolved placeholder
    assert hof.ddu[0].Inbound_dir == "(unresolved)", \
        f"Expected Inbound_dir='(unresolved)', got {hof.ddu[0].Inbound_dir}"


def test_terminus_fields_preserved_through_hof_apis():
    """
    Verify busfull, flip page order/empty slots, and RTID are preserved
    through the public HOF APIs without corruption.
    """
    stops = (
        StopRecord(stop_id="S001", name_en="Start"),
        StopRecord(stop_id="S002", name_en="End"),
    )
    
    sequences = (
        SequenceRecord("505", "Y", "bus", 1, "S001", record_kind="stop"),
        SequenceRecord("505", "Y", "bus", 2, "S002", record_kind="stop"),
    )
    
    view = RouteView(
        selection=RouteSelection("505", "Y", "bus"),
        stops=stops,
        sequences=sequences
    )
    
    # Test various flip page patterns
    termini = (
        TerminusRecord(
            route="505",
            code="505-Y-SPECIAL",
            destination="Test Destination",
            welcome_display="Welcome Text",
            thank_you_display="Thank You Text",
            busfull="Custom Bus Full Message",
            flip_pages=("1", "3", "5")  # Non-contiguous pages (strings as HOF expects)
        ),
    )
    
    result = build_hof_from_route(
        route_view=view,
        opposite_view=None,
        termini=termini,
        fare_dataset=None,
        route_fare_list=None,
        audio_root=None
    )
    
    hof = result.hof
    terminus = hof.termini[0]
    
    # Verify all fields preserved exactly
    # RTID format is HOF internal: zero-padded route + "+" + destination
    assert terminus.RTID == "000505+Test Destination", f"RTID corrupted: {terminus.RTID}"
    assert terminus.busfull == "Custom Bus Full Message", f"busfull corrupted: {terminus.busfull}"
    assert terminus.flip == ["1", "3", "5"], f"flip pages corrupted or reordered: {terminus.flip}"
    assert terminus.destination == "Test Destination"


def test_ddu_sectiontimes_single_direction_I_bound():
    """
    When single direction is I-bound, sectiontimes_Z should have the count
    and sectiontimes_Y should be -1 (unresolved).
    """
    stops = (
        StopRecord(stop_id="S001", name_en="A"),
        StopRecord(stop_id="S002", name_en="B"),
        StopRecord(stop_id="S003", name_en="C"),
        StopRecord(stop_id="S004", name_en="D"),
    )
    
    sequences = (
        SequenceRecord("606", "I", "bus", 1, "S001", record_kind="stop"),
        SequenceRecord("606", "I", "bus", 2, "S002", record_kind="stop"),
        SequenceRecord("606", "I", "bus", 3, "S003", record_kind="stop"),
        SequenceRecord("606", "I", "bus", 4, "S004", record_kind="stop"),
    )
    
    section_boundaries = (
        SectionBoundary(sect_id="SECT1", sequence=998, next_stop_seq=2, fare_amount="$5.0", route_id="606"),
        SectionBoundary(sect_id="SECT2", sequence=999, next_stop_seq=3, fare_amount="$6.0", route_id="606"),
        SectionBoundary(sect_id="SECT3", sequence=1000, next_stop_seq=4, fare_amount="$7.0", route_id="606"),
    )
    
    view = RouteView(
        selection=RouteSelection("606", "I", "bus"),
        stops=stops,
        sequences=sequences,
        section_boundaries=section_boundaries
    )
    
    termini = (
        TerminusRecord(route="606", code="606-I", destination="I-Bound Only"),
    )
    
    result = build_hof_from_route(
        route_view=view,
        opposite_view=None,
        termini=termini,
        fare_dataset=None,
        route_fare_list=None,
        audio_root=None
    )
    
    hof = result.hof
    
    # I-bound maps to sectiontimes_Z
    assert hof.ddu[0].sectiontimes_Z == 3, \
        f"Expected sectiontimes_Z=3 (I-bound), got {hof.ddu[0].sectiontimes_Z}"
    
    # No O-bound: sectiontimes_Y should be -1 (unresolved)
    assert hof.ddu[0].sectiontimes_Y == -1, \
        f"Expected sectiontimes_Y=-1 (no O-bound view), got {hof.ddu[0].sectiontimes_Y}"
