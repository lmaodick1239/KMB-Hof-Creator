"""Workbook parsing, download validation, and cache fallback."""

import hashlib
import json
from io import BytesIO
from pathlib import Path
from unittest.mock import Mock, patch

import pytest
import requests
from openpyxl import Workbook

from app.kmb_hof.models import SequenceRecord
from app.kmb_hof.workbook import (
    GOOGLE_SHEETS_ID,
    WorkbookFetchError,
    WorkbookValidationError,
    _download_workbook,
    _get_cache_paths,
    _load_cache,
    _parse_workbook_bytes,
    _save_cache,
    fetch_workbook,
)

FIXTURES_DIR = Path(__file__).parent / "fixtures"


@pytest.fixture
def temp_cache_dir(monkeypatch, tmp_path):
    cache_dir = tmp_path / "cache"
    cache_dir.mkdir()
    monkeypatch.setattr("app.kmb_hof.workbook._get_cache_dir", lambda: cache_dir)
    return cache_dir


def test_parse_workbook_normalizes_routes_and_preserves_stop_and_sequence_fields():
    dataset = _parse_workbook_bytes((FIXTURES_DIR / "workbook_no_conflicts.xlsx").read_bytes())
    assert dataset.routes == ("1", "101R", "2", "5X")
    assert [stop.stop_id for stop in dataset.stops] == ["S001", "S002", "S003"]
    central, admiralty, _ = dataset.stops
    assert (central.name_tc, central.name_en, central.name_pth) == ("中環", "Central", "中環")
    assert (central.audio_tc, central.audio_en, central.audio_pth) == (
        "audio_tc_001.mp3", "audio_en_001.mp3", "audio_pth_001.mp3",
    )
    assert (central.x, central.y) == ("1000.5", "2000.3")
    assert (admiralty.name_pth, admiralty.audio_tc, admiralty.audio_en, admiralty.audio_pth, admiralty.x, admiralty.y) == ("", "", "", "", "", "")
    assert dataset.sequences == (
        SequenceRecord("1", "往中環", "正常", 1, "S001"),
        SequenceRecord("1", "往中環", "正常", 2, "S002"),
        SequenceRecord("101R", "Y", "bus", 1, "S001", start="S001"),
        SequenceRecord("101R", "Y", "bus", 2, "S003"),
        SequenceRecord("2", "往金鐘", "正常", 1, "S999"),
    )
    assert "S999" not in {stop.stop_id for stop in dataset.stops}


def test_parse_workbook_alias_headers():
    dataset = _parse_workbook_bytes((FIXTURES_DIR / "workbook_alias_headers.xlsx").read_bytes())
    stop, = dataset.stops
    assert (stop.stop_id, stop.name_tc, stop.name_en, stop.x, stop.y) == (
        "S010", "測試站", "Test Stop", "1500.0", "2500.0",
    )
    assert dataset.routes == ("10",)
    assert dataset.sequences == (SequenceRecord("10", "Test Bound", "bus", 1, "S010"),)


def test_parse_workbook_maps_both_chinese_name_columns_with_other_stop_fields_optional():
    workbook = Workbook()
    stops = workbook.active
    stops.title = "Stops"
    stops.append(["stop_id", "name_tc", "name_pth"])
    stops.append(["S001", "中環", "中環碼頭"])
    workbook.create_sheet("Routes").append(["route"])
    workbook.create_sheet("Sequences").append(["ROUTE", "BOUND", "type", "seq", "stopid"])
    buffer = BytesIO()
    workbook.save(buffer)
    workbook.close()

    stop, = _parse_workbook_bytes(buffer.getvalue()).stops
    assert (stop.name_tc, stop.name_pth, stop.name_en, stop.audio_tc) == ("中環碼頭", "中環碼頭", "", "")


def test_parse_workbook_missing_required_sheet():
    with pytest.raises(WorkbookValidationError, match="Missing required sheets.*Sequences"):
        _parse_workbook_bytes((FIXTURES_DIR / "workbook_missing_required_sheet.xlsx").read_bytes())


