"""Tests for long DPIP texture generation."""

import tempfile
from dataclasses import replace
from pathlib import Path

import pytest
from PIL import Image, ImageFont

from app.kmb_hof.textures.common import AssetValidationError, FontAssets, TemplateAssets, check_template_assets
from app.kmb_hof.textures.dpip_long import (
    generate_dpip_long_color,
    generate_dpip_long_dot,
    generate_dpip_long_route,
    generate_dpip_long_stop_list,
)
from app.kmb_hof.textures.dpip_long_input import DPIPLongInput


# Test fixtures
FIXTURES_DIR = Path(__file__).parent / "fixtures" / "test_assets"


def _mock_font_assets() -> FontAssets:
    """Create font assets using installed DejaVuSans.ttf for testing."""
    dejavu_path = Path(ImageFont.truetype("DejaVuSans.ttf", 10).path)
    return FontAssets(
        ms_jhenghei_bold=dejavu_path,
        new_kailun_mingliu=dejavu_path,
    )


def _fonts_are_valid() -> bool:
    """Check if font fixtures are valid (not stubs)."""
    try:
        ImageFont.truetype("DejaVuSans.ttf", size=10)
        return True
    except Exception:
        pass
    return False


def _create_synthetic_templates(tmpdir: Path) -> TemplateAssets:
    """Create synthetic template images for testing without license dependencies."""
    templates_dir = tmpdir / "templates"
    templates_dir.mkdir(parents=True, exist_ok=True)

    # Create basic templates for non-long families
    Image.new("RGB", (1, 1), color=(255, 255, 255)).save(templates_dir / "pixel.png")
    Image.new("RGB", (1080, 181), color=(0, 0, 0)).save(templates_dir / "rail.png")
    Image.new("RGB", (2598, 558), color=(225, 230, 237)).save(templates_dir / "blank_3stop.png")
    Image.new("RGB", (1094, 550), color=(0, 0, 0)).save(templates_dir / "base_5stop.png")
    Image.new("RGBA", (1094, 137), color=(0, 0, 0, 0)).save(templates_dir / "end_5stop.png")

    # Create synthetic long templates matching reference dimensions
    Image.new("RGB", (2598, 755), color=(50, 50, 50)).save(templates_dir / "longRoute_Base.png")
    Image.new("RGB", (2048, 100), color=(225, 230, 237)).save(templates_dir / "longColor_Base.png")
    Image.new("RGBA", (10, 10), color=(116, 120, 119, 255)).save(templates_dir / "longDot.png")
    Image.new("RGBA", (1906, 29), color=(0, 0, 0, 0)).save(templates_dir / "longStop_Head.png")
    Image.new("RGBA", (1906, 72), color=(200, 200, 200, 255)).save(templates_dir / "longStop_Stop.png")
    Image.new("RGBA", (1906, 72), color=(150, 150, 150, 255)).save(templates_dir / "longStop_Pass.png")
    Image.new("RGBA", (1906, 6), color=(0, 0, 0, 0)).save(templates_dir / "longStop_End.png")
    Image.new("RGBA", (1906, 1), color=(100, 100, 100, 255)).save(templates_dir / "longStop_Row.png")

    return check_template_assets(tmpdir)


@pytest.mark.parametrize("renderer", [generate_dpip_long_color, generate_dpip_long_dot])
@pytest.mark.parametrize(("stop_count", "filenames"), [
    (1, ["test.png"]),
    (42, ["test.png", "test_2.png"]),
    (83, ["test.png", "test_2.png", "test_3.png"]),
])
def test_identical_long_pages_encode_once(monkeypatch, tmp_path, renderer, stop_count, filenames):
    templates = _create_synthetic_templates(tmp_path)
    lines = tuple(f"stop{i}" for i in range(stop_count))
    data = DPIPLongInput(lines, lines, {})
    output_dir = tmp_path / "output"
    encoded_paths = []
    real_save = Image.Image.save

    def track_save(image, path, *args, **kwargs):
        encoded_paths.append(Path(path))
        return real_save(image, path, *args, **kwargs)

    monkeypatch.setattr(Image.Image, "save", track_save)
    results = renderer(data, "test", output_dir, None, templates)

    assert [result.output_path for result in results] == [output_dir / name for name in filenames]
    assert all(result.status == "complete" and not result.warnings for result in results)
    contents = [result.output_path.read_bytes() for result in results]
    assert contents[0].startswith(b"\x89PNG\r\n\x1a\n")
    assert all(content == contents[0] for content in contents)
    assert encoded_paths == [output_dir / "test.png"]


