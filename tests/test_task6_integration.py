"""Task 6: End-to-end HOF generation validation tests.

Validates multi-route generation with asymmetric paired views and one-view behavior.
"""

import tempfile
from pathlib import Path

import pytest

from app.kmb_hof.generation import run_generation, run_generation_multi
from app.kmb_hof.hof_builder import build_hof_from_route
from app.kmb_hof.models import (
    FareDataset,
    FareRecord,
    GenerationOptions,
    RouteFareRecord,
    RouteSelection,
    RouteView,
    SectionBoundary,
    SequenceRecord,
    StopRecord,
    TerminusRecord,
)


@pytest.fixture
def temp_project_dir(tmp_path):
    """Create temporary project directory."""
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    return project_dir


@pytest.fixture
def temp_audio_dir(tmp_path):
    """Create temporary audio directory with test files."""
    audio_dir = tmp_path / "audio"
    audio_dir.mkdir()
    
    # Create minimal audio files (stub MP3 headers)
    for name in ["canton.mp3", "english.mp3", "mandarin.mp3"]:
        audio_file = audio_dir / name
        # Write minimal MP3 header (ID3v2 + frame header)
        audio_file.write_bytes(
            b"ID3\x04\x00\x00\x00\x00\x00\x00"  # ID3v2.4 header
            b"\xff\xfb\x90\x00"  # MPEG frame header
            + b"\x00" * 100  # Padding
        )
    
    return audio_dir


@pytest.fixture
def temp_asset_dir(tmp_path):
    """Create temporary asset directory with stub fonts/templates."""
    asset_dir = tmp_path / "assets"
    asset_dir.mkdir()
    
    # Create fonts directory with stub files
    fonts_dir = asset_dir / "fonts"
    fonts_dir.mkdir()
    (fonts_dir / "MicrosoftJhengHei-Bold.ttf").write_bytes(b"stub font")
    (fonts_dir / "NewKailun_MingLiU.ttf").write_bytes(b"stub font")
    
    return asset_dir


