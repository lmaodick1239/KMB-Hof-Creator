"""Tests for terminus data loading and validation."""

import json
import tempfile
from pathlib import Path

import pytest

from app.kmb_hof.models import TerminusRecord
from app.kmb_hof.termini import TerminusError, load_termini


class TestLoadTermini:
    """Test terminus data loading."""
    
    def test_load_packaged_termini(self):
        """Load packaged terminus data successfully."""
        records = load_termini(validate_assets=False)
        
        assert isinstance(records, tuple)
        assert len(records) > 0
        assert all(isinstance(r, TerminusRecord) for r in records)
    
    def test_load_custom_path(self):
        """Load terminus data from custom path."""
        fixture_path = Path(__file__).parent / "fixtures" / "termini_minimal.json"
        records = load_termini(data_path=fixture_path, validate_assets=False)
        
        assert len(records) == 2
        assert records[0].code == "TEST-A"
        assert records[0].route == "1"
        assert records[0].destination == "Terminus A"
        assert records[0].busfull == "Terminus A (Full)"
        assert records[0].flip_pages == ()
        
        assert records[1].code == "TEST-B"
        assert records[1].destination == "Terminus B"
        assert records[1].busfull == ""
    
    def test_all_required_fields_present(self):
        """All records have code, route, and destination."""
        records = load_termini(validate_assets=False)
        
        for record in records:
            assert record.code
            assert record.route
            assert record.destination
    
    def test_no_duplicate_codes(self):
        """No duplicate terminus codes in packaged data."""
        records = load_termini(validate_assets=False)
        
        codes = [r.code for r in records]
        assert len(codes) == len(set(codes))


class TestMalformedJSON:
    """Test malformed JSON handling."""
    
    def test_invalid_json_syntax(self, tmp_path):
        """Reject malformed JSON syntax."""
        data_file = tmp_path / "invalid.json"
        data_file.write_text("{ invalid json }", encoding="utf-8")
        
        with pytest.raises(TerminusError, match="Malformed JSON"):
            load_termini(data_path=data_file)
    
    def test_json_not_array(self, tmp_path):
        """Reject JSON that is not an array."""
        data_file = tmp_path / "not_array.json"
        data_file.write_text('{"code": "test"}', encoding="utf-8")
        
        with pytest.raises(TerminusError, match="must be a JSON array"):
            load_termini(data_path=data_file)
    
    def test_record_not_object(self, tmp_path):
        """Reject records that are not objects."""
        data_file = tmp_path / "not_object.json"
        data_file.write_text('["string", 123]', encoding="utf-8")
        
        with pytest.raises(TerminusError, match="must be a JSON object"):
            load_termini(data_path=data_file)
    
    def test_file_not_found(self, tmp_path):
        """Raise error when file does not exist."""
        nonexistent = tmp_path / "nonexistent.json"
        
        with pytest.raises(TerminusError, match="not found"):
            load_termini(data_path=nonexistent)


class TestRequiredFields:
    """Test required field validation."""
    
    def test_missing_code(self, tmp_path):
        """Reject record missing 'code' field."""
        data_file = tmp_path / "missing_code.json"
        data = [{"route": "1", "destination": "Test"}]
        data_file.write_text(json.dumps(data), encoding="utf-8")
        
        with pytest.raises(TerminusError, match="missing required field.*code"):
            load_termini(data_path=data_file)
    
    def test_missing_route(self, tmp_path):
        """Reject record missing 'route' field."""
        data_file = tmp_path / "missing_route.json"
        data = [{"code": "TEST", "destination": "Test"}]
        data_file.write_text(json.dumps(data), encoding="utf-8")
        
        with pytest.raises(TerminusError, match="missing required field.*route"):
            load_termini(data_path=data_file)
    
    def test_missing_destination(self, tmp_path):
        """Reject record missing 'destination' field."""
        data_file = tmp_path / "missing_dest.json"
        data = [{"code": "TEST", "route": "1"}]
        data_file.write_text(json.dumps(data), encoding="utf-8")
        
        with pytest.raises(TerminusError, match="missing required field.*destination"):
            load_termini(data_path=data_file)
    
    def test_empty_code(self, tmp_path):
        """Reject record with empty code."""
        data_file = tmp_path / "empty_code.json"
        data = [{"code": "", "route": "1", "destination": "Test"}]
        data_file.write_text(json.dumps(data), encoding="utf-8")
        
        with pytest.raises(TerminusError, match="'code' must be a non-empty string"):
            load_termini(data_path=data_file)
    
    def test_empty_route(self, tmp_path):
        """Reject record with empty route."""
        data_file = tmp_path / "empty_route.json"
        data = [{"code": "TEST", "route": "", "destination": "Test"}]
        data_file.write_text(json.dumps(data), encoding="utf-8")
        
        with pytest.raises(TerminusError, match="'route' must be a non-empty string"):
            load_termini(data_path=data_file)
    
    def test_empty_destination(self, tmp_path):
        """Reject record with empty destination."""
        data_file = tmp_path / "empty_dest.json"
        data = [{"code": "TEST", "route": "1", "destination": ""}]
        data_file.write_text(json.dumps(data), encoding="utf-8")
        
        with pytest.raises(TerminusError, match="'destination' must be a non-empty string"):
            load_termini(data_path=data_file)
    
    def test_whitespace_only_fields(self, tmp_path):
        """Reject records with whitespace-only required fields."""
        data_file = tmp_path / "whitespace.json"
        data = [{"code": "  ", "route": "1", "destination": "Test"}]
        data_file.write_text(json.dumps(data), encoding="utf-8")
        
        with pytest.raises(TerminusError, match="'code' must be a non-empty string"):
            load_termini(data_path=data_file)