# DPIPLongInput Tests

def test_dpip_long_input_steps_color():
    """Test DPIPLongInput.steps() for color family with roll gaps and effective-stop duplication."""
    lines = tuple(["stop1", "stop2", ".", "stop3", "\n", "="])
    effective_stops = ("stop1", ")stop1_dup", "stop2", "stop3")
    translations = {
        "stop1": ("站1", "Stop 1"),
        "stop2": ("站2", "Stop 2"),
        "stop3": ("站3", "Stop 3"),
    }

    dpip_input = DPIPLongInput(lines, effective_stops, translations)
    steps = dpip_input.steps("color")

    # Should start with [-1, -1], then line indices excluding '.', '\n', '='
    # Line indices: stop1=0, stop2=1, stop3=3
    # With effective-stop dup at position 1: [0, 0, 1, 3]
    # Final: [-1, -1, 0, 0, 1, 3]
    assert steps == (-1, -1, 0, 0, 1, 3)


def test_dpip_long_input_steps_dot():
    """Test DPIPLongInput.steps() for dot family excluding '-' markers."""
    lines = tuple(["stop1", "-", "stop2", ".", "\n", "="])
    effective_stops = ("stop1", "stop2")
    translations = {
        "stop1": ("站1", "Stop 1"),
        "stop2": ("站2", "Stop 2"),
    }

    dpip_input = DPIPLongInput(lines, effective_stops, translations)
    steps = dpip_input.steps("dot")

    # Dot excludes '.', '-', '\n', '='
    # Line indices after filtering: stop1=0, stop2=2, plus line 4 ('\n') and line 5 ('=') are excluded
    # But '\n' is at index 4 in the raw list, which gets filtered out
    # Only stop1 and stop2 are included: indices 0, 2
    # Expected length >= 2 (effective stops may not duplicate in this case)
    assert steps == (0, 2)


def test_dpip_long_input_page_count_color():
    """Test DPIPLongInput.page_count() for color family."""
    lines = tuple([f"stop{i}" for i in range(45)])
    effective_stops = tuple([f"stop{i}" for i in range(45)])
    translations = {f"stop{i}": (f"站{i}", f"Stop {i}") for i in range(45)}

    dpip_input = DPIPLongInput(lines, effective_stops, translations)

    # 45 stops, steps will be [-1, -1] + 45 = 47 steps
    # Pages: ceil(47/41) = 2
    assert dpip_input.page_count("color") == 2


def test_dpip_long_input_page_count_stop_list():
    """Test DPIPLongInput.page_count() for stop_list family based on raw lines."""
    lines = tuple([f"stop{i}" for i in range(45)])
    effective_stops = tuple([f"stop{i}" for i in range(45)])
    translations = {f"stop{i}": (f"站{i}", f"Stop {i}") for i in range(45)}

    dpip_input = DPIPLongInput(lines, effective_stops, translations)

    # stop_list uses raw line count: ceil(45/41) = 2
    assert dpip_input.page_count("stop_list") == 2


def test_dpip_long_input_page_count_exceeds_max():
    """Test DPIPLongInput.page_count() returns 1 when lines > 100."""
    lines = tuple([f"stop{i}" for i in range(101)])
    effective_stops = tuple([f"stop{i}" for i in range(101)])
    translations = {f"stop{i}": (f"站{i}", f"Stop {i}") for i in range(101)}

    dpip_input = DPIPLongInput(lines, effective_stops, translations)

    assert dpip_input.page_count("color") == 1  # Reject case