def test_run_generation_multi_asymmetric_paired_views(
    temp_project_dir, temp_audio_dir, temp_asset_dir
):
    """Exercise run_generation_multi() with asymmetric paired views.
    
    Assert accumulated infosystem records use each direction's stop list,
    terminal labels, IDs, and DDU counts. Paired routes should create ONE
    infosystem record with both directions populated.
    """
    # Outbound direction: 3 stops, 1 section boundary
    stops_o = (
        StopRecord(
            stop_id="S001",
            name_tc="起點",
            name_en="Origin",
            audio_tc="canton.mp3",
            audio_en="english.mp3",
            audio_pth="mandarin.mp3",
            autoskip=True,
        ),
        StopRecord(
            stop_id="S002",
            name_tc="中途",
            name_en="Midpoint",
            audio_tc="canton.mp3",
            audio_en="english.mp3",
            audio_pth="mandarin.mp3",
            autoskip=True,
        ),
        StopRecord(
            stop_id="S003",
            name_tc="終點",
            name_en="Terminal",
            audio_tc="canton.mp3",
            audio_en="english.mp3",
            audio_pth="mandarin.mp3",
            autoskip=True,
        ),
    )
    sequences_o = (
        SequenceRecord("101", "O", "1", 1, "S001", record_kind="stop"),
        SequenceRecord("101", "O", "1", 2, "S002", record_kind="stop"),
        SequenceRecord("101", "O", "1", 3, "S003", record_kind="stop"),
    )
    section_boundaries_o = (
        SectionBoundary(
            sect_id="SECT1",
            sequence=998,
            next_stop_seq=2,
            fare_amount="$5.0",
            route_id="101",
        ),
    )
    route_view_o = RouteView(
        selection=RouteSelection("101", "O", "1"),
        stops=stops_o,
        sequences=sequences_o,
        section_boundaries=section_boundaries_o,
        termini=(
            TerminusRecord(
                code="101-O",
                route="101",
                destination="Terminal",
                busfull="Bus Full",
            ),
        ),
    )
    
    # Inbound direction: 5 stops (different from outbound), 3 section boundaries
    stops_i = (
        StopRecord(
            stop_id="S010",
            name_tc="返回一",
            name_en="Return Alpha",
            audio_tc="canton.mp3",
            audio_en="english.mp3",
            audio_pth="mandarin.mp3",
            autoskip=True,
        ),
        StopRecord(
            stop_id="S011",
            name_tc="返回二",
            name_en="Return Beta",
            audio_tc="canton.mp3",
            audio_en="english.mp3",
            audio_pth="mandarin.mp3",
            autoskip=True,
        ),
        StopRecord(
            stop_id="S012",
            name_tc="返回三",
            name_en="Return Gamma",
            audio_tc="canton.mp3",
            audio_en="english.mp3",
            audio_pth="mandarin.mp3",
            autoskip=True,
        ),
        StopRecord(
            stop_id="S013",
            name_tc="返回四",
            name_en="Return Delta",
            audio_tc="canton.mp3",
            audio_en="english.mp3",
            audio_pth="mandarin.mp3",
            autoskip=True,
        ),
        StopRecord(
            stop_id="S014",
            name_tc="返回五",
            name_en="Return Epsilon",
            audio_tc="canton.mp3",
            audio_en="english.mp3",
            audio_pth="mandarin.mp3",
            autoskip=True,
        ),
    )
    sequences_i = (
        SequenceRecord("101", "I", "1", 1, "S010", record_kind="stop"),
        SequenceRecord("101", "I", "1", 2, "S011", record_kind="stop"),
        SequenceRecord("101", "I", "1", 3, "S012", record_kind="stop"),
        SequenceRecord("101", "I", "1", 4, "S013", record_kind="stop"),
        SequenceRecord("101", "I", "1", 5, "S014", record_kind="stop"),
    )
    section_boundaries_i = (
        SectionBoundary(
            sect_id="SECT2",
            sequence=998,
            next_stop_seq=2,
            fare_amount="$4.0",
            route_id="101",
        ),
        SectionBoundary(
            sect_id="SECT3",
            sequence=999,
            next_stop_seq=3,
            fare_amount="$6.0",
            route_id="101",
        ),
        SectionBoundary(
            sect_id="SECT4",
            sequence=1000,
            next_stop_seq=4,
            fare_amount="$8.0",
            route_id="101",
        ),
    )
    route_view_i = RouteView(
        selection=RouteSelection("101", "I", "1"),
        stops=stops_i,
        sequences=sequences_i,
        section_boundaries=section_boundaries_i,
        termini=(
            TerminusRecord(
                code="101-I",
                route="101",
                destination="Origin",
                busfull="Full",
            ),
        ),
    )
    
    fare_dataset = FareDataset(
        routes=(
            RouteFareRecord(
                route_id="101-O",
                company_code="KMB",
                route_name_en="101",
                full_fare="10.0",
                route_seq=1,
                section_fares=(),
            ),
            RouteFareRecord(
                route_id="101-I",
                company_code="KMB",
                route_name_en="101",
                full_fare="10.0",
                route_seq=1,
                section_fares=(),
            ),
        ),
        source_url="https://example.com/fares.json",
        source_sha256="abc123",
        cache_status="fresh",
    )
    
    options = GenerationOptions(
        display_system="Hanover",
        families=frozenset({"hof"}),
        audio_root=temp_audio_dir,
        asset_root=temp_asset_dir,
        project_root=temp_project_dir,
        reviewed_hof_values={},
    )
    
    workbook_metadata = {
        "source_id": "test_workbook",
        "sha256": "def456",
        "cache_status": "fresh",
    }
    
    report = run_generation_multi(
        route_views=(route_view_o, route_view_i),
        fare_dataset=fare_dataset,
        options=options,
        workbook_metadata=workbook_metadata,
    )
    
    # Check single project-level HOF item
    hof_items = [item for item in report.items if item.family == "hof"]
    assert len(hof_items) == 1
    assert hof_items[0].item_key == "project"
    assert hof_items[0].status in ("complete", "partial"), f"HOF generation failed: {hof_items[0].warnings}"
    
    # Load and inspect accumulated HOF
    hof_db_path = temp_project_dir / "hof" / "project_hof.db"
    assert hof_db_path.exists(), "HOF DB file should exist"
    
    # Parse HOF using HOF library
    from HOF import HOF_Hanover
    
    hof = HOF_Hanover()
    hof.load_from_db(str(hof_db_path))
    
    # Check that HOF has ONE infosystem record (for paired route 101)
    assert len(hof.infosystem) == 1, "Paired routes should create ONE infosystem record"
    info = hof.infosystem[0]
    
    # Check outbound list (list1) has 3 stops from O direction
    list1_names = info.busstop_list1_class._busstops
    list1_ids = info.busstop_list1_class.bustops_withid
    
    # Filter out synthetic records (welcome/thank-you) and PHTH, preserving order
    regular_stops_o_indices = [
        i for i, name in enumerate(list1_names)
        if not name.startswith('~') and not name.startswith('#')
        and "PleaseHoldTheHandrail" not in name
    ]
    regular_stops_o_names = [list1_names[i] for i in regular_stops_o_indices]
    regular_stops_o_ids = [list1_ids[i] for i in regular_stops_o_indices]
    
    # Assert exact order: _Origin, Origin, _Midpoint, Midpoint, _Terminal, Terminal
    assert len(regular_stops_o_names) == 6, f"Expected 6 O-direction stops, got {len(regular_stops_o_names)}"
    expected_o_order = [
        "_Origin", "Origin",
        "_Midpoint", "Midpoint",
        "_Terminal", "Terminal"
    ]
    for i, (expected_name, actual_name) in enumerate(zip(expected_o_order, regular_stops_o_names)):
        assert actual_name == expected_name, \
            f"O-direction position {i}: expected '{expected_name}', got '{actual_name}'"
    assert regular_stops_o_names == expected_o_order, \
        f"O-direction stop order incorrect: {regular_stops_o_names}"
    
    # Check inbound list (list2) has 5 stops from I direction
    list2_names = info.busstop_list2_class._busstops
    list2_ids = info.busstop_list2_class.bustops_withid
    
    # Filter out synthetic records (welcome/thank-you) and PHTH, preserving order
    regular_stops_i_indices = [
        i for i, name in enumerate(list2_names)
        if not name.startswith('~') and not name.startswith('#')
        and "PleaseHoldTheHandrail" not in name
    ]
    regular_stops_i_names = [list2_names[i] for i in regular_stops_i_indices]
    regular_stops_i_ids = [list2_ids[i] for i in regular_stops_i_indices]
    
    # Assert exact order: _Return Alpha, Return Alpha, ..., _Return Epsilon, Return Epsilon
    assert len(regular_stops_i_names) == 10, f"Expected 10 I-direction stops, got {len(regular_stops_i_names)}"
    expected_i_order = [
        "_Return Alpha", "Return Alpha",
        "_Return Beta", "Return Beta",
        "_Return Gamma", "Return Gamma",
        "_Return Delta", "Return Delta",
        "_Return Epsilon", "Return Epsilon"
    ]
    for i, (expected_name, actual_name) in enumerate(zip(expected_i_order, regular_stops_i_names)):
        assert actual_name == expected_name, \
            f"I-direction position {i}: expected '{expected_name}', got '{actual_name}'"
    assert regular_stops_i_names == expected_i_order, \
        f"I-direction stop order incorrect: {regular_stops_i_names}"
    
    # Check that list IDs are parallel to names
    assert len(list1_ids) == len(list1_names), "List1 IDs must be parallel to names"
    assert len(list2_ids) == len(list2_names), "List2 IDs must be parallel to names"
    
    # Verify IDs resolve to stopreporter records (all entries)
    name_to_id = {stop.name: stop.busstopID for stop in hof.stopreporter}
    for name, expected_id in zip(list1_names, list1_ids):
        assert name in name_to_id, f"Name {name} not found in stopreporter"
        assert expected_id == name_to_id[name], f"ID mismatch for {name}"
    for name, expected_id in zip(list2_names, list2_ids):
        assert name in name_to_id, f"Name {name} not found in stopreporter"
        assert expected_id == name_to_id[name], f"ID mismatch for {name}"
    
    # Verify ID alignment at exact positions for regular stops
    # Each regular stop name must have a matching ID at the same position
    for i, (name, stop_id) in enumerate(zip(regular_stops_o_names, regular_stops_o_ids)):
        expected_id = name_to_id[name]
        assert stop_id == expected_id, \
            f"O-direction position {i}: ID mismatch for '{name}' - expected {expected_id}, got {stop_id}"

    for i, (name, stop_id) in enumerate(zip(regular_stops_i_names, regular_stops_i_ids)):
        expected_id = name_to_id[name]
        assert stop_id == expected_id, \
            f"I-direction position {i}: ID mismatch for '{name}' - expected {expected_id}, got {stop_id}"
    
    # Check direction labels from terminal stops
    assert len(hof.ddu) >= 1
    # Find the DDU record for route 101
    ddu = [d for d in hof.ddu if d.RTNO == "101"][0]
    assert ddu.Outbound_dir == "Terminal", "O direction label should be from last O stop"
    assert ddu.Inbound_dir == "Return Epsilon", "I direction label should be from last I stop"
    
    # Check DDU section counts match each direction independently
    assert ddu.sectiontimes_Y == 1, "O direction has 1 section boundary"
    assert ddu.sectiontimes_Z == 3, "I direction has 3 section boundaries"


