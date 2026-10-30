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
                target_path=output_dir / "Central.png",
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
                target_dir=output_dir,
                page_index=1,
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
                target_path=output_dir / "Central.png",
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


def test_5stop_fixture_canvas_uses_base_template_only(monkeypatch, tmp_path):
    """The reference renderer uses the base 1094x934 texture as its canvas."""
    from PIL import Image
    from app.kmb_hof.textures.common import FontAssets, TemplateAssets
    from app.kmb_hof.textures import dpip_basic

    base = tmp_path / "base.png"
    end = tmp_path / "end.png"
    Image.new("RGB", (1094, 934), "white").save(base)
    Image.new("RGB", (1094, 384), "red").save(end)
    monkeypatch.setattr(dpip_basic.ImageFont, "truetype", lambda *args, **kwargs: object())
    monkeypatch.setattr(dpip_basic, "_textsize", lambda text, font: (1, 1))

    # Text drawing is stubbed; verify the selected canvas dimensions and output.
    class Draw:
        def __init__(self, image):
            assert image.size == (1094, 934)
        def text(self, *args, **kwargs):
            pass

    monkeypatch.setattr(dpip_basic.ImageDraw, "Draw", Draw)
    result = dpip_basic.generate_dpip_5stop_item(
        "中環", "Central", "Central", target_path=tmp_path / "Central.png",
        fonts=FontAssets(base, base),
        templates=TemplateAssets(base, base, base, base, end, base, base, base, base, base, base, base, base),
    )
    assert result.status == "complete"
    assert Image.open(result.output_path).size == (1094, 934)


def test_3stop_normalizes_english_and_chinese_separators(monkeypatch, tmp_path):
    from app.kmb_hof.textures.common import FontAssets, TemplateAssets
    from app.kmb_hof.textures import dpip_basic

    drawn = []
    class Font:
        size = 100

    class Draw:
        def __init__(self, image):
            pass
        def text(self, position, text, **kwargs):
            drawn.append(text)

    monkeypatch.setattr(dpip_basic.ImageFont, "truetype", lambda *args, **kwargs: Font())
    monkeypatch.setattr(dpip_basic, "_textsize", lambda text, font: (1, 1))
    monkeypatch.setattr(dpip_basic.ImageDraw, "Draw", Draw)
    base = tmp_path / "asset.png"
    result = dpip_basic.generate_dpip_3stop_item(
        "中@環|碼頭", "Central@Ferry|Pier", "Central Ferry Pier",
        target_dir=tmp_path, page_index=1, fonts=FontAssets(base, base),
        templates=TemplateAssets(base, base, base, base, base, base, base, base, base, base, base, base, base),
    )
    assert result.status == "complete"
    assert drawn == ["中環碼頭", "Central Ferry Pier"]


def test_5stop_normalizes_english_pipe_separator(monkeypatch):
    from app.kmb_hof.textures.dpip_basic import _process_5stop_english

    class Font:
        size = 1

    monkeypatch.setattr("app.kmb_hof.textures.dpip_basic._textsize", lambda text, font: (1, 1))
    assert _process_5stop_english("Central|Ferry", Font()) == "Central Ferry"


def test_english_normalizer_collapses_whitespace_around_markers():
    from app.kmb_hof.textures.common import normalize_dpip_english

    assert normalize_dpip_english("  Central @  Ferry|Pier  ") == "Central Ferry Pier"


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


def test_8word_splits_pages_on_greater_than_marker(monkeypatch, tmp_path):
    from types import SimpleNamespace
    from PIL import ImageFont
    from app.kmb_hof.textures import dpip_basic

    font = ImageFont.load_default(size=20)
    monkeypatch.setattr(dpip_basic.ImageFont, "truetype", lambda *a, **k: font)
    fonts = SimpleNamespace(ms_jhenghei_bold=tmp_path / "f.ttf")
    templates = SimpleNamespace(dpip_rail=FIXTURES_DIR / "templates" / "rail.png")
    results = generate_dpip_8word_item(
        stop_name="Pier", eng_text="Pier", chi_text="ab>cd", output_stem="Pier",
        target_path=tmp_path / "Pier.png", fonts=fonts, templates=templates,
    )
    assert [r.output_path.name for r in results] == ["Pier.png", "Pier_2.png"]
    assert all(r.output_path.exists() for r in results)


def test_8word_blank_text_copies_rail_without_loading_fonts(tmp_path):
    from types import SimpleNamespace

    rail = FIXTURES_DIR / "templates" / "rail.png"
    fonts = SimpleNamespace(ms_jhenghei_bold=tmp_path / "missing.ttf")
    results = generate_dpip_8word_item(
        stop_name="Pier", eng_text="Pier", chi_text="", output_stem="Pier",
        target_path=tmp_path / "Pier.png", fonts=fonts, templates=SimpleNamespace(dpip_rail=rail),
    )
    assert [r.status for r in results] == ["complete"]
    assert (tmp_path / "Pier.png").read_bytes() == rail.read_bytes()