# Long Route Tests

def test_generate_dpip_long_route_empty_route_text():
    """Test long-route generation fails with empty route text."""
    with tempfile.TemporaryDirectory() as tmpdir:
        tmpdir_path = Path(tmpdir)
        output_dir = tmpdir_path / "dpip_long_route"
        fonts = _mock_font_assets()
        templates = _create_synthetic_templates(tmpdir_path)

        result = generate_dpip_long_route(
            route_text="",
            destination_tc="中環",
            destination_en="Central",
            output_stem="test",
            target_path=output_dir / "test.png",
            fonts=fonts,
            templates=templates,
        )

        assert result.status == "failed"
        assert "Route text empty" in result.warnings[0]


def test_generate_dpip_long_route_empty_destination():
    """Test long-route generation fails with empty destination."""
    with tempfile.TemporaryDirectory() as tmpdir:
        tmpdir_path = Path(tmpdir)
        output_dir = tmpdir_path / "dpip_long_route"
        fonts = _mock_font_assets()
        templates = _create_synthetic_templates(tmpdir_path)

        result = generate_dpip_long_route(
            route_text="1",
            destination_tc="",
            destination_en="",
            output_stem="test",
            target_path=output_dir / "test.png",
            fonts=fonts,
            templates=templates,
        )

        assert result.status == "failed"
        assert "Destination Chinese text empty" in result.warnings[0]


@pytest.mark.skipif(
    not _fonts_are_valid(),
    reason="DejaVu fonts not available"
)
def test_generate_dpip_long_route_uses_template():
    """Test long-route generation opens and uses template base image."""
    with tempfile.TemporaryDirectory() as tmpdir:
        tmpdir_path = Path(tmpdir)
        output_dir = tmpdir_path / "dpip_long_route"
        fonts = _mock_font_assets()
        templates = _create_synthetic_templates(tmpdir_path)

        result = generate_dpip_long_route(
            route_text="31",
            destination_tc="石籬",
            destination_en="Shek Lei",
            output_stem="31",
            target_path=output_dir / "31.png",
            fonts=fonts,
            templates=templates,
        )

        assert result.status == "complete"
        assert result.output_path.exists()

        # Verify template was used (output should be template size 2598x755, not black canvas)
        img = Image.open(result.output_path)
        assert img.size == (2598, 755)
        assert img.getpixel((0, 0)) == (50, 50, 50)
        assert any(color == (225, 230, 237) for _, color in img.crop((1500, 10, 1680, 140)).getcolors())


# Long Color Tests

def test_generate_dpip_long_color_empty_lines():
    """Test long-color generation fails with no lines."""
    with tempfile.TemporaryDirectory() as tmpdir:
        tmpdir_path = Path(tmpdir)
        output_dir = tmpdir_path / "dpip_long_color"
        fonts = _mock_font_assets()
        templates = _create_synthetic_templates(tmpdir_path)

        dpip_input = DPIPLongInput(lines=(), effective_stops=(), translations={})

        results = generate_dpip_long_color(
            dpip_input=dpip_input,
            output_stem="test",
            output_dir=output_dir,
            fonts=fonts,
            templates=templates,
        )

        assert len(results) == 1
        assert results[0].status == "failed"
        assert "No lines" in results[0].warnings[0]


def test_generate_dpip_long_color_one_stop():
    """Test long-color generation with 1 stop."""
    with tempfile.TemporaryDirectory() as tmpdir:
        tmpdir_path = Path(tmpdir)
        output_dir = tmpdir_path / "dpip_long_color"
        fonts = _mock_font_assets()
        templates = _create_synthetic_templates(tmpdir_path)

        dpip_input = DPIPLongInput(
            lines=("stop1",),
            effective_stops=("stop1",),
            translations={"stop1": ("站1", "Stop 1")},
        )

        results = generate_dpip_long_color(
            dpip_input=dpip_input,
            output_stem="test",
            output_dir=output_dir,
            fonts=fonts,
            templates=templates,
        )

        assert len(results) == 1
        assert results[0].status == "complete"
        assert results[0].output_path.exists()


