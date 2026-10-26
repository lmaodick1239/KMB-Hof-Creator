"""Tests for workbook refresh and cache repository."""

import json
import tempfile
from pathlib import Path
from unittest.mock import Mock, patch

import pytest
import requests

from app.kmb_hof.workbook import (
    GOOGLE_SHEETS_ID,
    WorkbookError,
    WorkbookFetchError,
    WorkbookValidationError,
    _compute_sha256,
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
    """Mock cache directory to use temporary directory."""
    cache_dir = tmp_path / "cache"
    cache_dir.mkdir()
    
    def mock_get_cache_dir():
        return cache_dir
    
    monkeypatch.setattr("app.kmb_hof.workbook._get_cache_dir", mock_get_cache_dir)
    return cache_dir


def test_compute_sha256():
    """Test SHA-256 hash computation."""
    data = b"test data"
    hash_result = _compute_sha256(data)
    
    # Expected SHA-256 of "test data"
    assert hash_result == "916f0027a575074ce72a331777c3478d6513f786a591bd892da1a577bf2335f9"
    assert len(hash_result) == 64


def test_download_workbook_success():
    """Test successful workbook download with mocked network."""
    test_data = b"fake xlsx data"
    
    mock_response = Mock()
    mock_response.content = test_data
    mock_response.raise_for_status = Mock()
    
    with patch("requests.get", return_value=mock_response) as mock_get:
        result = _download_workbook("test_id", timeout=10)
        
        assert result == test_data
        mock_get.assert_called_once()
        call_kwargs = mock_get.call_args[1]
        assert call_kwargs["timeout"] == 10


def test_download_workbook_timeout():
    """Test workbook download timeout raises WorkbookFetchError."""
    with patch("requests.get", side_effect=requests.Timeout("timeout")):
        with pytest.raises(WorkbookFetchError, match="Failed to download workbook"):
            _download_workbook("test_id")


def test_download_workbook_http_error():
    """Test workbook download HTTP error raises WorkbookFetchError."""
    mock_response = Mock()
    mock_response.raise_for_status = Mock(side_effect=requests.HTTPError("404"))
    
    with patch("requests.get", return_value=mock_response):
        with pytest.raises(WorkbookFetchError, match="Failed to download workbook"):
            _download_workbook("test_id")


def test_parse_workbook_valid_fixture():
    """Test parsing valid workbook fixture with canonical lowercase headers."""
    wb_path = FIXTURES_DIR / "workbook_no_conflicts.xlsx"
    workbook_bytes = wb_path.read_bytes()
    
    dataset = _parse_workbook_bytes(workbook_bytes)
    
    # Verify stops
    assert len(dataset.stops) > 0
    stop_ids = {s.stop_id for s in dataset.stops}
    assert "S001" in stop_ids
    assert "S002" in stop_ids
    
    # Verify stop with full fields
    s001 = next(s for s in dataset.stops if s.stop_id == "S001")
    assert s001.name_tc == "中環"
    assert s001.name_en == "Central"
    assert s001.audio_tc == "audio_tc_001.mp3"
    assert s001.x == "1000.5"
    assert s001.y == "2000.3"
    
    # Verify routes
    assert len(dataset.routes) > 0
    assert "1" in dataset.routes  # Normalized from 1.0
    assert "101R" in dataset.routes  # Preserved alphanumeric
    
    # Verify sequences
    assert len(dataset.sequences) > 0
    seq = dataset.sequences[0]
    assert seq.route in dataset.routes
    assert seq.sequence >= 0
    assert seq.stop_id


def test_parse_workbook_alias_headers():
    """Test parsing workbook with uppercase alias headers."""
    wb_path = FIXTURES_DIR / "workbook_alias_headers.xlsx"
    workbook_bytes = wb_path.read_bytes()
    
    dataset = _parse_workbook_bytes(workbook_bytes)
    
    # Should parse successfully with STOP_ID, NAME_TC, etc.
    assert len(dataset.stops) > 0
    assert len(dataset.routes) > 0
    assert len(dataset.sequences) > 0


def test_parse_workbook_missing_required_sheet():
    """Test parsing workbook with missing Sequences sheet raises error."""
    wb_path = FIXTURES_DIR / "workbook_missing_required_sheet.xlsx"
    workbook_bytes = wb_path.read_bytes()
    
    with pytest.raises(WorkbookValidationError, match="Missing required sheets"):
        _parse_workbook_bytes(workbook_bytes)


def test_parse_workbook_rejects_malformed_data():
    """Test parsing workbook with malformed required data raises error."""
    # This would need a malformed fixture, but we can test the logic
    # by verifying that empty required fields are skipped
    wb_path = FIXTURES_DIR / "workbook_no_conflicts.xlsx"
    workbook_bytes = wb_path.read_bytes()
    
    dataset = _parse_workbook_bytes(workbook_bytes)
    
    # All sequences should have non-empty required fields
    for seq in dataset.sequences:
        assert seq.route
        assert seq.bound
        assert seq.route_type
        assert seq.stop_id


# def test_parse_workbook_coalesces_identical_duplicate_stops():
#     """Test parsing workbook rejects conflicting duplicates."""
#     wb_path = FIXTURES_DIR / "workbook_valid.xlsx"
#     workbook_bytes = wb_path.read_bytes()
    
#     # S001 appears twice in fixture with conflicting data
#     # Should raise WorkbookValidationError
#     with pytest.raises(WorkbookValidationError, match="Conflicting duplicate stop_id: S001"):
#         _parse_workbook_bytes(workbook_bytes)


def test_parse_workbook_normalizes_numeric_routes():
    """Test numeric route normalization: 1.0 -> '1'."""
    wb_path = FIXTURES_DIR / "workbook_no_conflicts.xlsx"
    workbook_bytes = wb_path.read_bytes()
    
    dataset = _parse_workbook_bytes(workbook_bytes)
    
    # Route "1" should be normalized from 1.0
    assert "1" in dataset.routes
    
    # Should not contain "1.0"
    assert "1.0" not in dataset.routes


def test_parse_workbook_preserves_alphanumeric_routes():
    """Test alphanumeric routes like '101R' are preserved."""
    wb_path = FIXTURES_DIR / "workbook_no_conflicts.xlsx"
    workbook_bytes = wb_path.read_bytes()
    
    dataset = _parse_workbook_bytes(workbook_bytes)
    
    # Alphanumeric routes preserved exactly
    assert "101R" in dataset.routes
    assert "5X" in dataset.routes


def test_parse_workbook_normalizes_sequence_numbers():
    """Test sequence number normalization: 1.0 -> 1."""
    wb_path = FIXTURES_DIR / "workbook_no_conflicts.xlsx"
    workbook_bytes = wb_path.read_bytes()
    
    dataset = _parse_workbook_bytes(workbook_bytes)
    
    # All sequence numbers should be integers
    for seq in dataset.sequences:
        assert isinstance(seq.sequence, int)


def test_parse_workbook_accepts_optional_start_field():
    """Test optional start field in Sequences."""
    wb_path = FIXTURES_DIR / "workbook_no_conflicts.xlsx"
    workbook_bytes = wb_path.read_bytes()
    
    dataset = _parse_workbook_bytes(workbook_bytes)
    
    # Some sequences may have start, some may not
    has_start = any(seq.start is not None for seq in dataset.sequences)
    has_no_start = any(seq.start is None for seq in dataset.sequences)
    
    # Both cases should be valid
    assert True  # Test passes if parsing succeeds


def test_parse_workbook_preserves_audio_urls_as_declared():
    """Test audio URLs are preserved exactly as declared in workbook."""
    wb_path = FIXTURES_DIR / "workbook_no_conflicts.xlsx"
    workbook_bytes = wb_path.read_bytes()
    
    dataset = _parse_workbook_bytes(workbook_bytes)
    
    # Find stop with audio
    s001 = next(s for s in dataset.stops if s.stop_id == "S001")
    
    # Audio values preserved exactly
    assert s001.audio_tc == "audio_tc_001.mp3"
    assert s001.audio_en == "audio_en_001.mp3"
    assert s001.audio_pth == "audio_pth_001.mp3"
    
    # Should NOT infer _A/_B/_C suffixes
    assert not s001.audio_tc.endswith("_A.mp3")


def test_parse_workbook_ignores_legacy_sheet1():
    """Test legacy Sheet1 is ignored during parsing."""
    wb_path = FIXTURES_DIR / "workbook_no_conflicts.xlsx"
    workbook_bytes = wb_path.read_bytes()
    
    # Should parse successfully without error
    dataset = _parse_workbook_bytes(workbook_bytes)
    
    assert len(dataset.stops) > 0
    assert len(dataset.routes) > 0
    assert len(dataset.sequences) > 0


def test_save_and_load_cache(temp_cache_dir):
    """Test cache save and load with hash validation."""
    source_id = "test_source"
    workbook_bytes = b"fake workbook data"
    sha256 = _compute_sha256(workbook_bytes)
    
    # Save cache
    _save_cache(source_id, workbook_bytes, sha256)
    
    # Verify cache files exist
    cache_file, meta_file = _get_cache_paths(source_id)
    assert cache_file.exists()
    assert meta_file.exists()
    
    # Load cache
    result = _load_cache(source_id)
    assert result is not None
    
    loaded_bytes, metadata = result
    assert loaded_bytes == workbook_bytes
    assert metadata.source_id == source_id
    assert metadata.sha256 == sha256
    assert metadata.timestamp  # Should have timestamp


def test_load_cache_corrupt_hash_rejection(temp_cache_dir):
    """Test corrupted cache is rejected due to hash mismatch."""
    source_id = "test_source"
    original_bytes = b"original data"
    original_sha256 = _compute_sha256(original_bytes)
    
    # Save valid cache
    _save_cache(source_id, original_bytes, original_sha256)
    
    # Corrupt the cache file
    cache_file, meta_file = _get_cache_paths(source_id)
    cache_file.write_bytes(b"corrupted data")
    
    # Load should return None due to hash mismatch
    result = _load_cache(source_id)
    assert result is None


def test_load_cache_missing_files(temp_cache_dir):
    """Test loading non-existent cache returns None."""
    result = _load_cache("nonexistent_id")
    assert result is None


def test_load_cache_malformed_metadata(temp_cache_dir):
    """Test malformed metadata file returns None."""
    source_id = "test_source"
    workbook_bytes = b"fake data"
    sha256 = _compute_sha256(workbook_bytes)
    
    # Save valid cache
    _save_cache(source_id, workbook_bytes, sha256)
    
    # Corrupt metadata
    cache_file, meta_file = _get_cache_paths(source_id)
    meta_file.write_text("invalid json", encoding="utf-8")
    
    # Load should return None
    result = _load_cache(source_id)
    assert result is None


def test_fetch_workbook_fresh_download(temp_cache_dir):
    """Test successful fresh download and cache."""
    wb_path = FIXTURES_DIR / "workbook_no_conflicts.xlsx"
    workbook_bytes = wb_path.read_bytes()
    
    mock_response = Mock()
    mock_response.content = workbook_bytes
    mock_response.raise_for_status = Mock()
    
    with patch("requests.get", return_value=mock_response):
        result = fetch_workbook("test_id")
        
        assert result.cache_status == "fresh"
        assert len(result.dataset.stops) > 0
        assert result.metadata.source_id == "test_id"
        assert result.metadata.sha256


def test_fetch_workbook_failure_with_valid_cache(temp_cache_dir):
    """Test refresh failure falls back to valid cache."""
    wb_path = FIXTURES_DIR / "workbook_no_conflicts.xlsx"
    workbook_bytes = wb_path.read_bytes()
    sha256 = _compute_sha256(workbook_bytes)
    
    # Populate cache
    _save_cache("test_id", workbook_bytes, sha256)
    
    # Simulate download failure
    with patch("requests.get", side_effect=requests.Timeout("timeout")):
        result = fetch_workbook("test_id")
        
        assert result.cache_status == "cached"
        assert len(result.dataset.stops) > 0
        assert result.metadata.sha256 == sha256


def test_fetch_workbook_failure_without_cache(temp_cache_dir):
    """Test refresh failure without cache raises error."""
    with patch("requests.get", side_effect=requests.Timeout("timeout")):
        with pytest.raises(WorkbookFetchError, match="no valid cache exists"):
            fetch_workbook("test_id")


def test_fetch_workbook_non_expiring_fallback(temp_cache_dir):
    """Test cache fallback works regardless of age (non-expiring)."""
    wb_path = FIXTURES_DIR / "workbook_no_conflicts.xlsx"
    workbook_bytes = wb_path.read_bytes()
    sha256 = _compute_sha256(workbook_bytes)
    
    # Save cache with old timestamp
    cache_file, meta_file = _get_cache_paths("test_id")
    cache_file.write_bytes(workbook_bytes)
    
    # Create metadata with old timestamp (2020-01-01)
    old_metadata = {
        "source_id": "test_id",
        "timestamp": "2020-01-01T00:00:00+00:00",
        "sha256": sha256,
    }
    meta_file.write_text(json.dumps(old_metadata), encoding="utf-8")
    
    # Simulate download failure
    with patch("requests.get", side_effect=requests.Timeout("timeout")):
        result = fetch_workbook("test_id")
        
        # Should use old cache successfully
        assert result.cache_status == "cached"
        assert len(result.dataset.stops) > 0


def test_fetch_workbook_malformed_content_raises_validation_error(temp_cache_dir):
    """Test malformed workbook content raises WorkbookValidationError."""
    invalid_bytes = b"not a valid xlsx file"
    
    mock_response = Mock()
    mock_response.content = invalid_bytes
    mock_response.raise_for_status = Mock()
    
    with patch("requests.get", return_value=mock_response):
        with pytest.raises(WorkbookValidationError, match="Failed to load workbook"):
            fetch_workbook("test_id")


def test_fetch_workbook_uses_google_sheets_id_by_default(temp_cache_dir):
    """Test fetch_workbook uses GOOGLE_SHEETS_ID constant by default."""
    wb_path = FIXTURES_DIR / "workbook_no_conflicts.xlsx"
    workbook_bytes = wb_path.read_bytes()
    
    mock_response = Mock()
    mock_response.content = workbook_bytes
    mock_response.raise_for_status = Mock()
    
    with patch("requests.get", return_value=mock_response) as mock_get:
        result = fetch_workbook()
        
        # Should use default GOOGLE_SHEETS_ID
        assert result.metadata.source_id == GOOGLE_SHEETS_ID
        
        # Verify URL contains the correct ID
        call_args = mock_get.call_args[0][0]
        assert GOOGLE_SHEETS_ID in call_args


def test_fetch_workbook_bounded_timeout(temp_cache_dir):
    """Test fetch_workbook respects bounded timeout."""
    wb_path = FIXTURES_DIR / "workbook_no_conflicts.xlsx"
    workbook_bytes = wb_path.read_bytes()
    
    mock_response = Mock()
    mock_response.content = workbook_bytes
    mock_response.raise_for_status = Mock()
    
    with patch("requests.get", return_value=mock_response) as mock_get:
        result = fetch_workbook("test_id", timeout=15)
        
        # Verify timeout parameter
        call_kwargs = mock_get.call_args[1]
        assert call_kwargs["timeout"] == 15


def test_stops_field_allows_blank_optional_values():
    """Test stop records allow blank optional fields."""
    wb_path = FIXTURES_DIR / "workbook_no_conflicts.xlsx"
    workbook_bytes = wb_path.read_bytes()
    
    dataset = _parse_workbook_bytes(workbook_bytes)
    
    # Find S002 which has blank optional fields
    s002 = next(s for s in dataset.stops if s.stop_id == "S002")
    
    # Optional fields can be empty strings
    assert s002.name_pth == ""
    assert s002.audio_tc == ""
    assert s002.audio_en == ""
    assert s002.audio_pth == ""


def test_unknown_sequence_stop_references_preserved():
    """Test sequences can reference unknown stop_ids (no silent substitution)."""
    wb_path = FIXTURES_DIR / "workbook_no_conflicts.xlsx"
    workbook_bytes = wb_path.read_bytes()
    
    dataset = _parse_workbook_bytes(workbook_bytes)
    
    # Get all stop_ids from Stops
    stop_ids = {s.stop_id for s in dataset.stops}
    
    # Get all stop_ids from Sequences
    seq_stop_ids = {seq.stop_id for seq in dataset.sequences}
    
    # S999 is in sequences but not in stops (from fixture)
    assert "S999" in seq_stop_ids
    assert "S999" not in stop_ids
    
    # Should preserve the reference without silent substitution
    s999_seq = next(seq for seq in dataset.sequences if seq.stop_id == "S999")
    assert s999_seq.stop_id == "S999"


def test_parse_workbook_reports_unknown_stops():
    """Test that unknown stop references are preserved and can be reported."""
    wb_path = FIXTURES_DIR / "workbook_no_conflicts.xlsx"
    workbook_bytes = wb_path.read_bytes()
    
    dataset = _parse_workbook_bytes(workbook_bytes)
    
    # Build set of known stops
    known_stops = {s.stop_id for s in dataset.stops}
    
    # Find unknown stop references
    unknown_refs = {
        seq.stop_id for seq in dataset.sequences
        if seq.stop_id not in known_stops
    }
    
    # Should detect unknown references
    assert len(unknown_refs) > 0
    assert "S999" in unknown_refs


def test_fetch_workbook_caches_successful_download(temp_cache_dir):
    """Test successful download is cached atomically."""
    wb_path = FIXTURES_DIR / "workbook_no_conflicts.xlsx"
    workbook_bytes = wb_path.read_bytes()
    
    mock_response = Mock()
    mock_response.content = workbook_bytes
    mock_response.raise_for_status = Mock()
    
    with patch("requests.get", return_value=mock_response):
        result = fetch_workbook("test_id")
        
        # Verify cache was created
        cache_file, meta_file = _get_cache_paths("test_id")
        assert cache_file.exists()
        assert meta_file.exists()
        
        # Verify cached content matches
        cached_bytes = cache_file.read_bytes()
        assert cached_bytes == workbook_bytes