def test_run_generation_multi_independent_and_paired_routes(
    temp_project_dir, temp_audio_dir, temp_asset_dir
):
    """Test that independent routes and paired routes coexist correctly.
    
    Route 101 O+I should pair, route 202 Y should be independent.
    """
    # Route 101 O
    route_101_o = RouteView(
        selection=RouteSelection("101", "O", "1"),
        stops=(StopRecord(stop_id="S001", name_en="A", audio_tc="canton.mp3", audio_en="english.mp3", audio_pth="mandarin.mp3"),),
        sequences=(SequenceRecord("101", "O", "1", 1, "S001", record_kind="stop"),),
        section_boundaries=(SectionBoundary("SECT1", 998, 2, "$5.0", "101"),),
        termini=(TerminusRecord("101-O", "101", "A"),),
    )
    
    # Route 101 I (pairs with O)
    route_101_i = RouteView(
        selection=RouteSelection("101", "I", "1"),
        stops=(
            StopRecord(stop_id="S010", name_en="B", audio_tc="canton.mp3", audio_en="english.mp3", audio_pth="mandarin.mp3"),
            StopRecord(stop_id="S011", name_en="C", audio_tc="canton.mp3", audio_en="english.mp3", audio_pth="mandarin.mp3"),
        ),
        sequences=(
            SequenceRecord("101", "I", "1", 1, "S010", record_kind="stop"),
            SequenceRecord("101", "I", "1", 2, "S011", record_kind="stop"),
        ),
        section_boundaries=(
            SectionBoundary("SECT2", 998, 2, "$4.0", "101"),
            SectionBoundary("SECT3", 999, 3, "$6.0", "101"),
        ),
        termini=(TerminusRecord("101-I", "101", "C"),),
    )
    
    # Route 202 Y (independent, no pair)
    route_202_y = RouteView(
        selection=RouteSelection("202", "Y", "bus"),
        stops=(StopRecord(stop_id="S020", name_en="D", audio_tc="canton.mp3", audio_en="english.mp3", audio_pth="mandarin.mp3"),),
        sequences=(SequenceRecord("202", "Y", "bus", 1, "S020", record_kind="stop"),),
        section_boundaries=(SectionBoundary("SECT4", 998, 2, "$7.0", "202"),),
        termini=(TerminusRecord("202-Y", "202", "D"),),
    )
    
    fare_dataset = FareDataset(routes=(), source_url="https://example.com", source_sha256="abc", cache_status="fresh")
    
    options = GenerationOptions(
        display_system="Hanover",
        families=frozenset({"hof"}),
        audio_root=temp_audio_dir,
        asset_root=temp_asset_dir,
        project_root=temp_project_dir,
        reviewed_hof_values={},
    )
    
    workbook_metadata = {"source_id": "test", "sha256": "def", "cache_status": "fresh"}
    
    report = run_generation_multi(
        route_views=(route_101_o, route_101_i, route_202_y),
        fare_dataset=fare_dataset,
        options=options,
        workbook_metadata=workbook_metadata,
    )
    
    # Load HOF
    hof_db_path = temp_project_dir / "hof" / "project_hof.db"
    assert hof_db_path.exists()
    
    from HOF import HOF_Hanover
    hof = HOF_Hanover()
    hof.load_from_db(str(hof_db_path))
    
    # Should have 2 infosystem records: one for paired 101, one for independent 202
    assert len(hof.infosystem) == 2, "Should have 2 infosystem records (1 paired + 1 independent)"
    
    # Should have 2 DDU records
    assert len(hof.ddu) == 2
    
    # Check 101 (paired)
    ddu_101 = [d for d in hof.ddu if d.RTNO == "101"][0]
    assert ddu_101.sectiontimes_Y == 1, "101 O has 1 section"
    assert ddu_101.sectiontimes_Z == 2, "101 I has 2 sections"
    assert ddu_101.Inbound_dir != "(unresolved)", "101 I direction should be resolved"
    
    # Check 202 (independent)
    ddu_202 = [d for d in hof.ddu if d.RTNO == "202"][0]
    assert ddu_202.sectiontimes_Y == 1, "202 Y has 1 section"
    assert ddu_202.sectiontimes_Z == -1, "202 has no opposite direction"
    assert ddu_202.Inbound_dir == "(unresolved)", "202 opposite should be unresolved"