def test_generate_dpip_long_color_with_roll_gap():
    """Test long-color generation inserts roll gap markers."""
    with tempfile.TemporaryDirectory() as tmpdir:
        tmpdir_path = Path(tmpdir)
        output_dir = tmpdir_path / "dpip_long_color"
        fonts = _mock_font_assets()
        templates = _create_synthetic_templates(tmpdir_path)

        # Create lines where line 37 and 44 trigger roll boundary (stepList0[k]==44 and stepList0[k-1]==37)
        lines = tuple([f"stop{i}" for i in range(50)])
        effective_stops = tuple([f"stop{i}" for i in range(50)])
        translations = {f"stop{i}": (f"站{i}", f"Stop {i}") for i in range(50)}

        dpip_input = DPIPLongInput(lines, effective_stops, translations)
        steps = dpip_input.steps("color")

        # Verify steps include [-1, -1] prefix
        assert steps[:2] == (-1, -1)

        results = generate_dpip_long_color(
            dpip_input=dpip_input,
            output_stem="test",
            output_dir=output_dir,
            fonts=fonts,
            templates=templates,
        )

        assert len(results) >= 1
        assert all(r.status == "complete" for r in results)


def test_generate_dpip_long_color_41_stops():
    """Test long-color generation with exactly 41 stops (1 page)."""
    with tempfile.TemporaryDirectory() as tmpdir:
        tmpdir_path = Path(tmpdir)
        output_dir = tmpdir_path / "dpip_long_color"
        fonts = _mock_font_assets()
        templates = _create_synthetic_templates(tmpdir_path)

        lines = tuple([f"stop{i}" for i in range(41)])
        effective_stops = tuple([f"stop{i}" for i in range(41)])
        translations = {f"stop{i}": (f"站{i}", f"Stop {i}") for i in range(41)}

        dpip_input = DPIPLongInput(lines, effective_stops, translations)

        results = generate_dpip_long_color(
            dpip_input=dpip_input,
            output_stem="test",
            output_dir=output_dir,
            fonts=fonts,
            templates=templates,
        )

        # 41 lines -> stepList has [-1, -1] + 41 = 43 entries
        # Pages: ceil(43/41) = 2
        assert len(results) == 2
        assert all(r.status == "complete" for r in results)


def test_generate_dpip_long_color_101_lines_exceeds_maximum():
    """Test long-color generation fails with 101 raw lines (exceeds maximum)."""
    with tempfile.TemporaryDirectory() as tmpdir:
        tmpdir_path = Path(tmpdir)
        output_dir = tmpdir_path / "dpip_long_color"
        fonts = _mock_font_assets()
        templates = _create_synthetic_templates(tmpdir_path)

        lines = tuple([f"stop{i}" for i in range(101)])
        effective_stops = tuple([f"stop{i}" for i in range(101)])
        translations = {f"stop{i}": (f"站{i}", f"Stop {i}") for i in range(101)}

        dpip_input = DPIPLongInput(lines, effective_stops, translations)

        results = generate_dpip_long_color(
            dpip_input=dpip_input,
            output_stem="test",
            output_dir=output_dir,
            fonts=fonts,
            templates=templates,
        )

        assert len(results) == 1
        assert results[0].status == "failed"
        assert "exceeds maximum 100" in results[0].warnings[0]