class TestDuplicateCodes:
    """Test duplicate code detection."""
    
    def test_duplicate_code_rejected(self, tmp_path):
        """Reject duplicate terminus codes."""
        data_file = tmp_path / "duplicate.json"
        data = [
            {"code": "TEST", "route": "1", "destination": "A"},
            {"code": "TEST", "route": "2", "destination": "B"}
        ]
        data_file.write_text(json.dumps(data), encoding="utf-8")
        
        with pytest.raises(TerminusError, match="Duplicate terminus code: TEST"):
            load_termini(data_path=data_file)
    
    def test_unique_codes_accepted(self, tmp_path):
        """Accept records with unique codes."""
        data_file = tmp_path / "unique.json"
        data = [
            {"code": "TEST-1", "route": "1", "destination": "A"},
            {"code": "TEST-2", "route": "1", "destination": "B"}
        ]
        data_file.write_text(json.dumps(data), encoding="utf-8")
        
        records = load_termini(data_path=data_file, validate_assets=False)
        assert len(records) == 2


class TestOptionalFields:
    """Test optional field handling."""
    
    def test_busfull_optional(self, tmp_path):
        """'busfull' field is optional."""
        data_file = tmp_path / "no_busfull.json"
        data = [{"code": "TEST", "route": "1", "destination": "Test"}]
        data_file.write_text(json.dumps(data), encoding="utf-8")
        
        records = load_termini(data_path=data_file, validate_assets=False)
        assert records[0].busfull == ""
    
    def test_busfull_empty_string(self, tmp_path):
        """'busfull' can be empty string."""
        data_file = tmp_path / "empty_busfull.json"
        data = [{"code": "TEST", "route": "1", "destination": "Test", "busfull": ""}]
        data_file.write_text(json.dumps(data), encoding="utf-8")
        
        records = load_termini(data_path=data_file, validate_assets=False)
        assert records[0].busfull == ""
    
    def test_flip_pages_optional(self, tmp_path):
        """'flip_pages' field is optional."""
        data_file = tmp_path / "no_flip.json"
        data = [{"code": "TEST", "route": "1", "destination": "Test"}]
        data_file.write_text(json.dumps(data), encoding="utf-8")
        
        records = load_termini(data_path=data_file, validate_assets=False)
        assert records[0].flip_pages == ()
    
    def test_flip_pages_empty_array(self, tmp_path):
        """'flip_pages' can be empty array."""
        data_file = tmp_path / "empty_flip.json"
        data = [{"code": "TEST", "route": "1", "destination": "Test", "flip_pages": []}]
        data_file.write_text(json.dumps(data), encoding="utf-8")
        
        records = load_termini(data_path=data_file, validate_assets=False)
        assert records[0].flip_pages == ()
    
    def test_busfull_wrong_type(self, tmp_path):
        """Reject 'busfull' with wrong type."""
        data_file = tmp_path / "busfull_type.json"
        data = [{"code": "TEST", "route": "1", "destination": "Test", "busfull": 123}]
        data_file.write_text(json.dumps(data), encoding="utf-8")
        
        with pytest.raises(TerminusError, match="'busfull' must be a string"):
            load_termini(data_path=data_file)
    
    def test_flip_pages_wrong_type(self, tmp_path):
        """Reject 'flip_pages' with wrong type."""
        data_file = tmp_path / "flip_type.json"
        data = [{"code": "TEST", "route": "1", "destination": "Test", "flip_pages": "string"}]
        data_file.write_text(json.dumps(data), encoding="utf-8")
        
        with pytest.raises(TerminusError, match="'flip_pages' must be an array"):
            load_termini(data_path=data_file)


