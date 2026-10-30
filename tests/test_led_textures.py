"""Tests for LED texture generation."""

import tempfile
from pathlib import Path

import pytest
from PIL import ImageFont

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


def _fonts_are_valid() -> bool:
    """Check if font fixtures are valid (not stubs)."""
    try:
        font1 = FIXTURES_DIR / "fonts" / "NewKailun_MingLiU.ttf"
        font2 = FIXTURES_DIR / "fonts" / "MicrosoftJhengHei-Bold.ttf"
        if font1.exists() and font2.exists():
            ImageFont.truetype(str(font1), size=10)
            ImageFont.truetype(str(font2), size=10)
            return True
    except Exception:
        pass
    return False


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
                target_path=output_dir / "Central.bmp",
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
                target_path=output_dir / "Central.bmp",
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


@pytest.mark.skipif(
    not _fonts_are_valid(),
    reason="Licensed font assets not available"
)
def test_generate_led8_with_runtime_target_path():
    """Test LED8 generation uses planner-provided target path."""
    with tempfile.TemporaryDirectory() as tmpdir:
        project_root = Path(tmpdir)
        
        # Create runtime path structure (mon subdirectory)
        target_path = (
            project_root / "GX7767Electronics" / "GX7767_GPSHoilun" / "mon" / "Central Station.bmp"
        )
        
        fonts = check_font_assets(FIXTURES_DIR)
        templates = check_template_assets(FIXTURES_DIR)
        
        results = generate_led8_item(
            stop_name="Central",
            chi_text="中環",
            output_stem="Central Station",
            target_path=target_path,
            fonts=fonts,
            templates=templates,
        )
        
        # Verify file was created at runtime path
        assert len(results) > 0
        assert results[0].output_path == target_path
        assert target_path.exists()


@pytest.mark.skipif(
    not _fonts_are_valid(),
    reason="Licensed font assets not available"
)
def test_generate_led8_with_runtime_target_path_multipage():
    """Test LED8 multi-page generation with runtime paths and page suffixes."""
    with tempfile.TemporaryDirectory() as tmpdir:
        project_root = Path(tmpdir)
        
        # Base target path for multi-page item
        target_path = (
            project_root / "GX7767Electronics" / "GX7767_GPSHoilun" / "mon" / "Long Station.bmp"
        )
        
        fonts = check_font_assets(FIXTURES_DIR)
        templates = check_template_assets(FIXTURES_DIR)
        
        # Two-page marker
        results = generate_led8_item(
            stop_name="!Long Station",
            chi_text="長站@名稱",
            output_stem="Long Station",
            target_path=target_path,
            fonts=fonts,
            templates=templates,
        )
        
        # Verify both pages created with correct suffixes
        assert len(results) == 2
        assert results[0].output_path == target_path
        assert results[1].output_path == target_path.parent / "Long Station_2.bmp"
        assert target_path.exists()
        assert (target_path.parent / "Long Station_2.bmp").exists()


@pytest.mark.skipif(
    not _fonts_are_valid(),
    reason="Licensed font assets not available"
)
def test_generate_led8_with_runtime_target_path_tilde_marker():
    """Test LED8 generation preserves ~ marker in runtime path."""
    with tempfile.TemporaryDirectory() as tmpdir:
        project_root = Path(tmpdir)
        
        # Welcome message with ~ marker
        target_path = (
            project_root / "GX7767Electronics" / "GX7767_GPSHoilun" / "mon" / "~31_SL.bmp"
        )
        
        fonts = check_font_assets(FIXTURES_DIR)
        templates = check_template_assets(FIXTURES_DIR)
        
        results = generate_led8_item(
            stop_name="~31_SL",
            chi_text="歡迎",
            output_stem="~31_SL",
            target_path=target_path,
            fonts=fonts,
            templates=templates,
        )
        
        # Verify file was created with ~ marker preserved
        assert len(results) > 0
        assert results[0].output_path == target_path
        assert target_path.exists()
        assert target_path.name == "~31_SL.bmp"


def _led_view(name_tc):
    from app.kmb_hof.models import RouteSelection, RouteView, SequenceRecord, StopRecord

    return RouteView(
        selection=RouteSelection("31", "O", "bus"),
        stops=(StopRecord("S001", name_tc=name_tc, name_en="Pier", autoskip=True),),
        sequences=(SequenceRecord("31", "O", "bus", 1, "S001", record_kind="stop"),),
    )


@pytest.mark.parametrize(
    "runner,name_tc,expected",
    [
        ("_run_led8_family", "甲>乙~丙", ("!", "甲@乙丙")),
        ("_run_led6_family", "甲>乙~丙", ("!!", "甲@乙@丙")),
        ("_run_led8_family", "甲~乙", ("", "甲乙")),
        ("_run_led6_family", "甲~乙", ("!", "甲@乙")),
        ("_run_led8_family", "甲", ("", "甲")),
    ],
)
def test_led_call_boundary_encodes_page_count(runner, name_tc, expected, tmp_path, monkeypatch):
    from app.kmb_hof import generation

    calls = []
    name = "generate_led8_item" if "led8" in runner else "generate_led6_item"
    monkeypatch.setattr(generation, name, lambda **kw: calls.append(kw) or [])
    getattr(generation, runner)(_led_view(name_tc), object(), object(), tmp_path)
    assert [(c["stop_name"], c["chi_text"]) for c in calls] == [expected] * 2


@pytest.mark.parametrize("name_tc", ["", "~"], ids=["empty", "tilde-only"])
@pytest.mark.parametrize("runner", ["_run_led8_family", "_run_led6_family"])
def test_led_blank_page_one_fails_explicitly_with_a_reason(runner, name_tc, tmp_path):
    """A blank (or ~-only) name has no page 1 text: the generator fails with a reason, never skips silently."""
    from app.kmb_hof import generation

    results = getattr(generation, runner)(_led_view(name_tc), object(), object(), tmp_path)
    assert [r.status for r in results] == ["failed", "failed"]  # autoskip twin and ordinary identity
    assert all("No page 1 text" in r.warnings[0] and "blank" in r.warnings[0] for r in results)
    assert all(len(r.output_paths) == 1 and not r.output_paths[0].exists() for r in results)
    assert not any(tmp_path.rglob("*.bmp"))
