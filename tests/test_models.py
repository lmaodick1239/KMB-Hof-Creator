import json
from pathlib import Path

import openpyxl
import pytest

from app.kmb_hof.models import (
    Dataset,
    FareDataset,
    FareRecord,
    GenerationOptions,
    RouteFareRecord,
    RouteSelection,
    SequenceRecord,
    StopRecord,
    generate_busstop_uuid,
)

FIXTURES_DIR = Path(__file__).parent / "fixtures"


def test_canonical_records_are_frozen_and_preserve_values() -> None:
    stop = StopRecord(stop_id="S1", name_en="Central")
    sequence = SequenceRecord("101R", "Y", "bus", 1, "S1")
    fare = FareRecord("101R", 1, 1, 1, 2, "5.4")
    dataset = Dataset((stop,), ("101R",), (sequence,))
    route_fare = RouteFareRecord("101R", full_fare="12.0", section_fares=(fare,))

    assert dataset.sequences[0].route == "101R"
    assert route_fare.section_fares[0].price == "5.4"
    assert RouteSelection("101R", "Y", "bus").route == "101R"
    assert GenerationOptions("Hanover", frozenset({"hof"}), Path("a"), Path("b"), Path("c")).display_system == "Hanover"


def test_stop_record_required_fields() -> None:
    """Test that StopRecord requires stop_id and allows blank optional fields."""
    stop = StopRecord(stop_id="S001")
    assert stop.stop_id == "S001"
    assert stop.name_tc == ""
    assert stop.name_en == ""
    assert stop.audio_tc == ""
    assert stop.x == ""
    assert stop.y == ""


def test_fare_record_keys() -> None:
    """Test FareRecord canonical keys match spec."""
    fare = FareRecord(
        route_id="101R",
        route_seq=1,
        day_code=1,
        on_seq=1,
        off_seq=5,
        price="12.0"
    )
    assert fare.route_id == "101R"
    assert fare.route_seq == 1
    assert fare.day_code == 1
    assert fare.on_seq == 1
    assert fare.off_seq == 5
    assert fare.price == "12.0"


def test_route_fare_record_with_full_fare_and_section_fares() -> None:
    """Test RouteFareRecord includes full_fare and section_fares."""
    section1 = FareRecord("101R", 1, 1, 1, 2, "5.4")
    section2 = FareRecord("101R", 1, 1, 3, 5, "8.2")
    
    route_fare = RouteFareRecord(
        route_id="101R",
        company_code="KMB",
        route_name_en="101R",
        full_fare="12.0",
        route_seq=1,
        section_fares=(section1, section2)
    )
    
    assert route_fare.route_id == "101R"
    assert route_fare.full_fare == "12.0"
    assert len(route_fare.section_fares) == 2
    assert route_fare.section_fares[0].price == "5.4"
    assert route_fare.section_fares[1].price == "8.2"


def test_dataset_includes_route_level_full_fare() -> None:
    """Test Dataset can hold routes with full_fare."""
    # Note: Dataset holds route strings, not RouteFareRecord.
    # FareDataset holds RouteFareRecord with full_fare.
    section1 = FareRecord("101R", 1, 1, 1, 2, "5.4")
    route_fare = RouteFareRecord("101R", full_fare="12.0", section_fares=(section1,))
    fare_dataset = FareDataset(routes=(route_fare,))
    
    assert fare_dataset.routes[0].full_fare == "12.0"
    assert fare_dataset.routes[0].section_fares[0].price == "5.4"


def test_workbook_valid_fixture_exists_and_has_required_sheets() -> None:
    """Test workbook_valid.xlsx has Stops, Routes, Sequences sheets."""
    wb_path = FIXTURES_DIR / "workbook_valid.xlsx"
    assert wb_path.exists(), f"Fixture not found: {wb_path}"
    
    wb = openpyxl.load_workbook(wb_path, read_only=True)
    sheets = wb.sheetnames
    
    assert "Stops" in sheets
    assert "Routes" in sheets
    assert "Sequences" in sheets


def test_workbook_valid_has_legacy_sheet1_to_verify_ignored() -> None:
    """Test workbook_valid.xlsx includes legacy Sheet1 that should be ignored."""
    wb_path = FIXTURES_DIR / "workbook_valid.xlsx"
    wb = openpyxl.load_workbook(wb_path, read_only=True)
    
    assert "Sheet1" in wb.sheetnames


def test_workbook_valid_uses_canonical_lowercase_headers() -> None:
    """Test workbook_valid.xlsx uses lowercase headers."""
    wb_path = FIXTURES_DIR / "workbook_valid.xlsx"
    wb = openpyxl.load_workbook(wb_path, read_only=True)
    
    stops_ws = wb["Stops"]
    headers = [cell.value for cell in next(stops_ws.iter_rows(min_row=1, max_row=1))]
    
    assert "stop_id" in headers
    assert "name_tc" in headers
    assert "name_en" in headers


