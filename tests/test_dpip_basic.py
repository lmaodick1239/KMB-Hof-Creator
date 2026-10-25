"""Tests for basic DPIP texture generation."""

import tempfile
from pathlib import Path

import pytest

from app.kmb_hof.textures.common import AssetValidationError, check_font_assets, check_template_assets
from app.kmb_hof.textures.dpip_basic import (
    generate_dpip_3stop_item,
    generate_dpip_5stop_item,
    generate_dpip_8word_item,
)


# Test fixtures
FIXTURES_DIR = Path(__file__).parent / "fixtures" / "test_assets"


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
