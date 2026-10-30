"""Tests for Task 4: HOF Stop Reporter and Infosystem Construction - Corrected Version"""

import pytest

from app.kmb_hof.hof_builder import build_hof_from_route
from app.kmb_hof.models import (
    RouteSelection,
    RouteView,
    SequenceRecord,
    StopRecord,
    TerminusRecord,
)


def test_infosystem_lists_contain_exact_order_autoskip_phth_ordinary():
    """Verify each direction's infosystem contains autoskip, PHTH (conditional), ordinary in exact order."""
    # Setup: Two stops, one with PHTH audio
    stops = (
        StopRecord(stop_id="S001", name_tc="第一", name_en="First", name_pth="", audio_tc="01-TC.ogg", audio_en="01-EN.ogg", audio_pth=None, autoskip=True),
        StopRecord(stop_id="S002", name_tc="第二", name_en="Second", name_pth="", audio_tc="02-TC.ogg", audio_en="02-EN.ogg", audio_pth="PTH.ogg", autoskip=True),
    )
    sequences = (
        SequenceRecord("101R", "O", "bus", 1, "S001", 0, "stop"),
        SequenceRecord("101R", "O", "bus", 2, "S002", 1000, "stop"),
    )
    route_view = RouteView(
        selection=RouteSelection("101R", "O", "bus"),
        stops=stops,
        sequences=sequences,
        section_boundaries=(),
    )
    termini = (
        TerminusRecord(code="101R-O", route="101R", destination="Terminal", busfull="Bus Full", flip_pages=(), welcome_display="Welcome", thank_you_display="Thank You"),
    )
    
    result = build_hof_from_route(route_view=route_view, termini=termini)
    
    # Extract infosystem bustoplist1
    infosys = result.hof.infosystem[0]
    names = infosys.busstop_list1_class._busstops
    ids = infosys.busstop_list1_class.bustops_withid
    
    # Expected order:
    # Welcome (~101R_O)
    # Autoskip S001 (_First)
    # Ordinary S001 (First)
    # Autoskip S002 (_Second)
    # PHTH (_PleaseHoldTheHandrail_HKBTS_KMB)
    # Ordinary S002 (Second)
    # Thank-you (#101R_O)
    
    assert len(names) == len(ids), f"Names and IDs must be parallel lists: {len(names)} names vs {len(ids)} ids"
    assert names[0] == "~101R_O", f"First entry should be welcome, got: {names[0]}"
    assert names[1] == "_First", f"Second entry should be autoskip for S001, got: {names[1]}"
    assert names[2] == "First", f"Third entry should be ordinary for S001, got: {names[2]}"
    assert names[3] == "_Second", f"Fourth entry should be autoskip for S002, got: {names[3]}"
    assert names[4] == "_PleaseHoldTheHandrail_HKBTS_KMB", f"Fifth entry should be PHTH, got: {names[4]}"
    assert names[5] == "Second", f"Sixth entry should be ordinary for S002, got: {names[5]}"
    assert names[6] == "#101R_O", f"Seventh entry should be thank-you, got: {names[6]}"
    
    # Verify IDs resolve to correct stopreporter records
    stopreporter_by_id = {s.busstopID: s for s in result.hof.stopreporter}
    assert ids[0] in stopreporter_by_id, "Welcome ID must resolve to stopreporter"
    assert ids[1] in stopreporter_by_id, "Autoskip S001 ID must resolve to stopreporter"
    assert ids[2] in stopreporter_by_id, "Ordinary S001 ID must resolve to stopreporter"
    assert ids[4] in stopreporter_by_id, "PHTH ID must resolve to stopreporter"
    
    # Verify stopreporter names match infosystem names
    assert stopreporter_by_id[ids[0]].name == names[0]
    assert stopreporter_by_id[ids[1]].name == names[1]
    assert stopreporter_by_id[ids[2]].name == names[2]
    assert stopreporter_by_id[ids[4]].name == names[4]


