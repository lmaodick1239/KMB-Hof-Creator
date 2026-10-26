"""Tests for basic DPIP texture generation."""

import tempfile
from pathlib import Path

import pytest
from PIL import ImageFont

from app.kmb_hof.textures.common import AssetValidationError, check_font_assets, check_template_assets
from app.kmb_hof.textures.dpip_basic import (
    generate_dpip_3stop_item,
    generate_dpip_5stop_item,
    generate_dpip_8word_item,
)


# Test fixtures
FIXTURES_DIR = Path(__file__).parent / "fixtures" / "test_assets"


def _fonts_are_valid() -> bool:
    """Check if font fixtures are valid (not stubs)."""
    try:
        font_path = FIXTURES_DIR / "fonts" / "MicrosoftJhengHei-Bold.ttf"
        if font_path.exists():
            ImageFont.truetype(str(font_path), size=10)
            return True
    except Exception:
        pass
    return False


@pytest.mark.skipif(
    not (FIXTURES_DIR / "fonts" / "MicrosoftJhengHei-Bold.ttf").exists(),
    reason="Licensed font assets not available"
)
def test_generate_dpip_8word_item_requires_licensed_fonts():
    """Test DPIP 8-word generation requires licensed fonts."""
    with tempfile.TemporaryDirectory() as tmpdir:
        output_dir = Path(tmpdir) / "dpip_8word"
        
        # This will fail asset validation without licensed fonts
        with pytest.raises(AssetValidationError):
            fonts = check_font_assets(FIXTURES_DIR)
            templates = check_template_assets(FIXTURES_DIR)
            
            generate_dpip_8word_item(
                stop_name="Central",
                chi_text="中環",
                output_stem="Central",
                output_dir=output_dir,
                fonts=fonts,
                templates=templates,
            )


@pytest.mark.skipif(
    not (FIXTURES_DIR / "fonts" / "MicrosoftJhengHei-Bold.ttf").exists(),
    reason="Licensed font assets not available"
)
def test_generate_dpip_3stop_item_requires_licensed_fonts():
    """Test DPIP 3-stop generation requires licensed fonts."""
    with tempfile.TemporaryDirectory() as tmpdir:
        output_dir = Path(tmpdir) / "dpip_3stop"
        
        # This will fail asset validation without licensed fonts
        with pytest.raises(AssetValidationError):
            fonts = check_font_assets(FIXTURES_DIR)
            templates = check_template_assets(FIXTURES_DIR)
            
            generate_dpip_3stop_item(
                chi_text="中環",
                eng_text="Central",
                output_stem="Central",
                output_dir=output_dir,
                fonts=fonts,
                templates=templates,
            )


@pytest.mark.skipif(
    not (FIXTURES_DIR / "fonts" / "MicrosoftJhengHei-Bold.ttf").exists(),
    reason="Licensed font assets not available"
)
def test_generate_dpip_5stop_item_requires_licensed_fonts():
    """Test DPIP 5-stop generation requires licensed fonts."""
    with tempfile.TemporaryDirectory() as tmpdir:
        output_dir = Path(tmpdir) / "dpip_5stop"
        
        # This will fail asset validation without licensed fonts
        with pytest.raises(AssetValidationError):
            fonts = check_font_assets(FIXTURES_DIR)
            templates = check_template_assets(FIXTURES_DIR)
            
            generate_dpip_5stop_item(
                chi_text="中環",
                eng_text="Central",
                output_stem="Central",
                output_dir=output_dir,
                fonts=fonts,
                templates=templates,
            )


def test_dpip_template_assets_exist():
    """Test required DPIP template assets exist."""
    templates = check_template_assets(FIXTURES_DIR)
    
    assert templates.dpip_rail.exists()
    assert templates.dpip_3stop_blank.exists()
    assert templates.dpip_5stop_base.exists()
    assert templates.dpip_5stop_end.exists()


def test_dpip_template_dimensions_rail():
    """Test rail template has correct dimensions."""
    from PIL import Image
    
    templates = check_template_assets(FIXTURES_DIR)
    img = Image.open(templates.dpip_rail)
    
    assert img.size == (1080, 181)
    assert img.mode == "RGB"