@pytest.mark.parametrize("failure", ["timeout", "http"])
def test_download_workbook_wraps_network_errors(failure):
    response = Mock(content=b"unused")
    response.raise_for_status.side_effect = requests.HTTPError("404")
    with patch("requests.get", side_effect=requests.Timeout("timeout") if failure == "timeout" else None, return_value=response):
        with pytest.raises(WorkbookFetchError, match="Failed to download workbook"):
            _download_workbook("test_id")


def test_save_and_load_cache_preserves_content_hash_and_metadata(temp_cache_dir):
    data = b"fake workbook data"
    sha256 = hashlib.sha256(data).hexdigest()
    _save_cache("test_source", data, sha256)
    loaded_bytes, metadata = _load_cache("test_source")
    assert loaded_bytes == data
    assert (metadata.source_id, metadata.sha256) == ("test_source", sha256)
    assert metadata.timestamp


@pytest.mark.parametrize("damage", ["missing", "content", "metadata"])
def test_load_cache_rejects_missing_or_corrupt_entries(temp_cache_dir, damage):
    if damage != "missing":
        data = b"original data"
        _save_cache("test_source", data, hashlib.sha256(data).hexdigest())
        cache_file, meta_file = _get_cache_paths("test_source")
        if damage == "content":
            cache_file.write_bytes(b"corrupted data")
        else:
            meta_file.write_text("invalid json", encoding="utf-8")
    assert _load_cache("test_source") is None


def test_fetch_workbook_downloads_with_default_source_and_timeout_then_caches(temp_cache_dir):
    data = (FIXTURES_DIR / "workbook_no_conflicts.xlsx").read_bytes()
    with patch("requests.get", return_value=Mock(content=data)) as get:
        result = fetch_workbook(timeout=15)
    get.assert_called_once_with(
        f"https://docs.google.com/spreadsheets/d/{GOOGLE_SHEETS_ID}/export?format=xlsx", timeout=15,
    )
    assert result.cache_status == "fresh"
    assert result.dataset.routes == ("1", "101R", "2", "5X")
    assert (result.metadata.source_id, result.metadata.sha256) == (GOOGLE_SHEETS_ID, hashlib.sha256(data).hexdigest())
    cached_data, cached_metadata = _load_cache(GOOGLE_SHEETS_ID)
    assert cached_data == data
    assert (cached_metadata.source_id, cached_metadata.sha256) == (result.metadata.source_id, result.metadata.sha256)


def test_fetch_workbook_failure_uses_valid_cache_regardless_of_age(temp_cache_dir):
    data = (FIXTURES_DIR / "workbook_no_conflicts.xlsx").read_bytes()
    sha256 = hashlib.sha256(data).hexdigest()
    cache_file, meta_file = _get_cache_paths("test_id")
    cache_file.write_bytes(data)
    meta_file.write_text(json.dumps({
        "source_id": "test_id", "timestamp": "2020-01-01T00:00:00+00:00", "sha256": sha256,
    }), encoding="utf-8")
    with patch("requests.get", side_effect=requests.Timeout("timeout")):
        result = fetch_workbook("test_id")
    assert result.cache_status == "cached"
    assert result.dataset.routes == ("1", "101R", "2", "5X")
    assert (result.metadata.source_id, result.metadata.sha256, result.metadata.timestamp) == (
        "test_id", sha256, "2020-01-01T00:00:00+00:00",
    )


def test_fetch_workbook_failure_without_cache(temp_cache_dir):
    with patch("requests.get", side_effect=requests.Timeout("timeout")):
        with pytest.raises(WorkbookFetchError, match="no valid cache exists"):
            fetch_workbook("test_id")


def test_fetch_workbook_malformed_content_raises_validation_error(temp_cache_dir):
    with patch("requests.get", return_value=Mock(content=b"not a valid xlsx file")):
        with pytest.raises(WorkbookValidationError, match="Failed to load workbook"):
            fetch_workbook("test_id")