def test_repeated_stop_occurrences_remain_distinct():
    """Verify repeated stop IDs in same direction get distinct stopreporter entries with unique IDs."""
    # Loop route: S001 → S002 → S001
    stops = (
        StopRecord(stop_id="S001", name_tc="第一", name_en="First", autoskip=True),
        StopRecord(stop_id="S002", name_tc="第二", name_en="Second", autoskip=True),
    )
    sequences = (
        SequenceRecord("101R", "O", "bus", 1, "S001", 0, "stop"),
        SequenceRecord("101R", "O", "bus", 2, "S002", 1000, "stop"),
        SequenceRecord("101R", "O", "bus", 3, "S001", 2000, "stop"),  # Repeated S001
    )
    route_view = RouteView(
        selection=RouteSelection("101R", "O", "bus"),
        stops=stops,
        sequences=sequences,
        section_boundaries=(),
    )
    termini = ()
    
    result = build_hof_from_route(route_view=route_view, termini=termini)
    
    # Find all stopreporter entries for "First" (S001)
    first_entries = [s for s in result.hof.stopreporter if s.name == "First"]
    autoskip_first_entries = [s for s in result.hof.stopreporter if s.name == "_First"]
    
    # Should have 2 ordinary "First" entries (one per occurrence)
    assert len(first_entries) == 2, f"Should have 2 ordinary entries for repeated S001, got {len(first_entries)}"
    
    # Should have 2 autoskip "_First" entries
    assert len(autoskip_first_entries) == 2, f"Should have 2 autoskip entries for repeated S001, got {len(autoskip_first_entries)}"
    
    # All IDs should be unique
    all_first_ids = [s.busstopID for s in first_entries + autoskip_first_entries]
    assert len(all_first_ids) == len(set(all_first_ids)), "All IDs should be unique"
    
    # Infosystem should list both occurrences
    infosys = result.hof.infosystem[0]
    names = infosys.busstop_list1_class._busstops
    
    # Count occurrences in infosystem list
    first_count = names.count("First")
    autoskip_first_count = names.count("_First")
    
    assert first_count == 2, f"Infosystem should list 'First' twice, got {first_count}"
    assert autoskip_first_count == 2, f"Infosystem should list '_First' twice, got {autoskip_first_count}"


def test_welcome_thankyou_only_match_their_direction():
    """Verify welcome/thank-you entries only appear in matching direction."""
    stops_dir1 = (
        StopRecord(stop_id="S001", name_tc="第一", name_en="First"),
    )
    sequences_dir1 = (
        SequenceRecord("101R", "O", "bus", 1, "S001", 0, "stop"),
    )
    stops_dir2 = (
        StopRecord(stop_id="S002", name_tc="第二", name_en="Second"),
    )
    sequences_dir2 = (
        SequenceRecord("101R", "I", "bus", 1, "S002", 0, "stop"),
    )
    
    route_view_dir1 = RouteView(
        selection=RouteSelection("101R", "O", "bus"),
        stops=stops_dir1,
        sequences=sequences_dir1,
        section_boundaries=(),
    )
    route_view_dir2 = RouteView(
        selection=RouteSelection("101R", "I", "bus"),
        stops=stops_dir2,
        sequences=sequences_dir2,
        section_boundaries=(),
    )
    
    # Termini with distinct bounds
    termini = (
        TerminusRecord(code="101R-O", route="101R", destination="Terminal A", busfull="Full A", flip_pages=(), welcome_display="Welcome A", thank_you_display="Thanks A"),
        TerminusRecord(code="101R-I", route="101R", destination="Terminal B", busfull="Full B", flip_pages=(), welcome_display="Welcome B", thank_you_display="Thanks B"),
    )
    
    result = build_hof_from_route(
        route_view=route_view_dir1,
        opposite_view=route_view_dir2,
        termini=termini,
    )
    
    infosys = result.hof.infosystem[0]
    names_dir1 = infosys.busstop_list1_class._busstops
    names_dir2 = infosys.busstop_list2_class._busstops
    
    # Direction 1 (O) should have O-bound terminus entries
    assert "~101R_O" in names_dir1, f"Dir1 should have outbound welcome, got: {names_dir1}"
    assert "#101R_O" in names_dir1, f"Dir1 should have outbound thank-you, got: {names_dir1}"
    assert "~101R_I" not in names_dir1, "Dir1 should NOT have inbound welcome"
    assert "#101R_I" not in names_dir1, "Dir1 should NOT have inbound thank-you"
    
    # Direction 2 (I) should have I-bound terminus entries
    assert "~101R_I" in names_dir2, f"Dir2 should have inbound welcome, got: {names_dir2}"
    assert "#101R_I" in names_dir2, f"Dir2 should have inbound thank-you, got: {names_dir2}"
    assert "~101R_O" not in names_dir2, "Dir2 should NOT have outbound welcome"
    assert "#101R_O" not in names_dir2, "Dir2 should NOT have outbound thank-you"


def test_shared_phth_registered_once():
    """Verify shared PHTH stopreporter is registered once, not duplicated per stop."""
    stops = (
        StopRecord(stop_id="S001", name_tc="第一", name_en="First", audio_pth="PTH1.ogg"),
        StopRecord(stop_id="S002", name_tc="第二", name_en="Second", audio_pth="PTH2.ogg"),
        StopRecord(stop_id="S003", name_tc="第三", name_en="Third", audio_pth="PTH3.ogg"),
    )
    sequences = (
        SequenceRecord("101R", "O", "bus", 1, "S001", 0, "stop"),
        SequenceRecord("101R", "O", "bus", 2, "S002", 1000, "stop"),
        SequenceRecord("101R", "O", "bus", 3, "S003", 2000, "stop"),
    )
    route_view = RouteView(
        selection=RouteSelection("101R", "O", "bus"),
        stops=stops,
        sequences=sequences,
        section_boundaries=(),
    )
    termini = ()
    
    result = build_hof_from_route(route_view=route_view, termini=termini)
    
    # Find PHTH stopreporter entries
    phth_entries = [s for s in result.hof.stopreporter if s.name == "_PleaseHoldTheHandrail_HKBTS_KMB"]
    
    # Should be exactly 1 PHTH entry
    assert len(phth_entries) == 1, f"Expected 1 PHTH entry, found {len(phth_entries)}"
    
    # But infosystem should reference it 3 times (once per stop with audio_pth)
    infosys = result.hof.infosystem[0]
    names = infosys.busstop_list1_class._busstops
    phth_count = names.count("_PleaseHoldTheHandrail_HKBTS_KMB")
    assert phth_count == 3, f"Expected 3 PHTH references in infosystem, found {phth_count}"