def test_run_generation_one_view_missing_direction_unresolved(
    temp_project_dir, temp_audio_dir, temp_asset_dir
):
    """Assert one-view run_generation() completes with missing-direction diagnostics.
    
    No fabricated reverse list should be created. Report should include unresolved field warning.
    """
    stops = (
        StopRecord(
            stop_id="S001",
            name_tc="第一",
            name_en="First",
            audio_tc="canton.mp3",
            audio_en="english.mp3",
            audio_pth="mandarin.mp3",
            autoskip=True,
        ),
        StopRecord(
            stop_id="S002",
            name_tc="第二",
            name_en="Second",
            audio_tc="canton.mp3",
            audio_en="english.mp3",
            audio_pth="mandarin.mp3",
            autoskip=True,
        ),
        StopRecord(
            stop_id="S003",
            name_tc="第三",
            name_en="Third",
            audio_tc="canton.mp3",
            audio_en="english.mp3",
            audio_pth="mandarin.mp3",
            autoskip=True,
        ),
    )
    sequences = (
        SequenceRecord("202", "Y", "bus", 1, "S001", record_kind="stop"),
        SequenceRecord("202", "Y", "bus", 2, "S002", record_kind="stop"),
        SequenceRecord("202", "Y", "bus", 3, "S003", record_kind="stop"),
    )
    section_boundaries = (
        SectionBoundary(
            sect_id="SECT1",
            sequence=998,
            next_stop_seq=2,
            fare_amount="$5.0",
            route_id="202",
        ),
        SectionBoundary(
            sect_id="SECT2",
            sequence=999,
            next_stop_seq=3,
            fare_amount="$7.0",
            route_id="202",
        ),
    )
    route_view = RouteView(
        selection=RouteSelection("202", "Y", "bus"),
        stops=stops,
        sequences=sequences,
        section_boundaries=section_boundaries,
        termini=(
            TerminusRecord(
                code="202-Y",
                route="202",
                destination="Third Terminal",
                busfull="Bus Full",
            ),
            TerminusRecord(
                code="202-Z",
                route="202",
                destination="First Terminal",
                busfull="Full",
            ),
        ),
    )
    
    fare_dataset = FareDataset(
        routes=(
            RouteFareRecord(
                route_id="202-Y",
                company_code="KMB",
                route_name_en="202",
                full_fare="8.0",
                route_seq=1,
                section_fares=(),
            ),
        ),
        source_url="https://example.com/fares.json",
        source_sha256="abc123",
        cache_status="fresh",
    )
    
    options = GenerationOptions(
        display_system="Hanover",
        families=frozenset({"hof"}),
        audio_root=temp_audio_dir,
        asset_root=temp_asset_dir,
        project_root=temp_project_dir,
        reviewed_hof_values={},
    )
    
    workbook_metadata = {
        "source_id": "test_workbook",
        "sha256": "def456",
        "cache_status": "fresh",
    }
    
    report = run_generation(
        route_view=route_view,
        fare_dataset=fare_dataset,
        options=options,
        workbook_metadata=workbook_metadata,
    )
    
    # Check HOF item exists
    hof_items = [item for item in report.items if item.family == "hof"]
    assert len(hof_items) == 1
    assert hof_items[0].status in ("complete", "partial")
    
    # Check that warnings include opposite_direction unresolved field
    warnings_text = " ".join(str(w) for w in hof_items[0].warnings)
    assert "opposite_direction" in warnings_text or "Unresolved HOF field: opposite_direction" in warnings_text, \
        f"Warnings should mention opposite_direction unresolved: {hof_items[0].warnings}"
    
    # Load and inspect HOF
    hof_db_path = temp_project_dir / "hof" / "202_Y_bus_hof.db"
    assert hof_db_path.exists()
    
    from HOF import HOF_Hanover
    
    hof = HOF_Hanover()
    hof.load_from_db(str(hof_db_path))
    
    # Check infosystem
    assert len(hof.infosystem) == 1
    info = hof.infosystem[0]
    
    # Check Y direction list has stops
    list1_names = info.busstop_list1_class._busstops
    regular_stops_y = [
        name for name in list1_names 
        if not name.startswith('~') and not name.startswith('#') 
        and "PleaseHoldTheHandrail" not in name
    ]
    assert len(regular_stops_y) == 6  # 3 stops × 2 variants
    assert "_First" in regular_stops_y
    assert "First" in regular_stops_y
    assert "_Third" in regular_stops_y
    assert "Third" in regular_stops_y
    
    # Check Z direction list is empty or contains only empty string (no real stops fabricated)
    list2_names = info.busstop_list2_class._busstops
    non_empty_list2 = [name for name in list2_names if name]
    assert len(non_empty_list2) == 0, "Z direction list should not fabricate real stops without opposite_view"
    
    # Check DDU
    assert len(hof.ddu) >= 1
    ddu = [d for d in hof.ddu if d.RTNO == "202"][0]
    
    # Y direction should have terminal label
    assert ddu.Outbound_dir == "Third"
    
    # Z direction should be marked unresolved
    assert ddu.Inbound_dir == "(unresolved)"
    
    # Y direction section count should be correct
    assert ddu.sectiontimes_Y == 2
    
    # Z direction section count should be -1 (unresolved placeholder)
    assert ddu.sectiontimes_Z == -1


