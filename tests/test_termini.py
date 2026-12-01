"""Terminus loading, schema errors, and flip-page asset validation."""

import json
from pathlib import Path

import pytest

from app.kmb_hof.models import TerminusRecord
from app.kmb_hof.termini import TerminusError, load_termini


def _write_termini(tmp_path, records):
    path = tmp_path / "termini.json"
    path.write_text(json.dumps(records, ensure_ascii=False), encoding="utf-8")
    return path


def test_packaged_termini_have_required_fields_and_unique_codes():
    records = load_termini(validate_assets=False)
    assert isinstance(records, tuple) and records
    assert all(isinstance(record, TerminusRecord) for record in records)
    assert all(record.code and record.route and record.destination for record in records)
    assert len({record.code for record in records}) == len(records)


def test_custom_fixture_loads_complete_records():
    path = Path(__file__).parent / "fixtures" / "termini_minimal.json"
    assert load_termini(data_path=path, validate_assets=False) == (
        TerminusRecord("TEST-A", "1", "Terminus A", "Terminus A (Full)"),
        TerminusRecord("TEST-B", "1", "Terminus B"),
    )


def test_multiple_routes_and_termini_preserve_optional_fields_and_relative_paths(tmp_path):
    path = _write_termini(tmp_path, [
        {"code": "1-A", "route": "1", "destination": "Olympic"},
        {"code": "1-B", "route": "1", "destination": "Terminus B", "busfull": "", "flip_pages": []},
        {"code": "2-OLY", "route": "2", "destination": "Olympic"},
        {"code": "TEST-中文", "route": "6W", "destination": "奧海城", "busfull": "奧海城 (滿)",
         "flip_pages": ["flip/6W_OLY-SL_page_1.bmp", "flip/file-name_2.bmp", "flip/subdir/page.bmp"]},
    ])
    assert load_termini(data_path=path, validate_assets=False) == (
        TerminusRecord("1-A", "1", "Olympic"),
        TerminusRecord("1-B", "1", "Terminus B"),
        TerminusRecord("2-OLY", "2", "Olympic"),
        TerminusRecord("TEST-中文", "6W", "奧海城", "奧海城 (滿)",
                       ("flip/6W_OLY-SL_page_1.bmp", "flip/file-name_2.bmp", "flip/subdir/page.bmp")),
    )


@pytest.mark.parametrize("contents, error", [
    ("{ invalid json }", "Malformed JSON"),
    ('{"code": "test"}', "must be a JSON array"),
    ('["string", 123]', "must be a JSON object"),
], ids=["malformed-json", "not-array", "not-object"])
def test_invalid_json_document(tmp_path, contents, error):
    path = tmp_path / "invalid.json"
    path.write_text(contents, encoding="utf-8")
    with pytest.raises(TerminusError, match=error):
        load_termini(data_path=path)


def test_missing_terminus_file(tmp_path):
    with pytest.raises(TerminusError, match="not found"):
        load_termini(data_path=tmp_path / "missing.json")


@pytest.mark.parametrize("field", ["code", "route", "destination"])
@pytest.mark.parametrize("missing", [True, False], ids=["missing", "empty"])
def test_required_fields_reject_missing_or_empty_values(tmp_path, field, missing):
    record = {"code": "TEST", "route": "1", "destination": "Test"}
    if missing:
        del record[field]
        error = f"missing required field.*{field}"
    else:
        record[field] = ""
        error = f"'{field}' must be a non-empty string"
    path = _write_termini(tmp_path, [record])
    with pytest.raises(TerminusError, match=error):
        load_termini(data_path=path)


def test_whitespace_only_code_is_invalid(tmp_path):
    path = _write_termini(tmp_path, [{"code": "  ", "route": "1", "destination": "Test"}])
    with pytest.raises(TerminusError, match="'code' must be a non-empty string"):
        load_termini(data_path=path)


def test_duplicate_codes_are_rejected_even_across_routes(tmp_path):
    path = _write_termini(tmp_path, [
        {"code": "TEST", "route": "1", "destination": "A"},
        {"code": "TEST", "route": "2", "destination": "B"},
    ])
    with pytest.raises(TerminusError, match="Duplicate terminus code: TEST"):
        load_termini(data_path=path)


@pytest.mark.parametrize("optional, error", [
    ({"busfull": 123}, "'busfull' must be a string"),
    ({"flip_pages": "string"}, "'flip_pages' must be an array"),
    ({"flip_pages": [123, "valid.bmp"]}, r"flip_pages\[0\] must be a string"),
    ({"flip_pages": ["../etc/passwd"]}, "contains path traversal"),
    ({"flip_pages": ["/tmp/file.bmp"]}, "must be relative"),
    ({"flip_pages": ["C:\\temp\\file.bmp"]}, "must be relative"),
], ids=["busfull-type", "pages-type", "page-type", "traversal", "posix-absolute", "windows-absolute"])
def test_optional_fields_reject_bad_types_and_unsafe_paths(tmp_path, optional, error):
    path = _write_termini(tmp_path, [{"code": "TEST", "route": "1", "destination": "Test", **optional}])
    with pytest.raises(TerminusError, match=error):
        load_termini(data_path=path)


def test_flip_page_validation_can_be_skipped_then_requires_a_real_file(tmp_path):
    path = _write_termini(tmp_path, [
        {"code": "TEST", "route": "1", "destination": "Test", "flip_pages": ["flip/page.bmp"]},
    ])
    expected = (TerminusRecord("TEST", "1", "Test", flip_pages=("flip/page.bmp",)),)
    root = tmp_path / "assets"
    root.mkdir()
    assert load_termini(data_path=path, asset_root=None, validate_assets=True) == expected
    assert load_termini(data_path=path, asset_root=root, validate_assets=False) == expected
    with pytest.raises(TerminusError, match="not found"):
        load_termini(data_path=path, asset_root=root, validate_assets=True)

    # The same referenced path must become a file, not merely an existing directory.
    page = root / "flip" / "page.bmp"
    page.mkdir(parents=True)
    with pytest.raises(TerminusError, match="is not a file"):
        load_termini(data_path=path, asset_root=root, validate_assets=True)
    page.rmdir()
    page.write_bytes(b"BMP")
    assert load_termini(data_path=path, asset_root=root, validate_assets=True) == expected


def test_large_dataset_preserves_all_routes_and_termini(tmp_path):
    expected = tuple(TerminusRecord(f"R{i:03d}-T{end}", str(i), f"Terminus {end}")
                     for i in range(1, 101) for end in ("A", "B"))
    path = _write_termini(tmp_path, [
        {"code": record.code, "route": record.route, "destination": record.destination}
        for record in expected
    ])
    assert load_termini(data_path=path, validate_assets=False) == expected