def test_workbook_alias_headers_fixture_uses_uppercase_aliases() -> None:
    """Test workbook with alias headers uses uppercase aliases."""
    wb_path = FIXTURES_DIR / "workbook_alias_headers.xlsx"
    assert wb_path.exists(), f"Fixture not found: {wb_path}"
    
    wb = openpyxl.load_workbook(wb_path, read_only=True)
    stops_ws = wb["Stops"]
    headers = [cell.value for cell in next(stops_ws.iter_rows(min_row=1, max_row=1))]
    
    assert "STOP_ID" in headers
    assert "NAME_TC" in headers
    assert "NAME_EN" in headers


def test_workbook_missing_required_sheet_fixture() -> None:
    """Test workbook_missing_required_sheet.xlsx is missing Sequences."""
    wb_path = FIXTURES_DIR / "workbook_missing_required_sheet.xlsx"
    assert wb_path.exists(), f"Fixture not found: {wb_path}"
    
    wb = openpyxl.load_workbook(wb_path, read_only=True)
    sheets = wb.sheetnames
    
    assert "Stops" in sheets
    assert "Routes" in sheets
    assert "Sequences" not in sheets


def test_numeric_route_normalization() -> None:
    """Test that numeric routes like 1.0 normalize to '1'."""
    wb_path = FIXTURES_DIR / "workbook_valid.xlsx"
    wb = openpyxl.load_workbook(wb_path, read_only=True)
    
    routes_ws = wb["Routes"]
    rows = list(routes_ws.iter_rows(min_row=2, max_row=2, values_only=True))
    
    # Excel stores 1.0 as float
    assert rows[0][0] == 1.0
    
    # Normalization logic: convert to int string if .0
    route_val = rows[0][0]
    if isinstance(route_val, float) and route_val.is_integer():
        normalized = str(int(route_val))
    else:
        normalized = str(route_val)
    
    assert normalized == "1"


def test_alphanumeric_route_ids_preserved() -> None:
    """Test that alphanumeric route IDs like '101R' are preserved."""
    wb_path = FIXTURES_DIR / "workbook_valid.xlsx"
    wb = openpyxl.load_workbook(wb_path, read_only=True)
    
    routes_ws = wb["Routes"]
    all_routes = [row[0] for row in routes_ws.iter_rows(min_row=2, values_only=True) if row[0]]
    
    # Normalize all routes
    normalized = []
    for route_val in all_routes:
        if isinstance(route_val, float) and route_val.is_integer():
            normalized.append(str(int(route_val)))
        else:
            normalized.append(str(route_val))
    
    assert "101R" in normalized
    assert "5X" in normalized


def test_optional_start_field_in_sequences() -> None:
    """Test that start field in SequenceRecord is optional."""
    seq_with_start = SequenceRecord("101R", "Y", "bus", 1, "S001", start="S001")
    seq_without_start = SequenceRecord("101R", "Y", "bus", 2, "S002", start=None)
    
    assert seq_with_start.start == "S001"
    assert seq_without_start.start is None


def test_blank_localized_names_and_coordinates() -> None:
    """Test that blank localized names and coordinates are allowed."""
    wb_path = FIXTURES_DIR / "workbook_valid.xlsx"
    wb = openpyxl.load_workbook(wb_path, read_only=True)
    
    stops_ws = wb["Stops"]
    rows = list(stops_ws.iter_rows(min_row=2, values_only=True))
    
    # Second row (S002) has blank optional fields
    s002_row = rows[1]
    assert s002_row[0] == "S002"  # stop_id
    assert s002_row[3] == "" or s002_row[3] is None  # name_pth
    assert s002_row[4] == "" or s002_row[4] is None  # audio_tc
    assert s002_row[7] == "" or s002_row[7] is None  # x
    assert s002_row[8] == "" or s002_row[8] is None  # y


def test_stop_id_duplicate_handling() -> None:
    """Test that duplicate stop_ids are present in fixture for testing."""
    wb_path = FIXTURES_DIR / "workbook_valid.xlsx"
    wb = openpyxl.load_workbook(wb_path, read_only=True)
    
    stops_ws = wb["Stops"]
    stop_ids = [row[0] for row in stops_ws.iter_rows(min_row=2, values_only=True) if row[0]]
    
    # Check S001 appears twice
    assert stop_ids.count("S001") == 2


def test_unknown_stops_in_sequences() -> None:
    """Test that sequences can reference unknown stop_ids."""
    wb_path = FIXTURES_DIR / "workbook_valid.xlsx"
    wb = openpyxl.load_workbook(wb_path, read_only=True)
    
    sequences_ws = wb["Sequences"]
    stops_ws = wb["Stops"]
    
    # Get all stop_ids from Stops
    stop_ids = {row[0] for row in stops_ws.iter_rows(min_row=2, values_only=True) if row[0]}
    
    # Get all stopid from Sequences
    seq_stop_ids = {row[4] for row in sequences_ws.iter_rows(min_row=2, values_only=True) if row[4]}
    
    # S999 is in sequences but not in stops
    assert "S999" in seq_stop_ids
    assert "S999" not in stop_ids