class TestFlipPageValidation:
    """Test flip page path validation."""
    
    def test_flip_pages_relative_paths(self, tmp_path):
        """Accept relative flip page paths."""
        data_file = tmp_path / "flip_rel.json"
        data = [{
            "code": "TEST",
            "route": "1",
            "destination": "Test",
            "flip_pages": ["flip/page1.bmp", "flip/page2.bmp"]
        }]
        data_file.write_text(json.dumps(data), encoding="utf-8")
        
        records = load_termini(data_path=data_file, validate_assets=False)
        assert records[0].flip_pages == ("flip/page1.bmp", "flip/page2.bmp")
    
    def test_path_traversal_rejected(self, tmp_path):
        """Reject paths with path traversal."""
        data_file = tmp_path / "traversal.json"
        data = [{
            "code": "TEST",
            "route": "1",
            "destination": "Test",
            "flip_pages": ["../etc/passwd"]
        }]
        data_file.write_text(json.dumps(data), encoding="utf-8")
        
        with pytest.raises(TerminusError, match="contains path traversal"):
            load_termini(data_path=data_file)
    
    def test_absolute_path_rejected(self, tmp_path):
        """Reject absolute paths."""
        data_file = tmp_path / "absolute.json"
        data = [{
            "code": "TEST",
            "route": "1",
            "destination": "Test",
            "flip_pages": ["/tmp/file.bmp"]
        }]
        data_file.write_text(json.dumps(data), encoding="utf-8")
        
        with pytest.raises(TerminusError, match="must be relative"):
            load_termini(data_path=data_file)
    
    def test_flip_page_not_string(self, tmp_path):
        """Reject flip page that is not a string."""
        data_file = tmp_path / "flip_not_str.json"
        data = [{
            "code": "TEST",
            "route": "1",
            "destination": "Test",
            "flip_pages": [123, "valid.bmp"]
        }]
        data_file.write_text(json.dumps(data), encoding="utf-8")
        
        with pytest.raises(TerminusError, match="flip_pages\\[0\\] must be a string"):
            load_termini(data_path=data_file)


class TestAssetValidation:
    """Test flip page asset existence validation."""
    
    def test_missing_asset_rejected_when_validation_enabled(self, tmp_path):
        """Reject missing flip page assets when validation is enabled."""
        data_file = tmp_path / "data.json"
        asset_root = tmp_path / "assets"
        asset_root.mkdir()
        
        data = [{
            "code": "TEST",
            "route": "1",
            "destination": "Test",
            "flip_pages": ["flip/missing.bmp"]
        }]
        data_file.write_text(json.dumps(data), encoding="utf-8")
        
        with pytest.raises(TerminusError, match="not found"):
            load_termini(data_path=data_file, asset_root=asset_root, validate_assets=True)
    
    def test_missing_asset_allowed_when_validation_disabled(self, tmp_path):
        """Allow missing assets when validation is disabled."""
        data_file = tmp_path / "data.json"
        
        data = [{
            "code": "TEST",
            "route": "1",
            "destination": "Test",
            "flip_pages": ["flip/missing.bmp"]
        }]
        data_file.write_text(json.dumps(data), encoding="utf-8")
        
        records = load_termini(data_path=data_file, validate_assets=False)
        assert records[0].flip_pages == ("flip/missing.bmp",)
    
    def test_existing_asset_accepted(self, tmp_path):
        """Accept existing flip page assets."""
        data_file = tmp_path / "data.json"
        asset_root = tmp_path / "assets"
        asset_root.mkdir()
        flip_dir = asset_root / "flip"
        flip_dir.mkdir()
        flip_file = flip_dir / "page1.bmp"
        flip_file.write_bytes(b"BMP")
        
        data = [{
            "code": "TEST",
            "route": "1",
            "destination": "Test",
            "flip_pages": ["flip/page1.bmp"]
        }]
        data_file.write_text(json.dumps(data), encoding="utf-8")
        
        records = load_termini(data_path=data_file, asset_root=asset_root, validate_assets=True)
        assert records[0].flip_pages == ("flip/page1.bmp",)
    
    def test_directory_instead_of_file_rejected(self, tmp_path):
        """Reject flip page path that points to directory."""
        data_file = tmp_path / "data.json"
        asset_root = tmp_path / "assets"
        asset_root.mkdir()
        flip_dir = asset_root / "flip"
        flip_dir.mkdir()
        
        data = [{
            "code": "TEST",
            "route": "1",
            "destination": "Test",
            "flip_pages": ["flip"]
        }]
        data_file.write_text(json.dumps(data), encoding="utf-8")
        
        with pytest.raises(TerminusError, match="is not a file"):
            load_termini(data_path=data_file, asset_root=asset_root, validate_assets=True)
    
    def test_no_asset_root_skips_validation(self, tmp_path):
        """Skip asset validation when asset_root is None."""
        data_file = tmp_path / "data.json"
        
        data = [{
            "code": "TEST",
            "route": "1",
            "destination": "Test",
            "flip_pages": ["flip/missing.bmp"]
        }]
        data_file.write_text(json.dumps(data), encoding="utf-8")
        
        records = load_termini(data_path=data_file, asset_root=None, validate_assets=True)
        assert records[0].flip_pages == ("flip/missing.bmp",)


