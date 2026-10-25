"""Tests for LED texture generation."""

import tempfile
from pathlib import Path

import pytest

from app.kmb_hof.textures.common import AssetValidationError, check_font_assets, check_template_assets
from app.kmb_hof.textures.led import (
    _build_6w_pages,
    _build_8w_pages,
    _parse_marker_encoding,
    generate_led6_item,
    generate_led8_item,
)


# Test fixtures
FIXTURES_DIR = Path(__file__).parent / "fixtures" / "test_assets"


def test_parse_marker_encoding_no_prefix():
    """Test marker parsing with no prefix."""
    page_count, w8w6_different = _parse_marker_encoding("Central", "中環")
    assert page_count == 1
    assert w8w6_different is False


def test_parse_marker_encoding_autoskip():
    """Test marker parsing with autoskip prefix."""
    page_count, w8w6_different = _parse_marker_encoding("_Central", "中環")
    assert page_count == 1
    assert w8w6_different is False


def test_parse_marker_encoding_two_pages():
    """Test marker parsing with two-page prefix."""
    page_count, w8w6_different = _parse_marker_encoding("!Central", "中環@西環")
    assert page_count == 2
    assert w8w6_different is False


def test_parse_marker_encoding_three_pages():
    """Test marker parsing with three-page prefix."""
    page_count, w8w6_different = _parse_marker_encoding("!!Central", "中環@西環@北環")
    assert page_count == 3
    assert w8w6_different is False


def test_parse_marker_encoding_two_pages_different():
    """Test marker parsing with two-page different layout."""
    page_count, w8w6_different = _parse_marker_encoding("~Central", "中環@西環")
    assert page_count == 2
    assert w8w6_different is True


def test_parse_marker_encoding_three_pages_different():
    """Test marker parsing with three-page different layout."""
    page_count, w8w6_different = _parse_marker_encoding("!~Central", "中環@西環@北環")
    assert page_count == 3
    assert w8w6_different is True


def test_parse_marker_encoding_autoskip_two_pages():
    """Test marker parsing with autoskip and two pages."""
    page_count, w8w6_different = _parse_marker_encoding("_!Central", "中環@西環")
    assert page_count == 2
    assert w8w6_different is False


def test_parse_marker_encoding_autoskip_three_pages_different():
    """Test marker parsing with autoskip and three-page different layout."""
    page_count, w8w6_different = _parse_marker_encoding("_!~Central", "中環@西環@北環")
    assert page_count == 3
    assert w8w6_different is True


def test_build_8w_pages_one_page():
    """Test building 8-word pages with one page."""
    pages = _build_8w_pages("中環", 1, False)
    assert pages == ["中環"]


def test_build_8w_pages_two_pages_same():
    """Test building 8-word pages with two pages, same layout."""
    pages = _build_8w_pages("中環@西環", 2, False)
    assert pages == ["中環", "西環"]


def test_build_8w_pages_three_pages_same():
    """Test building 8-word pages with three pages, same layout."""
    pages = _build_8w_pages("中環@西環@北環", 3, False)
    assert pages == ["中環", "西環", "北環"]


def test_build_8w_pages_two_pages_different():
    """Test building 8-word pages with two pages, different layout."""
    pages = _build_8w_pages("中環@西環", 2, True)
    assert pages == ["中環西環"]


def test_build_8w_pages_three_pages_different():
    """Test building 8-word pages with three pages, different layout."""
    pages = _build_8w_pages("中環@西環@北環", 3, True)
    assert pages == ["中環西環", "北環"]


def test_build_8w_pages_empty():
    """Test building 8-word pages with empty text."""
    pages = _build_8w_pages("", 1, False)
    assert pages == [""]


def test_build_8w_pages_normalizes_to_count():
    """Test building 8-word pages normalizes to expected count."""
    # Only 2 segments but 3 pages expected
    pages = _build_8w_pages("中環@西環", 3, False)
    assert pages == ["中環", "西環", ""]


def test_build_6w_pages_one_page():
    """Test building 6-word pages with one page."""
    pages = _build_6w_pages("中環", 1, False)
    assert pages == ["中環"]


def test_build_6w_pages_two_pages_same():
    """Test building 6-word pages with two pages, same layout."""
    pages = _build_6w_pages("中環@西環", 2, False)
    assert pages == ["中環", "西環"]


def test_build_6w_pages_two_pages_different():
    """Test building 6-word pages with two pages, different layout."""
    pages = _build_6w_pages("中環@西環", 2, True)
    assert pages == ["中環", "西環"]


def test_build_6w_pages_three_pages_different():
    """Test building 6-word pages with three pages, different layout."""
    pages = _build_6w_pages("中環@西環@北環", 3, True)
    assert pages == ["中環", "西環", "北環"]


def test_build_6w_pages_empty():
    """Test building 6-word pages with empty text."""
    pages = _build_6w_pages("", 1, False)
    assert pages == [""]


@pytest.mark.skipif(
    not (FIXTURES_DIR / "fonts" / "NewKailun_MingLiU.ttf").exists(),
    reason="Licensed font assets not available"
)
def test_generate_led8_item_requires_licensed_fonts():
    """Test LED8 generation requires licensed fonts."""
    with tempfile.TemporaryDirectory() as tmpdir:
        output_dir = Path(tmpdir) / "led8"
        
        # This will fail asset validation without licensed fonts
        with pytest.raises(AssetValidationError):
            fonts = check_font_assets(FIXTURES_DIR)
            templates = check_template_assets(FIXTURES_DIR)
            
            generate_led8_item(
                stop_name="Central",
                chi_text="中環",
                output_stem="Central",
                output_dir=output_dir,
                fonts=fonts,
                templates=templates,
            )


@pytest.mark.skipif(
    not (FIXTURES_DIR / "fonts" / "NewKailun_MingLiU.ttf").exists(),
    reason="Licensed font assets not available"
)
def test_generate_led6_item_requires_licensed_fonts():
    """Test LED6 generation requires licensed fonts."""
    with tempfile.TemporaryDirectory() as tmpdir:
        output_dir = Path(tmpdir) / "led6"
        
        # This will fail asset validation without licensed fonts
        with pytest.raises(AssetValidationError):
            fonts = check_font_assets(FIXTURES_DIR)
            templates = check_template_assets(FIXTURES_DIR)
            
            generate_led6_item(
                stop_name="Central",
                chi_text="中環",
                output_stem="Central",
                output_dir=output_dir,
                fonts=fonts,
                templates=templates,
            )


def test_template_assets_exist():
    """Test required template assets exist."""
    templates = check_template_assets(FIXTURES_DIR)
    
    assert templates.led_pixel.exists()
    assert templates.dpip_rail.exists()


def test_font_assets_fail_without_licensed_fonts():
    """Test font asset check fails without licensed fonts."""
    # Stub fonts in fixtures are not valid TTF files
    with pytest.raises(AssetValidationError, match="Font asset unreadable"):
        check_font_assets(FIXTURES_DIR)