@pytest.mark.parametrize("autoskip", [False, True], ids=["default-unmarked", "autoskip"])
def test_run_generation_multi_assets_are_unique_with_seed_and_end_pages(
    temp_project_dir, temp_audio_dir, temp_asset_dir, monkeypatch, autoskip
):
    from types import SimpleNamespace

    from PIL import Image

    from app.kmb_hof import generation
    from app.kmb_hof.textures.common import check_template_assets
    from app.kmb_hof.textures.dpip_basic import dpip_8word_pages
    from app.kmb_hof.textures.led import led_pages

    fixtures = Path(__file__).parent / "fixtures" / "test_assets"
    templates = check_template_assets(fixtures)
    monkeypatch.setattr(generation, "check_font_assets", lambda _: SimpleNamespace())
    monkeypatch.setattr(generation, "check_template_assets", lambda _: templates)

    def write(path, size=(2598, 1088)):
        path.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", size, "white").save(path)
        return path

    def item(path):
        return generation.DPIPItemResult(output_path=write(path), status="complete")

    def pages(base, count):
        return [base if n == 1 else base.with_name(f"{base.stem}_{n}{base.suffix}") for n in range(1, count + 1)]

    monkeypatch.setattr(
        generation, "generate_dpip_8word_item",
        lambda **kw: [item(p) for p in pages(kw["target_path"], len(dpip_8word_pages(kw["stop_name"], kw["chi_text"])))],
    )
    monkeypatch.setattr(
        generation, "generate_dpip_3stop_item",
        lambda **kw: item(kw["target_dir"] / f"{kw['page_index']:02d}.png"),
    )
    monkeypatch.setattr(generation, "generate_dpip_5stop_item", lambda **kw: item(kw["target_path"]))
    monkeypatch.setattr(
        generation, "generate_dpip_long_route",
        lambda **kw: generation.DPIPLongItemResult(output_path=write(kw["target_path"]), status="complete"),
    )
    for name in ("color", "dot", "stop_list"):
        monkeypatch.setattr(
            generation, f"generate_dpip_long_{name}",
            lambda output_dir, output_stem, **kw: [
                generation.DPIPLongItemResult(output_path=write(output_dir / f"{output_stem}.png"), status="complete")
            ],
        )
    def fake_audio(**kw):
        kw["target_path"].parent.mkdir(parents=True, exist_ok=True)
        kw["target_path"].write_bytes(b"wav")
        return SimpleNamespace(status="complete", output_path=kw["target_path"], warnings=())

    monkeypatch.setattr(generation, "assemble_audio", fake_audio)
    for name in ("led8", "led6"):
        monkeypatch.setattr(
            generation, f"generate_{name}_item",
            lambda target_path, stop_name, chi_text, name=name, **kw: [
                SimpleNamespace(output_path=write(p, (8, 8)), status="complete", warnings=())
                for p, text in zip(pages(target_path, 3), led_pages(stop_name, chi_text, name == "led6"))
                if text.strip() or p == target_path
            ],
        )

    def view():
        return RouteView(
            selection=RouteSelection("101", "O", "1"),
            stops=(
                StopRecord("S001", name_tc="甲>乙", name_en="Origin|Gate", audio_tc="canton.mp3", audio_en="english.mp3", audio_pth="mandarin.mp3", autoskip=autoskip),
                StopRecord("S002", name_tc="終", name_en="Tai Po Centre", audio_tc="canton.mp3", audio_en="english.mp3", audio_pth="mandarin.mp3", autoskip=autoskip),
            ),
            sequences=(
                SequenceRecord("101", "O", "1", 0, "S001101W", record_kind="announcement"),
                SequenceRecord("101", "O", "1", 1, "S001", record_kind="stop"),
                SequenceRecord("101", "O", "1", 2, "S002", record_kind="stop"),
                SequenceRecord("101", "O", "1", 3, "S002101G", record_kind="announcement"),
            ),
            termini=(),
        )

    trip_key = "101_TPC"
    options = GenerationOptions(
        display_system="Hanover",
        families=frozenset({
            "audio", "led8", "led6", "dpip_8word", "dpip_3stop", "dpip_5stop",
            "dpip_long_route", "dpip_long_color", "dpip_long_dot", "dpip_long_stop_list",
        }),
        audio_root=temp_audio_dir,
        asset_root=temp_asset_dir,
        project_root=temp_project_dir,
        reviewed_hof_values={},
    )
    fare_dataset = FareDataset(routes=(), source_url="https://example.com", source_sha256="abc", cache_status="fresh")
    report = run_generation_multi(
        route_views=(view(),),
        fare_dataset=fare_dataset,
        options=options,
        workbook_metadata={"source_id": "test", "sha256": "def", "cache_status": "fresh"},
    )

    paths = [p for item_ in report.items for p in item_.output_paths]
    assert len(paths) == len(set(paths))
    assert all(p.exists() for p in paths)
    assert not any(item_.status == "failed" for item_ in report.items), [
        (i.family, i.warnings) for i in report.items if i.status == "failed"
    ]

    dpip = temp_project_dir / "GX7767Electronics" / "GX7767_GPSHoilun" / "DPIP_data_Microsoft_JhengHei"
    names3 = sorted(p.name for p in (dpip / "3_stop_mon" / trip_key).iterdir())
    assert names3 == ["00.png", "01.png", "02.png", "03.png", "04.png", "05.png"]
    names5 = sorted(p.name for p in (dpip / "LONG_5_stop" / trip_key).iterdir())
    assert names5 == ["00.png", "02.png", "03.png", "04.png", "05.png", "06.png", "07.png"]
    for family in ("LONG_route", "LONG_base_color", "LONG_dot", "LONG_stop_list"):
        assert (dpip / family / f"{trip_key}.png").exists()
    sound = temp_project_dir / "GX7767Electronics" / "GX7767_GPSHoilun" / "Sound"
    stems = {p.stem for p in sound.iterdir()}
    # Spec 3.3: stem == HOF name; Origin has one ">" in name_tc -> pagecode "!"
    # Spec 4: the default (unmarked) run writes one file per stop and no "_" twins.
    plain = {"!Origin Gate", "Tai Po Centre"}
    assert stems == plain | ({"_" + n for n in plain} if autoskip else set())
    hof_names = {s.name for s in build_hof_from_route(view()).hof.stopreporter}
    assert stems <= hof_names