@pytest.mark.skipif(
    not _fonts_are_valid(),
    reason="DejaVu fonts not available"
)
def test_generate_dpip_long_color_uses_template_base():
    """Test long-color generation opens template base and draws grey columns."""
    with tempfile.TemporaryDirectory() as tmpdir:
        tmpdir_path = Path(tmpdir)
        output_dir = tmpdir_path / "dpip_long_color"
        fonts = _mock_font_assets()
        templates = _create_synthetic_templates(tmpdir_path)

        lines = tuple([f"stop{i}" for i in range(5)])
        effective_stops = tuple([f"stop{i}" for i in range(5)])
        translations = {f"stop{i}": (f"站{i}", f"Stop {i}") for i in range(5)}

        dpip_input = DPIPLongInput(lines, effective_stops, translations)

        results = generate_dpip_long_color(
            dpip_input=dpip_input,
            output_stem="test",
            output_dir=output_dir,
            fonts=fonts,
            templates=templates,
        )

        assert len(results) == 1
        assert results[0].status == "complete"

        # Verify output has template dimensions and grey pixels were drawn
        img = Image.open(results[0].output_path)
        assert img.size == (2048, 100)

        # Check that some grey pixels (116, 120, 119) were drawn
        grey = (116, 120, 119)
        has_grey = False
        for x in range(min(20, img.width)):
            for y in range(img.height):
                if img.getpixel((x, y)) == grey:
                    has_grey = True
                    break
            if has_grey:
                break
        assert has_grey, "Expected grey color bar pixels in output"


# Long Dot Tests

def test_generate_dpip_long_dot_empty_lines():
    """Test long-dot generation fails with no lines."""
    with tempfile.TemporaryDirectory() as tmpdir:
        tmpdir_path = Path(tmpdir)
        output_dir = tmpdir_path / "dpip_long_dot"
        fonts = _mock_font_assets()
        templates = _create_synthetic_templates(tmpdir_path)

        dpip_input = DPIPLongInput(lines=(), effective_stops=(), translations={})

        results = generate_dpip_long_dot(
            dpip_input=dpip_input,
            output_stem="test",
            output_dir=output_dir,
            fonts=fonts,
            templates=templates,
        )

        assert len(results) == 1
        assert results[0].status == "failed"
        assert "No lines" in results[0].warnings[0]


def test_generate_dpip_long_dot_42_stops():
    """Test long-dot generation with 42 stops (2 pages based on steps)."""
    with tempfile.TemporaryDirectory() as tmpdir:
        tmpdir_path = Path(tmpdir)
        output_dir = tmpdir_path / "dpip_long_dot"
        fonts = _mock_font_assets()
        templates = _create_synthetic_templates(tmpdir_path)

        lines = tuple([f"stop{i}" for i in range(42)])
        effective_stops = tuple([f"stop{i}" for i in range(42)])
        translations = {f"stop{i}": (f"站{i}", f"Stop {i}") for i in range(42)}

        dpip_input = DPIPLongInput(lines, effective_stops, translations)

        results = generate_dpip_long_dot(
            dpip_input=dpip_input,
            output_stem="test",
            output_dir=output_dir,
            fonts=fonts,
            templates=templates,
        )

        # 42 stops -> 42 steps -> ceil(42/41) = 2 pages
        assert len(results) == 2
        assert all(r.status == "complete" for r in results)


def test_generate_dpip_long_dot_101_lines_exceeds_maximum():
    """Test long-dot generation fails with 101 raw lines (exceeds maximum)."""
    with tempfile.TemporaryDirectory() as tmpdir:
        tmpdir_path = Path(tmpdir)
        output_dir = tmpdir_path / "dpip_long_dot"
        fonts = _mock_font_assets()
        templates = _create_synthetic_templates(tmpdir_path)

        lines = tuple([f"stop{i}" for i in range(101)])
        effective_stops = tuple([f"stop{i}" for i in range(101)])
        translations = {f"stop{i}": (f"站{i}", f"Stop {i}") for i in range(101)}

        dpip_input = DPIPLongInput(lines, effective_stops, translations)

        results = generate_dpip_long_dot(
            dpip_input=dpip_input,
            output_stem="test",
            output_dir=output_dir,
            fonts=fonts,
            templates=templates,
        )

        assert len(results) == 1
        assert results[0].status == "failed"
        assert "exceeds maximum 100" in results[0].warnings[0]


