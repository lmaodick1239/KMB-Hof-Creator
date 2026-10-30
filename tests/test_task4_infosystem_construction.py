"""Tests for Task 4: HOF Stop Reporter and Infosystem Construction.

Tests cover:
1. Exact list order (autoskip, PHTH, ordinary) for each direction
2. Synthetic direction entries (welcome/thank-you) only match their direction
3. Repeated stop occurrences remain deterministic and distinct
4. Names and IDs are built together and resolve to same stopreporter records
5. Lossless HOF runtime names and normalized HOF display text
"""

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
        StopRecord(stop_id="S001", name_tc="第一", name_en="First", audio_tc="01-TC.ogg", audio_en="01-EN.ogg", autoskip=True),
        StopRecord(stop_id="S002", name_tc="第二", name_en="Second", audio_tc="02-TC.ogg", audio_en="02-EN.ogg", audio_pth="PTH.ogg", autoskip=True),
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
        TerminusRecord(
            code="101R-O",
            route="101R",
            destination="Terminal",
            busfull="Bus Full",
            welcome_display="Welcome",
            thank_you_display="Thank You",
            flip_pages=()
        ),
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
    
    assert len(names) == len(ids), "Names and IDs must be parallel lists"
    assert names[0] == "~101R_O", "First entry should be welcome"
    assert names[1] == "_First", "Second entry should be autoskip for S001"
    assert names[2] == "First", "Third entry should be ordinary for S001"
    assert names[3] == "_Second", "Fourth entry should be autoskip for S002"
    assert names[4] == "_PleaseHoldTheHandrail_HKBTS_KMB", "Fifth entry should be PHTH"
    assert names[5] == "Second", "Sixth entry should be ordinary for S002"
    assert names[6] == "#101R_O", "Seventh entry should be thank-you"
    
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


def test_infosystem_phth_only_where_required():
    """Verify PHTH entry only appears for stops with audio_pth."""
    stops = (
        StopRecord(stop_id="S001", name_tc="第一", name_en="First", audio_tc="01-TC.ogg", audio_en="01-EN.ogg", autoskip=True),
        StopRecord(stop_id="S002", name_tc="第二", name_en="Second", audio_tc="02-TC.ogg", audio_en="02-EN.ogg", autoskip=True),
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
        TerminusRecord(
            code="101R-O",
            route="101R",
            destination="Terminal",
            busfull="Bus Full",
            welcome_display="Welcome",
            thank_you_display="Thank You",
            flip_pages=()
        ),
    )
    
    result = build_hof_from_route(route_view=route_view, termini=termini)
    
    infosys = result.hof.infosystem[0]
    names = infosys.busstop_list1_class._busstops
    
    # Expected: Welcome, _First, First, _Second, Second, Thank-you (NO PHTH)
    assert len(names) == 6
    assert "_PleaseHoldTheHandrail_HKBTS_KMB" not in names


