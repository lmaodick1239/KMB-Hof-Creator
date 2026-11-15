"""Tests for HOF export through HOF.py public APIs."""

import sqlite3
import tempfile
from pathlib import Path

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


@pytest.mark.parametrize("export_method", ["export_hof", "export_hof_v2"])
@pytest.mark.parametrize(
    "stops, append_blank, expected_payload",
    [
        ([], False, ["249X"]),
        ([], True, ["249X", "blank"]),
        (
            ["~249X_POH", "STOP", "#249X_POH"],
            True,
            ["249X", "~249X_POH", "STOP", "#249X_POH", "blank"],
        ),
    ],
)
def test_infosystem_export_counts_current_entries_and_rtid(
    tmp_path, export_method, stops, append_blank, expected_payload
):
    hof = HOF_Hanover(name="Count regression")
    info = HOF_Hanover.Infosystem(
        route="249X", bustoplist1=list(stops), bustoplist2=[]
    )
    hof.infosystem.append(info)
    if append_blank:
        info.busstop_list1_class.db_export.append("blank")

    output_path = tmp_path / "counts.hof"
    getattr(hof, export_method)(str(output_path))
    output = output_path.read_text(encoding="utf-8")
    lines = output.splitlines()
    start = lines.index("[infosystem_busstop_list]")
    count = int(lines[start + 1])
    assert lines[start + 2:start + 2 + count] == expected_payload
    assert lines[start + 2 + count] == ""
    assert output.endswith(".............................................\n")

    reloaded = HOF_Hanover()
    reloaded.load_from_hof(str(output_path))
    assert reloaded.infosystem[0].busstop_list1_class.db_export == expected_payload[1:]
    assert reloaded.infosystem[0].busstop_list2_class.db_export == []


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
            audio_pth="",
            autoskip=True,
        ),
        StopRecord(
            stop_id="S003",
            name_tc="灣仔",
            name_en="Wan Chai @ Test",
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

    termini = (
        TerminusRecord(
            code="101R-Y",
            route="101R",
            destination="Wan Chai",
            busfull="Bus Full",
            flip_pages=(),
            welcome_display="Welcome to Test Route",
            thank_you_display="Thank You for Riding"
        ),
    )

    return RouteView(
        selection=RouteSelection("101R", "Y", "bus"),
        stops=stops,
        sequences=sequences,
        termini=termini
    )


@pytest.fixture
def sample_fare_dataset() -> FareDataset:
    """Create sample fare dataset."""
    section1 = FareRecord("101R", 1, 1, 1, 3, "8.2")
    section2 = FareRecord("101R", 1, 1, 2, 3, "5.4")

    route_fare = RouteFareRecord(
        route_id="101R",
        company_code="KMB",
        full_fare="12.0",
        section_fares=(section1, section2)
    )

    return FareDataset(routes=(route_fare,))


def test_workbook_name_en_preserves_at_symbol(sample_route_view, sample_fare_dataset):
    """Workbook name_en with @ is kept in EngDisplay and folded to a single space in the HOF name (spec 3.1)."""
    result = build_hof_from_route(
        route_view=sample_route_view,
        termini=sample_route_view.termini,
        fare_dataset=sample_fare_dataset,
        display_system="Hanover"
    )

    # Spec 3.1/3.2: name has the marker folded to a single space; EngDisplay keeps the source @
    wan_chai_stop = [s for s in result.hof.stopreporter if "Wan Chai" in s.name and not s.name.startswith("_")]
    assert len(wan_chai_stop) == 1, f"Expected one stop, found {len(wan_chai_stop)}"
    wan_chai_stop = wan_chai_stop[0]

    assert wan_chai_stop.name == "Wan Chai Test", f"Expected 'Wan Chai Test', got '{wan_chai_stop.name}'"
    assert "@" not in wan_chai_stop.name
    assert wan_chai_stop.EngDisplay == "Wan Chai @ Test"


def test_synthetic_terminus_names_use_tilde_and_hash():
    """Test that synthetic terminus names use ~route_terminus-code and #route_terminus-code."""
    # Create route with terminus that has empty displays
    stops = (StopRecord(stop_id="S001", name_en="Test Stop", autoskip=True),)
    sequences = (SequenceRecord("999", "Y", "bus", 1, "S001", record_kind="stop"),)
    termini = (
        TerminusRecord(
            code="999-Y",
            route="999",
            destination="Test Dest",
            busfull="",
            flip_pages=(),
            welcome_display="",  # Empty means synthetic
            thank_you_display=""
        ),
    )

    route_view = RouteView(
        selection=RouteSelection("999", "Y", "bus"),
        stops=stops,
        sequences=sequences,
        termini=termini
    )

    result = build_hof_from_route(
        route_view=route_view,
        termini=termini,
        display_system="Hanover"
    )

    # Should have 4 stopreporter records: autoskip + ordinary + welcome + thank-you
    assert len(result.hof.stopreporter) == 4

    # Find welcome and thank-you records
    welcome_rec = [s for s in result.hof.stopreporter if s.name.startswith("~")][0]
    thankyou_rec = [s for s in result.hof.stopreporter if s.name.startswith("#")][0]

    # Verify synthetic names follow pattern ~<route>_<terminus-code> and #<route>_<terminus-code>
    assert welcome_rec.name == "~999_Y"
    assert thankyou_rec.name == "#999_Y"

    # When workbook display is empty, synthetic name is used as EngDisplay fallback
    assert welcome_rec.EngDisplay == "~999_Y"
    assert thankyou_rec.EngDisplay == "#999_Y"

    # Should have unresolved warnings for missing displays
    welcome_unresolved = [u for u in result.unresolved if u.field_name == "welcome_display"]
    thankyou_unresolved = [u for u in result.unresolved if u.field_name == "thank_you_display"]
    assert len(welcome_unresolved) == 1
    assert len(thankyou_unresolved) == 1


def test_each_queued_route_gets_ddu_and_infosystem_records(sample_route_view, sample_fare_dataset):
    """Test that each route gets DDU and infosystem records."""
    result = build_hof_from_route(
        route_view=sample_route_view,
        termini=sample_route_view.termini,
        fare_dataset=sample_fare_dataset,
        display_system="Hanover"
    )

    # Should have exactly one DDU record for the route
    assert len(result.hof.ddu) == 1
    assert result.hof.ddu[0].RTNO == "101R"

    # Should have exactly one infosystem record for the route
    assert len(result.hof.infosystem) == 1
    assert result.hof.infosystem[0].route == "101R"


def test_exact_section_prices_populate_stop_reporters(sample_route_view, sample_fare_dataset):
    """Test that exact section prices from fare dataset populate stopreporter."""
    result = build_hof_from_route(
        route_view=sample_route_view,
        termini=sample_route_view.termini,
        fare_dataset=sample_fare_dataset,
        display_system="Hanover"
    )

    # Use semantic lookup by name instead of positional indexing
    stops_by_name = {s.name: s for s in result.hof.stopreporter}

    # Stop 1 (Central, seq=1): outbound 1→3=$8.2 on nonautoskip only
    assert stops_by_name["Central"].Outbound_sectionfare == 8.2
    assert stops_by_name["_Central"].Outbound_sectionfare == "_Central"

    # Stop 2 (Admiralty, seq=2): outbound 2→3=$5.4 on nonautoskip only
    assert stops_by_name["Admiralty"].Outbound_sectionfare == 5.4
    assert stops_by_name["_Admiralty"].Outbound_sectionfare == "_Admiralty"


def test_generated_db_contains_hof_tables_and_records(sample_route_view, sample_fare_dataset):
    """Test that generated .db file contains HOF.py tables and records."""
    # This test will initially fail because generation.py doesn't export .db yet
    from app.kmb_hof.generation import _run_hof_family
    from app.kmb_hof.models import GenerationOptions

    options = GenerationOptions(
        display_system="Hanover",
        families=frozenset(["hof"]),
        audio_root=Path("/tmp"),
        asset_root=Path("/tmp"),
        project_root=Path("/tmp"),
    )

    with tempfile.TemporaryDirectory() as tmpdir:
        staging_dir = Path(tmpdir) / "staging"
        staging_dir.mkdir()

        results = _run_hof_family(
            route_view=sample_route_view,
            fare_dataset=sample_fare_dataset,
            options=options,
            staging_dir=staging_dir
        )

        # Check that a .db file was created
        db_files = list(staging_dir.glob("**/*.db"))
        assert len(db_files) > 0, "Expected .db file to be created"

        db_path = db_files[0]

        # Verify tables and records exist
        conn = sqlite3.connect(str(db_path))
        cursor = conn.cursor()

        # Check that stopreporter table has records
        # 3 stops × (autoskip + ordinary) + welcome + thank-you = 8 stopreporter records
        cursor.execute("SELECT COUNT(*) FROM stopreporter")
        stop_count = cursor.fetchone()[0]
        assert stop_count == 8

        # Check that ddu table has records
        cursor.execute("SELECT COUNT(*) FROM ddu")
        ddu_count = cursor.fetchone()[0]
        assert ddu_count == 1  # 1 route

        # Check that infosystem table has records
        cursor.execute("SELECT COUNT(*) FROM infosystem")
        info_count = cursor.fetchone()[0]
        assert info_count == 1  # 1 route

        # Verify the result includes the .db path
        assert any(".db" in str(p) for result in results for p in result.output_paths)

        conn.close()


def test_hof_v1_export_creates_file(sample_route_view, sample_fare_dataset):
    """Test that export_hof creates v1 format file."""
    result = build_hof_from_route(
        route_view=sample_route_view,
        termini=sample_route_view.termini,
        fare_dataset=sample_fare_dataset,
        display_system="Hanover"
    )

    with tempfile.TemporaryDirectory() as tmpdir:
        v1_path = Path(tmpdir) / "test_v1.hof"

        # Export through HOF.py API
        result.hof.export_hof(str(v1_path))

        # Verify file was created
        assert v1_path.exists()
        assert v1_path.stat().st_size > 0


def test_hof_v2_export_creates_file(sample_route_view, sample_fare_dataset):
    """Test that export_hof_v2 creates v2 format file."""
    result = build_hof_from_route(
        route_view=sample_route_view,
        termini=sample_route_view.termini,
        fare_dataset=sample_fare_dataset,
        display_system="Hanover"
    )

    with tempfile.TemporaryDirectory() as tmpdir:
        v2_path = Path(tmpdir) / "test_v2.hof"

        # Export through HOF.py API
        result.hof.export_hof_v2(str(v2_path))

        # Verify file was created
        assert v2_path.exists()
        assert v2_path.stat().st_size > 0


def test_workbook_display_values_preserved_verbatim():
    """Test that workbook-derived display values are preserved exactly, including @ symbol."""
    stops = (StopRecord(stop_id="S001", name_en="Test Stop"),)
    sequences = (SequenceRecord("101R", "Y", "bus", 1, "S001", record_kind="stop"),)
    termini = (
        TerminusRecord(
            code="101R-Y",
            route="101R",
            destination="Test Dest",
            busfull="",
            flip_pages=(),
            welcome_display="Welcome @ KMB",  # Contains @ symbol
            thank_you_display="Thank You @ Service"  # Contains @ symbol
        ),
    )

    route_view = RouteView(
        selection=RouteSelection("101R", "Y", "bus"),
        stops=stops,
        sequences=sequences,
        termini=termini
    )

    result = build_hof_from_route(
        route_view=route_view,
        termini=termini,
        display_system="Hanover"
    )

    # Find welcome and thank-you records
    welcome_rec = [s for s in result.hof.stopreporter if s.name.startswith("~")][0]
    thankyou_rec = [s for s in result.hof.stopreporter if s.name.startswith("#")][0]

    # Verify @ symbol is preserved verbatim in EngDisplay
    assert "@" in welcome_rec.EngDisplay
    assert welcome_rec.EngDisplay == "Welcome @ KMB"
    assert "@" in thankyou_rec.EngDisplay
    assert thankyou_rec.EngDisplay == "Thank You @ Service"


def test_v2_parser_handles_end_tag_before_active_parsing():
    """Test that v2 parser handles [end] tag before attempting to parse lines as data."""
    v2_content = """------------------------------------------
Created with Hof Creator for GX7767 Hoilun
https://github.com/FreeHK-Lunity/GX_hof_creator/
------------------------------------------
[name]
Test Route

[servicetrip]
Regular Service

[global_strings]
0

stringcount_terminus
6

stringcount_busstop
4
[addterminus_list]
\t101\tTest Dest\tBus Full\t\t\t\t\t000101+Test Dest
[end]
[addbusstop_list]
Test Stop\t03 03 NS\t$5.0\t$5.0\tTest Stop\t
[end]
"""
    with tempfile.TemporaryDirectory() as tmpdir:
        hof_path = Path(tmpdir) / "test_v2.hof"
        hof_path.write_text(v2_content, encoding="utf-8")
        hof = HOF_Hanover()
        hof.load_from_hof(str(hof_path))
        assert hof.name == "Test Route"
        assert hof.servicetrip == "Regular Service"
        assert len(hof.termini) == 1
        assert len(hof.stopreporter) == 1
        assert hof.termini[0].eric == "101"
        assert hof.termini[0].busfull == "Bus Full"
        assert hof.stopreporter[0].name == "Test Stop"


def test_v2_section_fares_round_trip_correctly():
    """Test that v2 section fares round-trip correctly through export_hof_v2 and load_from_hof."""
    hof = HOF_Hanover(name="Fare Test", servicetrip="Test Service")
    hof.add_stopreporter(
        name="Stop A", EngDisplay="Stop A", ChiSeconds=3, EngSeconds=3, ManSeconds=0,
        Outbound_sectionfare=8.2, Inbound_sectionfare=5.4, comment="",
    )
    hof.add_stopreporter(
        name="Stop B", EngDisplay="Stop B", ChiSeconds=2, EngSeconds=2, ManSeconds=0,
        Outbound_sectionfare=12.5, Inbound_sectionfare=9.8, comment="",
    )
    with tempfile.TemporaryDirectory() as tmpdir:
        v2_path = Path(tmpdir) / "fare_test.hof"
        hof.export_hof_v2(str(v2_path))
        hof_reloaded = HOF_Hanover()
        hof_reloaded.load_from_hof(str(v2_path))
        assert len(hof_reloaded.stopreporter) == 2
        stop_a = [s for s in hof_reloaded.stopreporter if s.name == "Stop A"][0]
        assert stop_a.Outbound_sectionfare == 8.2
        assert stop_a.Inbound_sectionfare == 5.4
        stop_b = [s for s in hof_reloaded.stopreporter if s.name == "Stop B"][0]
        assert stop_b.Outbound_sectionfare == 12.5
        assert stop_b.Inbound_sectionfare == 9.8


def test_safe_ddu_section_parses_multi_digit_values():
    """Test that _safe_ddu_section correctly parses multi-digit numeric values from direction strings."""
    v2_content = """------------------------------------------
Created with Hof Creator for GX7767 Hoilun
https://github.com/FreeHK-Lunity/GX_hof_creator/
------------------------------------------
[name]
DDU Test

[servicetrip]
Regular Service

[global_strings]
0

stringcount_terminus
6

stringcount_busstop
4
[addterminus_list]
[end]
[addbusstop_list]
101R\tOutbound Direction10\tInbound Direction12\t$8.5\t$8.5
[end]
"""
    with tempfile.TemporaryDirectory() as tmpdir:
        hof_path = Path(tmpdir) / "ddu_test.hof"
        hof_path.write_text(v2_content, encoding="utf-8")
        hof = HOF_Hanover()
        hof.load_from_hof(str(hof_path))
        assert len(hof.ddu) == 1
        ddu = hof.ddu[0]
        assert ddu.RTNO == "101R"
        assert ddu.sectiontimes_Y == 10
        assert ddu.sectiontimes_Z == 12
        assert ddu.Outbound_price == 8.5
        assert ddu.Inbound_price == 8.5


def test_v2_ddu_prices_round_trip_correctly():
    """Test that v2 DDU prices round-trip correctly through export_hof_v2 and load_from_hof."""
    hof = HOF_Hanover(name="DDU Price Test", servicetrip="Test Service")
    hof.add_ddu(
        RTNO="202R", Outbound_dir="To Destination", Inbound_dir="To Origin",
        Outbound_price=15.5, Inbound_price=12.3, sectiontimes_Y=5, sectiontimes_Z=7,
    )
    with tempfile.TemporaryDirectory() as tmpdir:
        v2_path = Path(tmpdir) / "ddu_price_test.hof"
        hof.export_hof_v2(str(v2_path))
        hof_reloaded = HOF_Hanover()
        hof_reloaded.load_from_hof(str(v2_path))
        assert len(hof_reloaded.ddu) == 1
        ddu = hof_reloaded.ddu[0]
        assert ddu.RTNO == "202R"
        assert ddu.Outbound_price == 15.5
        assert ddu.Inbound_price == 12.3
        assert ddu.sectiontimes_Y == 5
        assert ddu.sectiontimes_Z == 7


def test_project_level_hof_accumulates_multiple_routes():
    """Test that project-level HOF accumulates multiple routes without resetting."""
    # Create two different routes
    route1_view = RouteView(
        selection=RouteSelection("101", "Y", "bus"),
        stops=(StopRecord(stop_id="S001", name_en="Stop 1", autoskip=True),),
        sequences=(SequenceRecord("101", "Y", "bus", 1, "S001", record_kind="stop"),),
        termini=(TerminusRecord("101-Y", "101", "Dest 1", welcome_display="Welcome 101", thank_you_display="Thanks 101"),)
    )

    route2_view = RouteView(
        selection=RouteSelection("102", "Y", "bus"),
        stops=(StopRecord(stop_id="S002", name_en="Stop 2", autoskip=True),),
        sequences=(SequenceRecord("102", "Y", "bus", 1, "S002", record_kind="stop"),),
        termini=(TerminusRecord("102-Y", "102", "Dest 2", welcome_display="Welcome 102", thank_you_display="Thanks 102"),)
    )

    # Build first route - creates new HOF
    result1 = build_hof_from_route(
        route_view=route1_view,
        termini=route1_view.termini,
        display_system="Hanover",
        name="Project HOF"
    )

    # Build second route into same HOF - accumulates records
    result2 = build_hof_from_route(
        route_view=route2_view,
        termini=route2_view.termini,
        display_system="Hanover",
        hof=result1.hof  # Pass existing HOF for accumulation
    )

    # Accumulated HOF should have records from both routes
    # Route 1: autoskip + ordinary + welcome + thank-you = 4
    # Route 2: autoskip + ordinary + welcome + thank-you = 4
    # Total: 8 stopreporter records
    assert len(result2.hof.stopreporter) == 8

    # Should have 2 DDU records (one per route)
    assert len(result2.hof.ddu) == 2
    route_ids = {ddu.RTNO for ddu in result2.hof.ddu}
    assert route_ids == {"101", "102"}

    # Should have 2 infosystem records (one per route)
    assert len(result2.hof.infosystem) == 2
    info_routes = {info.route for info in result2.hof.infosystem}
    assert info_routes == {"101", "102"}

    # Should have 2 terminus records (one per route)
    assert len(result2.hof.termini) == 2
    terminus_routes = {term.eric for term in result2.hof.termini}
    assert terminus_routes == {"101", "102"}

    # Verify stopreporter names include both routes
    stop_names = {s.name for s in result2.hof.stopreporter}
    assert "Stop 1" in stop_names
    assert "Stop 2" in stop_names
    assert "~101_Y" in stop_names
    assert "#101_Y" in stop_names
    assert "~102_Y" in stop_names
    assert "#102_Y" in stop_names


def test_run_generation_multi_accumulates_hof_records():
    """Test that run_generation_multi creates one accumulated HOF for all routes."""
    from app.kmb_hof.generation import run_generation_multi
    from app.kmb_hof.models import GenerationOptions

    # Create two routes
    route1_view = RouteView(
        selection=RouteSelection("201", "Y", "bus"),
        stops=(StopRecord(stop_id="S201", name_en="Route 201 Stop", autoskip=True),),
        sequences=(SequenceRecord("201", "Y", "bus", 1, "S201", record_kind="stop"),),
        termini=(TerminusRecord("201-Y", "201", "Dest 201", welcome_display="Welcome 201", thank_you_display="Thanks 201"),)
    )

    route2_view = RouteView(
        selection=RouteSelection("202", "Y", "bus"),
        stops=(StopRecord(stop_id="S202", name_en="Route 202 Stop", autoskip=True),),
        sequences=(SequenceRecord("202", "Y", "bus", 1, "S202", record_kind="stop"),),
        termini=(TerminusRecord("202-Y", "202", "Dest 202", welcome_display="Welcome 202", thank_you_display="Thanks 202"),)
    )

    fare_dataset = FareDataset(routes=())

    with tempfile.TemporaryDirectory() as tmpdir:
        tmpdir_path = Path(tmpdir)

        options = GenerationOptions(
            display_system="Hanover",
            families=frozenset(["hof"]),
            audio_root=tmpdir_path,
            asset_root=tmpdir_path,
            project_root=tmpdir_path,
        )

        workbook_metadata = {
            "id": "test",
            "sha256": "abc123",
            "cache_status": "fresh"
        }

        report = run_generation_multi(
            route_views=(route1_view, route2_view),
            fare_dataset=fare_dataset,
            options=options,
            workbook_metadata=workbook_metadata
        )

        # Should have one HOF result item for the accumulated project
        hof_items = [item for item in report.items if item.family == "hof"]
        assert len(hof_items) == 1
        assert hof_items[0].item_key == "project"

        # Verify .db file was published to project root
        db_path = tmpdir_path / "hof" / "project_hof.db"
        assert db_path.exists(), f"Expected {db_path} to exist"

        # Verify database contains records from both routes
        import sqlite3
        conn = sqlite3.connect(str(db_path))
        cursor = conn.cursor()

        # Should have 8 stopreporter records: 2 routes × (autoskip + ordinary + welcome + thank-you)
        cursor.execute("SELECT COUNT(*) FROM stopreporter")
        assert cursor.fetchone()[0] == 8

        # Should have 2 DDU records (one per route)
        cursor.execute("SELECT COUNT(*) FROM ddu")
        assert cursor.fetchone()[0] == 2

        # Verify route IDs
        cursor.execute("SELECT RTNO FROM ddu ORDER BY RTNO")
        route_ids = [row[0] for row in cursor.fetchall()]
        assert route_ids == ["201", "202"]

        conn.close()