@pytest.mark.skipif(
    not _fonts_are_valid(),
    reason="DejaVu fonts not available"
)
def test_generate_dpip_long_dot_uses_template():
    """Test long-dot generation opens dot template and pastes at correct positions."""
    with tempfile.TemporaryDirectory() as tmpdir:
        tmpdir_path = Path(tmpdir)
        output_dir = tmpdir_path / "dpip_long_dot"
        fonts = _mock_font_assets()
        templates = _create_synthetic_templates(tmpdir_path)

        lines = tuple([f"stop{i}" for i in range(3)])
        effective_stops = tuple([f"stop{i}" for i in range(3)])
        translations = {f"stop{i}": (f"站{i}", f"Stop {i}") for i in range(3)}

        dpip_input = DPIPLongInput(lines, effective_stops, translations)

        results = generate_dpip_long_dot(
            dpip_input=dpip_input,
            output_stem="test",
            output_dir=output_dir,
            fonts=fonts,
            templates=templates,
        )

        assert len(results) == 1
        assert results[0].status == "complete"

        # Verify output dimensions
        img = Image.open(results[0].output_path)
        assert img.size == (2048, 7200)
        assert img.getpixel((25, 144)) == (116, 120, 119, 255)
        assert img.getpixel((25 + 49, 216)) == (116, 120, 119, 255)
        assert img.getpixel((25, 216)) == (0, 0, 0, 0)


# Long Stop List Tests

def test_generate_dpip_long_stop_list_empty_lines():
    """Test long-stop-list generation fails with no lines."""
    with tempfile.TemporaryDirectory() as tmpdir:
        tmpdir_path = Path(tmpdir)
        output_dir = tmpdir_path / "dpip_long_stop_list"
        fonts = _mock_font_assets()
        templates = _create_synthetic_templates(tmpdir_path)

        dpip_input = DPIPLongInput(lines=(), effective_stops=(), translations={})

        results = generate_dpip_long_stop_list(
            dpip_input=dpip_input,
            output_stem="test",
            output_dir=output_dir,
            fonts=fonts,
            templates=templates,
        )

        assert len(results) == 1
        assert results[0].status == "failed"
        assert "No lines" in results[0].warnings[0]


def test_generate_dpip_long_stop_list_101_lines_exceeds_maximum():
    """Test long-stop-list generation fails with 101 raw lines (exceeds maximum)."""
    with tempfile.TemporaryDirectory() as tmpdir:
        tmpdir_path = Path(tmpdir)
        output_dir = tmpdir_path / "dpip_long_stop_list"
        fonts = _mock_font_assets()
        templates = _create_synthetic_templates(tmpdir_path)

        lines = tuple([f"stop{i}" for i in range(101)])
        effective_stops = tuple([f"stop{i}" for i in range(101)])
        translations = {f"stop{i}": (f"站{i}", f"Stop {i}") for i in range(101)}

        dpip_input = DPIPLongInput(lines, effective_stops, translations)

        results = generate_dpip_long_stop_list(
            dpip_input=dpip_input,
            output_stem="test",
            output_dir=output_dir,
            fonts=fonts,
            templates=templates,
        )

        assert len(results) == 1
        assert results[0].status == "failed"
        assert "exceeds maximum 100" in results[0].warnings[0]


@pytest.mark.skipif(
    not _fonts_are_valid(),
    reason="DejaVu fonts not available"
)
def test_generate_dpip_long_stop_list_with_control_markers():
    """Test long-stop-list generation handles control markers ('-', '=', '.', newline)."""
    with tempfile.TemporaryDirectory() as tmpdir:
        tmpdir_path = Path(tmpdir)
        output_dir = tmpdir_path / "dpip_long_stop_list"
        fonts = _mock_font_assets()
        templates = _create_synthetic_templates(tmpdir_path)

        # Lines with control markers: '-' start, stop names, '\n' pass, '.' dot, '=' end
        lines = ("-", "stop1", "stop2", "", ".", "stop3", "=")
        effective_stops = ("stop1", "stop2", "stop3")
        translations = {
            "stop1": ("站1", "Stop 1"),
            "stop2": ("站2", "Stop 2"),
            "stop3": ("站3", "Stop 3"),
        }

        dpip_input = DPIPLongInput(lines, effective_stops, translations)

        results = generate_dpip_long_stop_list(
            dpip_input=dpip_input,
            output_stem="test",
            output_dir=output_dir,
            fonts=fonts,
            templates=templates,
        )

        assert len(results) == 1
        assert results[0].status == "complete"

        # Verify output dimensions
        img = Image.open(results[0].output_path)
        assert img.size == (1906, 3002)
        assert img.getpixel((0, 5)) == (0, 0, 0, 0)  # Header artwork
        assert img.getpixel((0, 106)) == (200, 200, 200, 255)
        assert img.getpixel((0, 249)) == (150, 150, 150, 255)  # Pass row
        assert img.getpixel((0, 321)) == (200, 200, 200, 255)
        assert img.getpixel((0, 458)) == (0, 0, 0, 0)  # End artwork