def test_each_direction_uses_own_ordered_sequences():
    """Verify each direction builds lists from its own sequence order, not reversed."""
    # Direction 1: S001 → S002 → S003
    stops_dir1 = (
        StopRecord(stop_id="S001", name_tc="第一", name_en="First"),
        StopRecord(stop_id="S002", name_tc="第二", name_en="Second"),
        StopRecord(stop_id="S003", name_tc="第三", name_en="Third"),
    )
    sequences_dir1 = (
        SequenceRecord("101R", "O", "bus", 1, "S001", 0, "stop"),
        SequenceRecord("101R", "O", "bus", 2, "S002", 1000, "stop"),
        SequenceRecord("101R", "O", "bus", 3, "S003", 2000, "stop"),
    )
    
    # Direction 2: S004 → S005 → S006 (different stops, NOT reversed)
    stops_dir2 = (
        StopRecord(stop_id="S004", name_tc="第四", name_en="Fourth"),
        StopRecord(stop_id="S005", name_tc="第五", name_en="Fifth"),
        StopRecord(stop_id="S006", name_tc="第六", name_en="Sixth"),
    )
    sequences_dir2 = (
        SequenceRecord("101R", "I", "bus", 1, "S004", 0, "stop"),
        SequenceRecord("101R", "I", "bus", 2, "S005", 1000, "stop"),
        SequenceRecord("101R", "I", "bus", 3, "S006", 2000, "stop"),
    )
    
    route_view_dir1 = RouteView(
        selection=RouteSelection("101R", "O", "bus"),
        stops=stops_dir1,
        sequences=sequences_dir1,
        section_boundaries=(),
    )
    route_view_dir2 = RouteView(
        selection=RouteSelection("101R", "I", "bus"),
        stops=stops_dir2,
        sequences=sequences_dir2,
        section_boundaries=(),
    )
    
    result = build_hof_from_route(
        route_view=route_view_dir1,
        opposite_view=route_view_dir2,
        termini=(),
    )
    
    infosys = result.hof.infosystem[0]
    names_dir1 = infosys.busstop_list1_class._busstops
    names_dir2 = infosys.busstop_list2_class._busstops
    
    # Filter to regular stop names (ignore autoskip variants)
    regular_stops_dir1 = [n for n in names_dir1 if not n.startswith("_") and not n.startswith("~") and not n.startswith("#")]
    regular_stops_dir2 = [n for n in names_dir2 if not n.startswith("_") and not n.startswith("~") and not n.startswith("#")]
    
    # Direction 1 should be: First, Second, Third (in that order)
    assert regular_stops_dir1 == ["First", "Second", "Third"], f"Dir1 order wrong: {regular_stops_dir1}"
    
    # Direction 2 should be: Fourth, Fifth, Sixth (NOT reversed from dir1)
    assert regular_stops_dir2 == ["Fourth", "Fifth", "Sixth"], f"Dir2 order wrong: {regular_stops_dir2}"


def test_hof_display_preserves_at_markers():
    """Verify HOF display text preserves @ markers and converts | and > to @."""
    stops = (
        StopRecord(stop_id="S001", name_tc="第一", name_en="First|Station>North", autoskip=True),
    )
    sequences = (
        SequenceRecord("101R", "O", "bus", 1, "S001", 0, "stop"),
    )
    route_view = RouteView(
        selection=RouteSelection("101R", "O", "bus"),
        stops=stops,
        sequences=sequences,
        section_boundaries=(),
    )
    termini = ()
    
    result = build_hof_from_route(route_view=route_view, termini=termini)
    
    # Find stopreporter for S001 - should use runtime_name which normalizes | and > to @
    # But EngDisplay should preserve @
    first_ordinary = [s for s in result.hof.stopreporter if "First" in s.name and not s.name.startswith("_")][0]
    
    # Spec 3.1: name is the readable form (markers as spaces) plus tail "!" because the padded display has 3 @
    assert first_ordinary.name == "First Station North!", f"Expected 'First Station North!', got '{first_ordinary.name}'"

    # Spec 3.2: | and > fold to @; two @ are padded to three
    assert first_ordinary.EngDisplay == "First@Station@North@", f"Expected display 'First@Station@North@', got '{first_ordinary.EngDisplay}'"