def test_welcome_thankyou_only_match_their_direction():
    """Verify welcome/thank-you entries only appear in matching direction."""
    stops_dir1 = (
        StopRecord(stop_id="S001", name_tc="第一", name_en="First", audio_tc="01-TC.ogg", audio_en="01-EN.ogg"),
    )
    sequences_dir1 = (
        SequenceRecord("101R", "O", "bus", 1, "S001", 0, "stop"),
    )
    stops_dir2 = (
        StopRecord(stop_id="S002", name_tc="第二", name_en="Second", audio_tc="02-TC.ogg", audio_en="02-EN.ogg"),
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
        TerminusRecord(
            code="101R-O",
            route="101R",
            destination="Terminal A",
            busfull="Full A",
            welcome_display="Welcome A",
            thank_you_display="Thanks A",
            flip_pages=()
        ),
        TerminusRecord(
            code="101R-I",
            route="101R",
            destination="Terminal B",
            busfull="Full B",
            welcome_display="Welcome B",
            thank_you_display="Thanks B",
            flip_pages=()
        ),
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
    assert "~101R_O" in names_dir1, "Dir1 should have outbound welcome"
    assert "#101R_O" in names_dir1, "Dir1 should have outbound thank-you"
    assert "~101R_I" not in names_dir1, "Dir1 should NOT have inbound welcome"
    assert "#101R_I" not in names_dir1, "Dir1 should NOT have inbound thank-you"
    
    # Direction 2 (I) should have I-bound terminus entries
    assert "~101R_I" in names_dir2, "Dir2 should have inbound welcome"
    assert "#101R_I" in names_dir2, "Dir2 should have inbound thank-you"
    assert "~101R_O" not in names_dir2, "Dir2 should NOT have outbound welcome"
    assert "#101R_O" not in names_dir2, "Dir2 should NOT have outbound thank-you"


def test_repeated_stop_occurrences_remain_distinct():
    """Verify repeated stop IDs in same direction get distinct stopreporter entries with unique IDs."""
    # Loop route: S001 → S002 → S001
    stops = (
        StopRecord(stop_id="S001", name_tc="第一", name_en="First", audio_tc="01-TC.ogg", audio_en="01-EN.ogg", autoskip=True),
        StopRecord(stop_id="S002", name_tc="第二", name_en="Second", audio_tc="02-TC.ogg", audio_en="02-EN.ogg", autoskip=True),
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
    assert len(first_entries) == 2, "Should have 2 ordinary entries for repeated S001"
    
    # Should have 2 autoskip "_First" entries
    assert len(autoskip_first_entries) == 2, "Should have 2 autoskip entries for repeated S001"
    
    # All IDs should be unique
    all_first_ids = [s.busstopID for s in first_entries + autoskip_first_entries]
    assert len(all_first_ids) == len(set(all_first_ids)), "All IDs should be unique"
    
    # Infosystem should list both occurrences
    infosys = result.hof.infosystem[0]
    names = infosys.busstop_list1_class._busstops
    
    # Count occurrences in infosystem list
    first_count = names.count("First")
    autoskip_first_count = names.count("_First")
    
    assert first_count == 2, "Infosystem should list 'First' twice"
    assert autoskip_first_count == 2, "Infosystem should list '_First' twice"


def test_names_and_ids_resolve_to_same_stopreporter():
    """Verify infosystem names and IDs are parallel and resolve to matching stopreporter records."""
    stops = (
        StopRecord(stop_id="S001", name_tc="第一", name_en="First", audio_tc="01-TC.ogg", audio_en="01-EN.ogg"),
        StopRecord(stop_id="S002", name_tc="第二", name_en="Second", audio_tc="02-TC.ogg", audio_en="02-EN.ogg", audio_pth="PTH.ogg"),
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
    termini = ()
    
    result = build_hof_from_route(route_view=route_view, termini=termini)
    
    infosys = result.hof.infosystem[0]
    names = infosys.busstop_list1_class._busstops
    ids = infosys.busstop_list1_class.bustops_withid
    
    # Build ID→stopreporter lookup
    stopreporter_by_id = {s.busstopID: s for s in result.hof.stopreporter}
    
    # Verify every (name, id) pair resolves to matching stopreporter
    for name, id_val in zip(names, ids):
        assert id_val in stopreporter_by_id, f"ID {id_val} must exist in stopreporter"
        stopreporter = stopreporter_by_id[id_val]
        assert stopreporter.name == name, f"Name mismatch: infosystem={name}, stopreporter={stopreporter.name}"


def test_lossless_hof_runtime_names_preserved():
    """Verify HOF runtime names use lossless source names (name_en or stop_id)."""
    stops = (
        StopRecord(stop_id="S001", name_tc="第一", name_en="First", audio_tc="01-TC.ogg", audio_en="01-EN.ogg", autoskip=True),
        StopRecord(stop_id="S002", name_tc="", name_en="", audio_tc="02-TC.ogg", audio_en="02-EN.ogg", autoskip=True),  # Empty name_en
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
    termini = ()
    
    result = build_hof_from_route(route_view=route_view, termini=termini)
    
    # S001 should use name_en
    first_entries = [s for s in result.hof.stopreporter if "First" in s.name]
    assert len(first_entries) >= 2, "Should have autoskip and ordinary for S001"
    
    # S002 should use stop_id as fallback
    s002_entries = [s for s in result.hof.stopreporter if "S002" in s.name]
    assert len(s002_entries) >= 2, "Should have autoskip and ordinary for S002"
    assert any(s.name == "S002" for s in s002_entries), "Should use stop_id as runtime name"


def test_hof_display_text_normalized_with_at_markers():
    """Verify HOF display text uses @ for separators (| and > converted to @)."""
    stops = (
        StopRecord(stop_id="S001", name_tc="第一", name_en="First|Station>North", audio_tc="01-TC.ogg", audio_en="01-EN.ogg", autoskip=True),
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
    
    # Find stopreporter for S001
    # Spec 3.1: name = readable form + tail "!" (padded display has 3 @)
    first_ordinary = [s for s in result.hof.stopreporter if s.name == "First Station North!"][0]

    # Spec 3.2: | and > fold to @; two @ are padded to three
    assert first_ordinary.EngDisplay == "First@Station@North@", f"Expected 'First@Station@North@', got '{first_ordinary.EngDisplay}'"


def test_each_direction_uses_own_ordered_sequences():
    """Verify each direction builds lists from its own sequence order, not reversed."""
    # Direction 1: S001 → S002 → S003
    stops_dir1 = (
        StopRecord(stop_id="S001", name_tc="第一", name_en="First", audio_tc="01-TC.ogg", audio_en="01-EN.ogg"),
        StopRecord(stop_id="S002", name_tc="第二", name_en="Second", audio_tc="02-TC.ogg", audio_en="02-EN.ogg"),
        StopRecord(stop_id="S003", name_tc="第三", name_en="Third", audio_tc="03-TC.ogg", audio_en="03-EN.ogg"),
    )
    sequences_dir1 = (
        SequenceRecord("101R", "O", "bus", 1, "S001", 0, "stop"),
        SequenceRecord("101R", "O", "bus", 2, "S002", 1000, "stop"),
        SequenceRecord("101R", "O", "bus", 3, "S003", 2000, "stop"),
    )
    
    # Direction 2: S004 → S005 → S006 (different stops, NOT reversed)
    stops_dir2 = (
        StopRecord(stop_id="S004", name_tc="第四", name_en="Fourth", audio_tc="04-TC.ogg", audio_en="04-EN.ogg"),
        StopRecord(stop_id="S005", name_tc="第五", name_en="Fifth", audio_tc="05-TC.ogg", audio_en="05-EN.ogg"),
        StopRecord(stop_id="S006", name_tc="第六", name_en="Sixth", audio_tc="06-TC.ogg", audio_en="06-EN.ogg"),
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


def test_shared_phth_registered_once():
    """Verify shared PHTH stopreporter is registered once, not duplicated per stop."""
    stops = (
        StopRecord(stop_id="S001", name_tc="第一", name_en="First", audio_tc="01-TC.ogg", audio_en="01-EN.ogg", audio_pth="PTH1.ogg"),
        StopRecord(stop_id="S002", name_tc="第二", name_en="Second", audio_tc="02-TC.ogg", audio_en="02-EN.ogg", audio_pth="PTH2.ogg"),
        StopRecord(stop_id="S003", name_tc="第三", name_en="Third", audio_tc="03-TC.ogg", audio_en="03-EN.ogg", audio_pth="PTH3.ogg"),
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
    phth_count = infosys.busstop_list1_class._busstops.count("_PleaseHoldTheHandrail_HKBTS_KMB")
    assert phth_count == 3, f"Expected 3 PHTH references in infosystem, found {phth_count}"