@pytest.mark.skipif(
    not _fonts_are_valid(),
    reason="DejaVu fonts not available"
)
def test_generate_dpip_long_stop_list_uses_transparent_text():
    """Test long-stop-list generation uses RGBA transparent (0,0,0,0) text fill."""
    with tempfile.TemporaryDirectory() as tmpdir:
        tmpdir_path = Path(tmpdir)
        output_dir = tmpdir_path / "dpip_long_stop_list"
        fonts = _mock_font_assets()
        templates = _create_synthetic_templates(tmpdir_path)

        lines = ("-", "stop1", "=")
        effective_stops = ("stop1",)
        translations = {"stop1": ("站1", "Stop 1")}

        dpip_input = DPIPLongInput(lines, effective_stops, translations)

        results = generate_dpip_long_stop_list(
            dpip_input=dpip_input,
            output_stem="test",
            output_dir=output_dir,
            fonts=fonts,
            templates=templates,
        )

        assert len(results) == 1
        assert results[0].status == "complete"

        # Verify RGBA mode output
        img = Image.open(results[0].output_path)
        assert img.mode == "RGBA"
        assert img.crop((131, 106, 921, 178)).getchannel("A").getextrema() == (0, 255)


def test_font_shrinks_below_ten_without_returning_overflow():
    from app.kmb_hof.textures.dpip_long import _auto_scale_text, _textsize

    font = _auto_scale_text("WWWWWWWWWW", 20, 40, str(_mock_font_assets().ms_jhenghei_bold))
    assert font.size < 10
    assert _textsize("WWWWWWWWWW", font)[0] <= 40
    with pytest.raises(Exception, match="fit"):
        _auto_scale_text("W" * 100, 20, 1, str(_mock_font_assets().ms_jhenghei_bold))


def test_stop_list_fits_using_reference_bbox_width():
    from app.kmb_hof.textures.dpip_long import _auto_scale_text

    # At 50px, 57 j's have a 789px mask but a 793px bbox, including bearings.
    font = _auto_scale_text("j" * 57, 50, 790, str(_mock_font_assets().ms_jhenghei_bold), bbox_width=True)
    assert font.size == 49


def test_textsize_uses_bbox_when_mask_layout_fails():
    from app.kmb_hof.textures.dpip_long import _textsize

    class LayoutFailure:
        def getmask(self, text):
            raise ValueError("raqm_layout")

        def getbbox(self, text):
            return (2, 3, 12, 18)

    assert _textsize("A", LayoutFailure()) == (10, 15)


def test_roll_geometry_is_visible_in_color_columns_and_dot_positions(tmp_path):
    templates = _create_synthetic_templates(tmp_path)
    data = DPIPLongInput(("-",) + ("A",) * 37 + (".",) * 6 + ("B", "="), (), {})
    color, *extra = generate_dpip_long_color(data, "test", tmp_path / "color", None, templates)
    assert color.status == "complete" and len(extra) == 1
    with Image.open(color.output_path) as image:
        # Header plus 37 stops follow two blank columns; roll inserts three 42px columns.
        assert image.getpixel((0, 0)) == (225, 230, 237)
        assert image.getpixel((6, 1)) == (116, 120, 119)
        assert image.getpixel((6, 2)) == (225, 230, 237)
        assert image.getpixel((80, 41)) == (116, 120, 119)
        assert image.getpixel((80, 42)) == (225, 230, 237)
        assert image.getpixel((86, 4)) == (116, 120, 119)
        assert image.getpixel((86, 5)) == (225, 230, 237)
    dot, = generate_dpip_long_dot(data, "test", tmp_path / "dot", None, templates)
    assert dot.status == "complete"
    with Image.open(dot.output_path) as image:
        assert image.getpixel((25 + 2 * 49, 144 + 37 * 72)) == (116, 120, 119, 255)
        assert image.getpixel((25 + 37 * 49, 144 + 37 * 72)) == (0, 0, 0, 0)