def test_seed_trip_pages_adds_seed_trailing_blanks_and_end(tmp_path):
    from PIL import Image
    from app.kmb_hof.textures.common import check_template_assets
    from app.kmb_hof.textures.dpip_basic import seed_dpip_trip_pages

    templates = check_template_assets(FIXTURES_DIR)
    trip_dir = tmp_path / "trip"
    trip_dir.mkdir()
    for page in (1, 2):
        Image.new("RGB", (2598, 1088), "white").save(trip_dir / f"{page:02d}.png")
    paths = seed_dpip_trip_pages(trip_dir, templates, leading_blanks=1, last_page=2, trailing_blanks=4, end_on_last=True)
    names = sorted(p.name for p in paths)
    assert names == ["00.png", "03.png", "04.png", "05.png", "06.png"]
    assert (trip_dir / "00.png").read_bytes() == templates.dpip_3stop_blank.read_bytes()
    end = Image.open(templates.dpip_5stop_end).convert("RGB")
    assert Image.open(trip_dir / "02.png").convert("RGB").getpixel((10, 560)) == end.getpixel((10, 10))


def test_seed_trip_pages_3stop_seeds_00_and_01(tmp_path):
    from app.kmb_hof.textures.common import check_template_assets
    from app.kmb_hof.textures.dpip_basic import seed_dpip_trip_pages

    templates = check_template_assets(FIXTURES_DIR)
    (tmp_path / "02.png").write_bytes(b"x")
    paths = seed_dpip_trip_pages(tmp_path, templates, leading_blanks=2, last_page=2, trailing_blanks=2)
    assert sorted(p.name for p in paths) == ["00.png", "01.png", "03.png", "04.png"]


def test_seed_trip_pages_missing_end_page_raises(tmp_path):
    from app.kmb_hof.textures.common import check_template_assets
    from app.kmb_hof.textures.dpip_basic import seed_dpip_trip_pages

    templates = check_template_assets(FIXTURES_DIR)
    with pytest.raises(FileNotFoundError):
        seed_dpip_trip_pages(tmp_path, templates, leading_blanks=1, last_page=2, trailing_blanks=4, end_on_last=True)


def test_8word_whitespace_only_text_copies_rail(tmp_path):
    from types import SimpleNamespace

    rail = FIXTURES_DIR / "templates" / "rail.png"
    fonts = SimpleNamespace(ms_jhenghei_bold=tmp_path / "missing.ttf")
    results = generate_dpip_8word_item(
        stop_name="Pier", eng_text="Pier", chi_text="  ", output_stem="Pier",
        target_path=tmp_path / "Pier.png", fonts=fonts, templates=SimpleNamespace(dpip_rail=rail),
    )
    assert [r.status for r in results] == ["complete"]
    assert (tmp_path / "Pier.png").read_bytes() == rail.read_bytes()


@pytest.mark.parametrize("family", ["3stop", "5stop"])
def test_trip_runners_number_first_stop_02_and_seed_trip(family, tmp_path, monkeypatch):
    from PIL import Image
    from app.kmb_hof import generation
    from app.kmb_hof.models import RouteSelection, RouteView, SequenceRecord, StopRecord
    from app.kmb_hof.textures.common import check_template_assets

    templates = check_template_assets(FIXTURES_DIR)
    calls = []

    def write(path):
        path.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (2598, 1088), "white").save(path)
        return generation.DPIPItemResult(output_path=path, status="complete")

    if family == "3stop":
        def fake(**kw):
            calls.append(kw["page_index"])
            return write(kw["target_dir"] / f"{kw['page_index']:02d}.png")
        monkeypatch.setattr(generation, "generate_dpip_3stop_item", fake)
        runner = generation._run_dpip_3stop_family
        root = "3_stop_mon"
    else:
        def fake(**kw):
            calls.append(int(kw["target_path"].stem))
            return write(kw["target_path"])
        monkeypatch.setattr(generation, "generate_dpip_5stop_item", fake)
        runner = generation._run_dpip_5stop_family
        root = "LONG_5_stop"
    view = RouteView(
        selection=RouteSelection("101", "O", "1"),
        stops=(StopRecord("S001", name_tc="甲", name_en="A"), StopRecord("S002", name_tc="乙", name_en="B")),
        sequences=(
            SequenceRecord("101", "O", "1", 1, "S001", record_kind="stop"),
            SequenceRecord("101", "O", "1", 2, "S002", record_kind="stop"),
        ),
    )
    results = runner(view, object(), templates, tmp_path)
    assert calls == [2, 3]
    trip = tmp_path / "GX7767Electronics" / "GX7767_GPSHoilun" / "DPIP_data_Microsoft_JhengHei" / root / "101_B"
    names = sorted(p.name for p in trip.iterdir())
    expected = ["00.png", "01.png", "02.png", "03.png", "04.png", "05.png"] if family == "3stop" else \
        ["00.png", "02.png", "03.png", "04.png", "05.png", "06.png", "07.png"]
    assert names == expected
    assert [r.status for r in results] == ["complete"] * 3