def test_run_generation_multi_reports_shared_trip_key(
    temp_project_dir, temp_audio_dir, temp_asset_dir, monkeypatch
):
    from types import SimpleNamespace

    from app.kmb_hof import generation

    monkeypatch.setattr(generation, "check_font_assets", lambda _: SimpleNamespace())
    monkeypatch.setattr(generation, "check_template_assets", lambda _: SimpleNamespace())
    monkeypatch.setattr(
        generation, "generate_dpip_long_route",
        lambda **kw: generation.DPIPLongItemResult(output_path=kw["target_path"], status="complete"),
    )

    def view(route_type):
        return RouteView(
            selection=RouteSelection("101", "O", route_type),
            stops=(StopRecord("S001", name_en="A"),),
            sequences=(SequenceRecord("101", "O", route_type, 1, "S001", record_kind="stop"),),
            termini=(TerminusRecord("101-O", "101", "A"),),
        )

    options = GenerationOptions(
        display_system="Hanover",
        families=frozenset({"dpip_long_route"}),
        audio_root=temp_audio_dir,
        asset_root=temp_asset_dir,
        project_root=temp_project_dir,
        reviewed_hof_values={},
    )
    report = run_generation_multi(
        route_views=(view("1"), view("2")),
        fare_dataset=FareDataset(routes=(), source_url="https://example.com", source_sha256="abc", cache_status="fresh"),
        options=options,
        workbook_metadata={"source_id": "test", "sha256": "def", "cache_status": "fresh"},
    )
    conflicts = [i for i in report.items if i.family == "dpip_trip_key"]
    assert [(i.status, i.item_key) for i in conflicts] == [("failed", "101_O_2")]
    assert [i.item_key for i in report.items if i.family == "dpip_long_route"] == ["101"]