def test_stop_list_three_pages_preserve_row_types_without_overwriting(tmp_path):
    templates = _create_synthetic_templates(tmp_path)
    data = DPIPLongInput(("-",) + ("A",) * 40 + ("",) + ("A",) * 40 + ("=",), (), {"A": ("A", "A")})
    results = generate_dpip_long_stop_list(data, "test", tmp_path / "output", _mock_font_assets(), templates)
    assert [result.output_path.name for result in results] == ["test.png", "test_2.png", "test_3.png"]
    assert all(result.status == "complete" for result in results)
    for result, pixel in zip(results, ((200, 200, 200, 255), (150, 150, 150, 255), (225, 230, 237, 255))):
        with Image.open(result.output_path) as image:
            assert image.getpixel((0, 34)) == pixel


@pytest.mark.skipif(
    not _fonts_are_valid(),
    reason="DejaVu fonts not available"
)
def test_generate_dpip_long_stop_list_multi_page():
    """Test long-stop-list generation splits into multiple pages at 41 lines per page."""
    with tempfile.TemporaryDirectory() as tmpdir:
        tmpdir_path = Path(tmpdir)
        output_dir = tmpdir_path / "dpip_long_stop_list"
        fonts = _mock_font_assets()
        templates = _create_synthetic_templates(tmpdir_path)

        lines = tuple([f"stop{i}" for i in range(50)])
        effective_stops = tuple([f"stop{i}" for i in range(50)])
        translations = {f"stop{i}": (f"站{i}", f"Stop {i}") for i in range(50)}

        dpip_input = DPIPLongInput(lines, effective_stops, translations)

        results = generate_dpip_long_stop_list(
            dpip_input=dpip_input,
            output_stem="test",
            output_dir=output_dir,
            fonts=fonts,
            templates=templates,
        )

        # 50 lines -> ceil(50/41) = 2 pages
        assert len(results) == 2
        assert all(r.status == "complete" for r in results)
        assert results[0].output_path.name == "test.png"
        assert results[1].output_path.name == "test_2.png"


@pytest.mark.skipif(
    not _fonts_are_valid(),
    reason="DejaVu fonts not available"
)
def test_generate_dpip_long_stop_list_with_runtime_target_dir():
    """Test long-stop-list generation uses planner-provided target directory with numbered pages."""
    with tempfile.TemporaryDirectory() as tmpdir:
        tmpdir_path = Path(tmpdir)
        target_dir = tmpdir_path / "LONG_5_stop" / "31"
        fonts = _mock_font_assets()
        templates = _create_synthetic_templates(tmpdir_path)

        lines = tuple([f"stop{i}" for i in range(12)])
        effective_stops = tuple([f"stop{i}" for i in range(12)])
        translations = {f"stop{i}": (f"站{i}", f"Stop {i}") for i in range(12)}

        dpip_input = DPIPLongInput(lines, effective_stops, translations)

        results = generate_dpip_long_stop_list(
            dpip_input=dpip_input,
            output_stem="31",
            target_dir=target_dir,
            fonts=fonts,
            templates=templates,
        )

        # Verify pages were created at runtime path with page indices
        assert len(results) >= 1
        for idx, result in enumerate(results):
            expected_path = target_dir / f"{idx + 1:02d}.png"
            assert result.output_path == expected_path
            assert expected_path.exists()