def test_routes_fares_geojson_fixture_exists() -> None:
    """Test routes_fares_geojson.json exists and has valid structure."""
    geojson_path = FIXTURES_DIR / "routes_fares_geojson.json"
    assert geojson_path.exists(), f"Fixture not found: {geojson_path}"
    
    with open(geojson_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    
    assert data["type"] == "FeatureCollection"
    assert "features" in data
    assert len(data["features"]) > 0
    
    # Check first feature has required properties
    feature = data["features"][0]
    props = feature["properties"]
    assert "ROUTE_ID" in props
    assert "FULL_FARE" in props
    assert "ROUTE_SEQ" in props


def test_fare_records_json_fixture_exists() -> None:
    """Test fare_records.json exists and has required FARE keys."""
    fare_path = FIXTURES_DIR / "fare_records.json"
    assert fare_path.exists(), f"Fixture not found: {fare_path}"
    
    with open(fare_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    
    assert isinstance(data, list)
    assert len(data) > 0
    
    # Check first record has required FARE keys
    fare = data[0]
    assert "ROUTE_ID" in fare
    assert "ROUTE_SEQ" in fare
    assert "DAY_CODE" in fare
    assert "ON_SEQ" in fare
    assert "OFF_SEQ" in fare
    assert "PRICE" in fare


def test_fare_records_json_has_multiple_day_codes() -> None:
    """Test fare_records.json includes different day codes."""
    fare_path = FIXTURES_DIR / "fare_records.json"
    with open(fare_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    
    day_codes = {fare["DAY_CODE"] for fare in data}
    
    # Should have both DAY_CODE 1 and 31
    assert 1 in day_codes
    assert 31 in day_codes


def test_sequence_normalization_numeric_to_int() -> None:
    """Test that sequence numbers normalize from 1.0 to 1."""
    wb_path = FIXTURES_DIR / "workbook_valid.xlsx"
    wb = openpyxl.load_workbook(wb_path, read_only=True)
    
    sequences_ws = wb["Sequences"]
    seq_values = [row[3] for row in sequences_ws.iter_rows(min_row=2, values_only=True) if row[3] is not None]
    
    # Excel stores as float
    assert 1.0 in seq_values or 2.0 in seq_values
    
    # Normalization
    for seq_val in seq_values:
        if isinstance(seq_val, float) and seq_val.is_integer():
            normalized = int(seq_val)
            assert isinstance(normalized, int)


def test_no_gitignore_files_copied_into_package() -> None:
    """Test that .gitignorefolder files are not copied into app package."""
    app_dir = Path(__file__).parent.parent / "app"
    
    # Check that stopdata.xlsx is NOT in app package
    assert not (app_dir / "stopdata.xlsx").exists()
    assert not (app_dir / "kmb_hof" / "stopdata.xlsx").exists()
    
    # Check for any xlsx files that shouldn't be there
    xlsx_files = list(app_dir.rglob("*.xlsx"))
    # Filter out any intentional data files if they exist
    unexpected = [f for f in xlsx_files if "stopdata" in f.name.lower()]
    assert len(unexpected) == 0, f"Found unexpected .gitignorefolder files in package: {unexpected}"


def test_generate_busstop_uuid_deterministic() -> None:
    """Test that generate_busstop_uuid produces deterministic UUIDs."""
    uuid1 = generate_busstop_uuid("Victoria Park", "VICTORIA PARK")
    uuid2 = generate_busstop_uuid("Victoria Park", "VICTORIA PARK")
    
    # Same inputs should produce same UUID
    assert uuid1 == uuid2
    
    # Should be valid UUID format (36 characters with hyphens)
    assert len(uuid1) == 36
    assert uuid1.count('-') == 4


def test_generate_busstop_uuid_different_for_different_stops() -> None:
    """Test that different stops get different UUIDs."""
    uuid_vp = generate_busstop_uuid("Victoria Park", "VICTORIA PARK")
    uuid_ty = generate_busstop_uuid("Tsing Yi Station", "TSING YI STATION")
    
    # Different stops should have different UUIDs
    assert uuid_vp != uuid_ty


def test_generate_busstop_uuid_different_for_different_displays() -> None:
    """Test that same stop with different display text gets different UUID."""
    uuid1 = generate_busstop_uuid("Victoria Park", "VICTORIA PARK")
    uuid2 = generate_busstop_uuid("Victoria Park", "V.PARK")
    
    # Different display should produce different UUID
    assert uuid1 != uuid2
