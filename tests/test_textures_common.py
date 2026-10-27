"""Tests for texture common utilities."""

import tempfile
from pathlib import Path

import pytest

from app.kmb_hof.textures.common import (
    AssetValidationError,
    InvalidNameError,
    build_generator_input,
    check_font_assets,
    check_template_assets,
    normalize_output_name,
)


# Test fixtures
FIXTURES_DIR = Path(__file__).parent / "fixtures" / "test_assets"


def test_normalize_output_name_basic():
    """Test basic output name normalization."""
    result = normalize_output_name("Central Station")
    assert result == "Central Station"


def test_normalize_output_name_marker_separators():
    """Test normalization removes marker separators."""
    result = normalize_output_name("Central@Station|North~East")
    assert result == "Central Station North East"


def test_normalize_output_name_english_omsi_markers():
    assert normalize_output_name("Central|Station~East") == "Central Station East"


def test_normalize_output_name_special_chars():
    """Test normalization removes special characters."""
    result = normalize_output_name("Central/Station-East")
    assert result == "Central Station East"


def test_normalize_output_name_collapse_whitespace():
    """Test normalization collapses repeated whitespace."""
    result = normalize_output_name("Central    Station")
    assert result == "Central Station"


def test_normalize_output_name_strip_edges():
    """Test normalization strips leading/trailing spaces."""
    result = normalize_output_name("  Central Station  ")
    assert result == "Central Station"


def test_normalize_output_name_empty():
    """Test empty string raises error."""
    with pytest.raises(InvalidNameError, match="Empty text"):
        normalize_output_name("")


def test_normalize_output_name_whitespace_only():
    """Test whitespace-only string raises error."""
    with pytest.raises(InvalidNameError, match="Empty text"):
        normalize_output_name("   ")


def test_normalize_output_name_becomes_empty():
    """Test string that normalizes to empty raises error."""
    with pytest.raises(InvalidNameError, match="Normalized text is empty"):
        normalize_output_name("@|~")


def test_normalize_output_name_reserved_con():
    """Test reserved name CON raises error."""
    with pytest.raises(InvalidNameError, match="Reserved filename"):
        normalize_output_name("CON")


def test_normalize_output_name_reserved_com1():
    """Test reserved name COM1 raises error."""
    with pytest.raises(InvalidNameError, match="Reserved filename"):
        normalize_output_name("COM1")


def test_normalize_output_name_reserved_case_insensitive():
    """Test reserved names are case-insensitive."""
    with pytest.raises(InvalidNameError, match="Reserved filename"):
        normalize_output_name("con")


def test_normalize_output_name_traversal():
    """Test path traversal rejected."""
    with pytest.raises(InvalidNameError, match="Unsafe filename"):
        normalize_output_name("Central/../Station")


def test_check_font_assets_missing():
    """Test font asset check fails when fonts missing."""
    with tempfile.TemporaryDirectory() as tmpdir:
        asset_root = Path(tmpdir)
        
        with pytest.raises(AssetValidationError, match="Required font assets missing"):
            check_font_assets(asset_root)


def test_check_font_assets_invalid_font():
    """Test font asset check fails when fonts unreadable."""
    # Stub fonts in fixtures are not valid TTF files
    asset_root = FIXTURES_DIR
    
    with pytest.raises(AssetValidationError, match="Font asset unreadable"):
        check_font_assets(asset_root)


def test_check_template_assets_missing():
    """Test template asset check fails when templates missing."""
    with tempfile.TemporaryDirectory() as tmpdir:
        asset_root = Path(tmpdir)
        
        with pytest.raises(AssetValidationError, match="Required template assets missing"):
            check_template_assets(asset_root)


def test_check_template_assets_exists():
    """Test template asset check succeeds when templates exist."""
    asset_root = FIXTURES_DIR
    
    templates = check_template_assets(asset_root)
    
    assert templates.led_pixel.exists()
    assert templates.dpip_rail.exists()
    assert templates.dpip_3stop_blank.exists()
    assert templates.dpip_5stop_base.exists()
    assert templates.dpip_5stop_end.exists()


def test_build_generator_input_basic():
    """Test building generator input from stop data."""
    result = build_generator_input(
        stop_id="S001",
        name_tc="中環",
        name_en="Central Station",
    )
    
    assert result.base_name == "Central Station"
    assert result.name_tc == "中環"
    assert result.name_en == "Central Station"
    assert result.output_name_stem == "Central Station"


def test_build_generator_input_empty_english_fallback():
    """Test generator input falls back to stop_id when English empty."""
    result = build_generator_input(
        stop_id="S001",
        name_tc="中環",
        name_en="",
    )
    
    assert result.base_name == "S001"
    assert result.output_name_stem == "S001"


def test_build_generator_input_normalizes_markers():
    """Test generator input normalizes marker separators."""
    result = build_generator_input(
        stop_id="S001",
        name_tc="中環@西環",
        name_en="Central@Western",
    )
    
    assert result.output_name_stem == "Central Western"