def _paired_fare_scenario(outbound_price):
    """Paired 101: outbound has priced sections, inbound has no fare records."""
    def stop(stop_id, name):
        return StopRecord(stop_id, name_tc=name, name_en=name, audio_tc="canton.mp3", audio_en="english.mp3", audio_pth="mandarin.mp3", autoskip=True)

    view_o = RouteView(
        selection=RouteSelection("101", "O", "1"),
        stops=(stop("S001", "Alpha"), stop("S002", "Bravo"), stop("S003", "Gamma")),
        sequences=tuple(SequenceRecord("101", "O", "1", n, f"S00{n}", record_kind="stop") for n in (1, 2, 3)),
        termini=(TerminusRecord("101-O", "101", "Gamma"),),
    )
    view_i = RouteView(
        selection=RouteSelection("101", "I", "1"),
        stops=(stop("S010", "Delta"), stop("S011", "Epsilon")),
        sequences=tuple(SequenceRecord("101", "I", "1", n, f"S01{n - 1}", record_kind="stop") for n in (1, 2)),
        termini=(TerminusRecord("101-I", "101", "Epsilon"),),
    )
    fares = FareDataset(
        routes=(
            RouteFareRecord(
                route_id="101-O", company_code="KMB", route_name_en="101", full_fare="12.0", route_seq=1,
                section_fares=(
                    FareRecord("101-O", 1, 1, 1, 3, outbound_price),
                    FareRecord("101-O", 1, 1, 2, 3, "5.4"),
                ),
            ),
            RouteFareRecord(route_id="101-X", company_code="KMB", route_name_en="X", full_fare="3.0", route_seq=1),
        ),
        source_url="https://example.com/fares.json",
        source_sha256="abc123",
        cache_status="fresh",
    )
    return view_o, view_i, fares