def test_dpip_template_dimensions_3stop_blank():
    """Test 3-stop blank template has correct dimensions."""
    from PIL import Image
    
    templates = check_template_assets(FIXTURES_DIR)
    img = Image.open(templates.dpip_3stop_blank)
    
    assert img.size == (2598, 558)
    assert img.mode == "RGB"


def test_dpip_template_dimensions_5stop_base():
    """Test 5-stop base template has correct dimensions."""
    from PIL import Image
    
    templates = check_template_assets(FIXTURES_DIR)
    img = Image.open(templates.dpip_5stop_base)
    
    assert img.size == (2598, 1088)
    assert img.mode == "RGB"


def test_dpip_template_dimensions_5stop_end():
    """Test 5-stop end template has correct dimensions."""
    from PIL import Image
    
    templates = check_template_assets(FIXTURES_DIR)
    img = Image.open(templates.dpip_5stop_end)
    
    assert img.size == (2598, 307)
    assert img.mode == "RGB"


def test_font_assets_fail_without_licensed_fonts():
    """Test font asset check fails without licensed fonts."""
    # Stub fonts in fixtures are not valid TTF files
    with pytest.raises(AssetValidationError, match="Font asset unreadable"):
        check_font_assets(FIXTURES_DIR)


@pytest.mark.skipif(
    not _fonts_are_valid(),
    reason="Licensed font assets not available"
)
def test_generate_dpip_8word_with_runtime_target_path():
    """Test DPIP 8-word generation uses planner-provided target path."""
    with tempfile.TemporaryDirectory() as tmpdir:
        project_root = Path(tmpdir)
        
        # Create runtime path structure
        target_path = (
            project_root / "GX7767Electronics" / "GX7767_GPSHoilun" / 
            "DPIP_data_Microsoft_JhengHei" / "8_words_chi" / "Central Station.png"
        )
        
        fonts = check_font_assets(FIXTURES_DIR)
        templates = check_template_assets(FIXTURES_DIR)
        
        results = generate_dpip_8word_item(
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
def test_generate_dpip_3stop_with_runtime_target_dir():
    """Test DPIP 3-stop generation uses planner-provided target directory."""
    with tempfile.TemporaryDirectory() as tmpdir:
        project_root = Path(tmpdir)
        
        # Create runtime path structure (3-stop uses directory with numbered pages)
        target_dir = (
            project_root / "GX7767Electronics" / "GX7767_GPSHoilun" / 
            "DPIP_data_Microsoft_JhengHei" / "3_stop_mon" / "Central Station"
        )
        
        fonts = check_font_assets(FIXTURES_DIR)
        templates = check_template_assets(FIXTURES_DIR)
        
        result = generate_dpip_3stop_item(
            chi_text="中環",
            eng_text="Central",
            output_stem="Central Station",
            target_dir=target_dir,
            page_index=1,
            fonts=fonts,
            templates=templates,
        )
        
        # Verify file was created at runtime path with page index
        expected_path = target_dir / "01.png"
        assert result.output_path == expected_path
        assert expected_path.exists()


@pytest.mark.skipif(
    not _fonts_are_valid(),
    reason="Licensed font assets not available"
)
def test_generate_dpip_3stop_with_runtime_target_dir_tilde_marker():
    """Test DPIP 3-stop generation preserves ~ marker in directory name."""
    with tempfile.TemporaryDirectory() as tmpdir:
        project_root = Path(tmpdir)
        
        # Welcome message with ~ marker
        target_dir = (
            project_root / "GX7767Electronics" / "GX7767_GPSHoilun" / 
            "DPIP_data_Microsoft_JhengHei" / "3_stop_mon" / "~31_SL"
        )
        
        fonts = check_font_assets(FIXTURES_DIR)
        templates = check_template_assets(FIXTURES_DIR)
        
        result = generate_dpip_3stop_item(
            chi_text="歡迎乘搭",
            eng_text="Welcome",
            output_stem="~31_SL",
            target_dir=target_dir,
            page_index=1,
            fonts=fonts,
            templates=templates,
        )
        
        # Verify directory name with ~ marker preserved
        assert target_dir.name == "~31_SL"
        assert result.output_path.parent == target_dir
        assert result.output_path.exists()
