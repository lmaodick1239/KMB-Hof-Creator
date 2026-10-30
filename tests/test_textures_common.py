"""Tests for texture common utilities."""

import tempfile
from pathlib import Path

import pytest

from app.kmb_hof import naming
from app.kmb_hof.textures.common import (
    AssetValidationError,
    InvalidNameError,
    build_generator_input,
    check_font_assets,
    check_template_assets,
    normalize_output_name,
    safe_normalize_output_name,
)


# Test fixtures
FIXTURES_DIR = Path(__file__).parent / "fixtures" / "test_assets"


def test_normalize_output_name_basic():
    """The deprecated wrapper returns the identity verbatim (spec 3.3)."""
    assert normalize_output_name("Central Station") == "Central Station"


def test_normalize_output_name_is_asset_stem():
    """The wrapper is naming.asset_stem; it keeps leading codes and the tail."""
    for name in ("_!KWUN TONG TOWN CENTRE", "!!A B C!", "~31_PIT", "A/B", "Central/Station-East"):
        assert normalize_output_name(name) == naming.asset_stem(name)
    assert normalize_output_name("_!KWUN TONG TOWN CENTRE") == "_!KWUN TONG TOWN CENTRE"


def test_normalize_output_name_replaces_unsafe_characters():
    """Spec 3.3: / \\ : * ? " < > | and control chars become _; nothing else changes."""
    assert normalize_output_name("Central/Station-East") == "Central_Station-East"
    assert normalize_output_name('a\\b:c*d?e"f<g>h|i\x07j') == "a_b_c_d_e_f_g_h_i_j"
    assert normalize_output_name("Central    Station") == "Central    Station"
    assert normalize_output_name("  Central Station  ") == "  Central Station  "


@pytest.mark.parametrize("text", ["", "   ", "CON", "COM1", "con", "Central/../Station"])
def test_normalize_output_name_rejects_invalid(text):
    """Empty, blank, reserved device names and '..' yield no stem and raise."""
    with pytest.raises(InvalidNameError, match="Invalid output name"):
        normalize_output_name(text)


@pytest.mark.parametrize("text", ["", "   ", "CON", "con", "Central/../Station", "../../etc/passwd"])
def test_safe_normalize_output_name_falls_back(text):
    assert safe_normalize_output_name(text, "S001") == "S001"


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
    assert templates.dpip_long_route_base.exists()
    assert templates.dpip_long_color_base.exists()
    assert templates.dpip_long_dot.exists()
    assert templates.dpip_long_stop_head.exists()
    assert templates.dpip_long_stop_stop.exists()
    assert templates.dpip_long_stop_pass.exists()
    assert templates.dpip_long_stop_end.exists()
    assert templates.dpip_long_stop_row.exists()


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


def test_build_generator_input_stem_is_stop_identity_stem():
    """output_name_stem is stop_identity(...).asset_stem: page code, folded readable, tail."""
    result = build_generator_input(
        stop_id="S001",
        name_tc="中環|西環",
        name_en="Central|Western",
    )

    assert result.output_name_stem == "!Central Western"
    assert result.output_name_stem == naming.stop_identity("Central|Western", "中環|西環").asset_stem


def test_build_generator_input_markers_never_reach_stem():
    result = build_generator_input("S001", "中環@西環@北角", "Central@Western>North")

    assert result.output_name_stem == "!!Central Western North!"
    assert not set("@|~") & set(result.output_name_stem)