def test_paired_route_end_to_end_directional_fares_ids_and_manifest(
    temp_project_dir, temp_audio_dir, temp_asset_dir, tmp_path, monkeypatch
):
    """Locks in already-correct behavior from Tasks 1-8 across one paired run.

    Covers HOF reload from DB/v1/v2, ID resolution, directional fares with the
    -1.0 sentinel, Sound asset stems resolving to HOF records, and manifest
    hashes/route attribution/freshness across two runs.
    """
    import hashlib
    import json

    from HOF import HOF_Hanover

    monkeypatch.chdir(tmp_path)  # HOF.load_from_hof writes *_log.txt into the cwd
    view_o, view_i, fares = _paired_fare_scenario("8.2")
    options = GenerationOptions(
        display_system="Hanover",
        families=frozenset({"hof", "audio"}),
        audio_root=temp_audio_dir,
        asset_root=temp_asset_dir,
        project_root=temp_project_dir,
        reviewed_hof_values={},
    )
    metadata = {"source_id": "wb", "sha256": "def", "cache_status": "fresh"}

    def run(views, fare_dataset):
        return run_generation_multi(
            route_views=views, fare_dataset=fare_dataset, options=options, workbook_metadata=metadata
        )

    report = run((view_o, view_i), fares)
    hof_dir = temp_project_dir / "hof"

    # Serialization/reload: DB, v1 and v2 all load with the same records.
    db = HOF_Hanover()
    db.load_from_db(str(hof_dir / "project_hof.db"))
    # Stop names are 5+ characters on purpose: the v1 loader (HOF.py:1304) drops
    # records with short names and non-numeric time tokens, which is out of scope here.
    for suffix in ("v1", "v2"):
        reloaded = HOF_Hanover()
        reloaded.load_from_hof(str(hof_dir / f"project_hof_{suffix}.hof"))
        assert {s.name for s in reloaded.stopreporter} == {s.name for s in db.stopreporter}
        assert [d.RTNO for d in reloaded.ddu] == ["101"]
        # The DB keeps only the display string for unknown fares, so the exact
        # (outbound, inbound) values, including the -1.0 sentinel, are checked on the text formats.
        raw = {s.name: (s._raw_Outbound_sectionfare, s._raw_Inbound_sectionfare) for s in reloaded.stopreporter}
        assert raw["Alpha"] == (8.2, -1.0), suffix
        assert raw["_Alpha"] == (-1.0, -1.0), suffix
        assert raw["Bravo"] == (5.4, -1.0), suffix
        assert raw["_Bravo"] == (-1.0, -1.0), suffix
        assert raw["Gamma"] == (-1.0, -1.0), suffix
        for name in ("Delta", "_Delta", "Epsilon", "_Epsilon"):
            assert raw[name] == (-1.0, -1.0), (suffix, name)
        # DDU price loaders clamp -1.0 to 0.0 (fallback 0.0), so only the known price is compared here.
        assert reloaded.ddu[0].Outbound_price == 12.0, suffix

    # IDs: unique, parallel to names, and resolvable per direction.
    ids = [s.busstopID for s in db.stopreporter]
    assert len(ids) == len(set(ids))
    assert len(db.infosystem) == 1
    info = db.infosystem[0]
    by_id = {s.busstopID: s.name for s in db.stopreporter}
    for lst in (info.busstop_list1_class, info.busstop_list2_class):
        assert len(lst._busstops) == len(lst.bustops_withid)
        assert [by_id[i] for i in lst.bustops_withid] == list(lst._busstops)
    assert "Alpha" in info.busstop_list1_class._busstops and "Alpha" not in info.busstop_list2_class._busstops
    assert "Delta" in info.busstop_list2_class._busstops and "Delta" not in info.busstop_list1_class._busstops

    # Fares: outbound priced from its own direction; inbound never borrows or reverses it.
    stops = {s.name: s for s in db.stopreporter}
    assert stops["Alpha"].Outbound_sectionfare == 8.2
    assert stops["Bravo"].Outbound_sectionfare == 5.4
    for name in ("Delta", "_Delta", "Epsilon"):
        assert not isinstance(stops[name].Inbound_sectionfare, float), name
        assert not isinstance(stops[name].Outbound_sectionfare, float), name
    assert not isinstance(stops["Alpha"].Inbound_sectionfare, float)
    ddu = db.ddu[0]
    assert (ddu.Outbound_price, ddu.Inbound_price) == (12.0, -1.0)
    assert (ddu.Outbound_dir, ddu.Inbound_dir) == ("Gamma", "Epsilon")
    assert (ddu.sectiontimes_Y, ddu.sectiontimes_Z) == (0, 0)
    hof_item = next(i for i in report.items if i.family == "hof")
    assert hof_item.status == "partial"
    assert any("full_fare" in w for w in hof_item.warnings)

    # Assets: every generated Sound stem is a HOF record name.
    sound = temp_project_dir / "GX7767Electronics" / "GX7767_GPSHoilun" / "Sound"
    stems = {p.stem for p in sound.iterdir()}
    assert stems == {f"{p}{n}" for p in ("", "_") for n in ("Alpha", "Bravo", "Gamma", "Delta", "Epsilon")}
    assert stems <= set(stops)

    # Manifest: hashes match published bytes; asset rows carry their view's route/bound/type.
    manifest_path = temp_project_dir / "manifest.json"

    def rows():
        return json.loads(manifest_path.read_text(encoding="utf-8"))["output_items"]

    def hashes():
        return {rel: h for row in rows() for rel, h in row["output_hashes"].items()}

    first = hashes()
    sound_rel = {f"GX7767Electronics/GX7767_GPSHoilun/Sound/{p.name}" for p in sound.iterdir()}
    assert set(first) == sound_rel | {f"hof/project_hof{s}" for s in ("_v1.hof", "_v2.hof", ".db")}
    for rel, digest in first.items():
        assert hashlib.sha256((temp_project_dir / rel).read_bytes()).hexdigest() == digest
    audio_rows = [r for r in rows() if r["family"] == "audio"]
    assert {(r["item_key"].split(":")[1].lstrip("_"), r["bound"]) for r in audio_rows} == (
        {(n, "O") for n in ("Alpha", "Bravo", "Gamma")} | {(n, "I") for n in ("Delta", "Epsilon")}
    )
    assert {(r["route"], r["route_type"]) for r in audio_rows} == {("101", "1")}

    # Re-run with a changed fare: published files and manifest hashes both refresh.
    _, _, changed = _paired_fare_scenario("9.9")
    run((view_o, view_i), changed)
    second = hashes()
    for suffix in ("_v1.hof", "_v2.hof", ".db"):
        assert second[f"hof/project_hof{suffix}"] != first[f"hof/project_hof{suffix}"], suffix
    for rel, digest in second.items():
        assert hashlib.sha256((temp_project_dir / rel).read_bytes()).hexdigest() == digest
    fresh = HOF_Hanover()
    fresh.load_from_db(str(hof_dir / "project_hof.db"))
    assert {s.name: s for s in fresh.stopreporter}["Alpha"].Outbound_sectionfare == 9.9