class TestComplexScenarios:
    """Test complex real-world scenarios."""
    
    def test_multiple_routes_same_destination(self, tmp_path):
        """Multiple routes can share same destination name."""
        data_file = tmp_path / "data.json"
        data = [
            {"code": "1-OLY", "route": "1", "destination": "Olympic"},
            {"code": "2-OLY", "route": "2", "destination": "Olympic"}
        ]
        data_file.write_text(json.dumps(data), encoding="utf-8")
        
        records = load_termini(data_path=data_file, validate_assets=False)
        assert len(records) == 2
        assert records[0].destination == records[1].destination
    
    def test_route_with_multiple_termini(self, tmp_path):
        """Single route can have multiple terminus codes."""
        data_file = tmp_path / "data.json"
        data = [
            {"code": "6W-A", "route": "6W", "destination": "Terminus A"},
            {"code": "6W-B", "route": "6W", "destination": "Terminus B"}
        ]
        data_file.write_text(json.dumps(data), encoding="utf-8")
        
        records = load_termini(data_path=data_file, validate_assets=False)
        assert len(records) == 2
        assert records[0].route == records[1].route
    
    def test_chinese_characters_in_fields(self, tmp_path):
        """Accept Chinese characters in text fields."""
        data_file = tmp_path / "data.json"
        data = [{
            "code": "TEST-中文",
            "route": "1",
            "destination": "奧海城",
            "busfull": "奧海城 (滿)"
        }]
        data_file.write_text(json.dumps(data), encoding="utf-8")
        
        records = load_termini(data_path=data_file, validate_assets=False)
        assert records[0].code == "TEST-中文"
        assert records[0].destination == "奧海城"
    
    def test_special_characters_in_paths(self, tmp_path):
        """Accept special characters in flip page paths."""
        data_file = tmp_path / "data.json"
        data = [{
            "code": "TEST",
            "route": "1",
            "destination": "Test",
            "flip_pages": ["flip/6W_OLY-SL_page_1.bmp", "flip/file-name_2.bmp"]
        }]
        data_file.write_text(json.dumps(data), encoding="utf-8")
        
        records = load_termini(data_path=data_file, validate_assets=False)
        assert len(records[0].flip_pages) == 2
    
    def test_large_dataset(self, tmp_path):
        """Handle large terminus dataset."""
        data_file = tmp_path / "data.json"
        data = [
            {
                "code": f"R{i:03d}-T{j}",
                "route": f"{i}",
                "destination": f"Terminus {j}"
            }
            for i in range(1, 101)
            for j in ["A", "B"]
        ]
        data_file.write_text(json.dumps(data), encoding="utf-8")
        
        records = load_termini(data_path=data_file, validate_assets=False)
        assert len(records) == 200


class TestPlatformCompatibility:
    """Test cross-platform path handling."""
    
    def test_forward_slashes_in_paths(self, tmp_path):
        """Forward slashes work on all platforms."""
        data_file = tmp_path / "data.json"
        data = [{
            "code": "TEST",
            "route": "1",
            "destination": "Test",
            "flip_pages": ["flip/subdir/page.bmp"]
        }]
        data_file.write_text(json.dumps(data), encoding="utf-8")
        
        records = load_termini(data_path=data_file, validate_assets=False)
        assert records[0].flip_pages == ("flip/subdir/page.bmp",)
    
    def test_windows_style_path_rejected(self, tmp_path):
        """Reject Windows absolute paths."""
        data_file = tmp_path / "data.json"
        data = [{
            "code": "TEST",
            "route": "1",
            "destination": "Test",
            "flip_pages": ["C:\\temp\\file.bmp"]
        }]
        data_file.write_text(json.dumps(data), encoding="utf-8")
        
        with pytest.raises(TerminusError, match="must be relative"):
            load_termini(data_path=data_file)
