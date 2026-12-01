"""Long DPIP rendering, page encoding, and reference artwork geometry."""

from pathlib import Path

import pytest
from PIL import Image, ImageFont

from app.kmb_hof.textures.common import FontAssets, TemplateAssets, check_template_assets
from app.kmb_hof.textures.dpip_long import (
    generate_dpip_long_color,
    generate_dpip_long_dot,
    generate_dpip_long_route,
    generate_dpip_long_stop_list,
)
from app.kmb_hof.textures.dpip_long_input import DPIPLongInput



def _mock_font_assets() -> FontAssets:
    """Create font assets using installed DejaVuSans.ttf for testing."""
    dejavu_path = Path(ImageFont.truetype("DejaVuSans.ttf", 10).path)
    return FontAssets(
        ms_jhenghei_bold=dejavu_path,
        new_kailun_mingliu=dejavu_path,
    )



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
def test_identical_long_pages_encode_once(monkeypatch, tmp_path, renderer):
    templates = _create_synthetic_templates(tmp_path)
    lines = tuple(f"stop{i}" for i in range(83))
    data = DPIPLongInput(lines, lines, {})
    output_dir = tmp_path / "output"
    encoded_paths = []
    real_save = Image.Image.save

    def track_save(image, path, *args, **kwargs):
        encoded_paths.append(Path(path))
        return real_save(image, path, *args, **kwargs)

    monkeypatch.setattr(Image.Image, "save", track_save)
    results = renderer(data, "test", output_dir, None, templates)

    assert [result.output_path for result in results] == [output_dir / name for name in ("test.png", "test_2.png", "test_3.png")]
    assert all(result.status == "complete" and not result.warnings for result in results)
    contents = [result.output_path.read_bytes() for result in results]
    assert contents[0].startswith(b"\x89PNG\r\n\x1a\n")
    assert all(content == contents[0] for content in contents)
    assert encoded_paths == [output_dir / "test.png"]
    with Image.open(results[0].output_path) as image:
        if renderer is generate_dpip_long_color:
            assert (image.mode, image.size) == ("RGB", (2048, 100))
            assert image.getpixel((4, 0)) == (116, 120, 119)
        else:
            assert (image.mode, image.size) == ("RGBA", (2048, 7200))
            assert image.getpixel((25, 144)) == (116, 120, 119, 255)
            assert image.getpixel((25 + 49, 216)) == (116, 120, 119, 255)
            assert image.getpixel((25, 216)) == (0, 0, 0, 0)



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



@pytest.mark.parametrize("runtime", [False, True], ids=["legacy-suffixes", "numbered-runtime"])
def test_stop_list_three_pages_preserve_row_types_without_overwriting(tmp_path, runtime):
    templates = _create_synthetic_templates(tmp_path)
    data = DPIPLongInput(("-",) + ("A",) * 40 + ("",) + ("A",) * 40 + ("=",), (), {"A": ("A", "A")})
    output = tmp_path / "runtime" / "~31_SL"
    results = generate_dpip_long_stop_list(
        data, "test", None if runtime else output, _mock_font_assets(), templates,
        target_dir=output if runtime else None,
    )
    names = ["01.png", "02.png", "03.png"] if runtime else ["test.png", "test_2.png", "test_3.png"]
    assert [result.output_path for result in results] == [output / name for name in names]
    assert all(result.status == "complete" for result in results)
    for result, pixel in zip(results, ((200, 200, 200, 255), (150, 150, 150, 255), (225, 230, 237, 255))):
        with Image.open(result.output_path) as image:
            assert image.getpixel((0, 34)) == pixel



@pytest.mark.parametrize("route, destination, warning", [
    ("", "中環", "Route text empty, cannot generate long-route"),
    ("1", "", "Destination Chinese text empty, cannot generate long-route"),
])
def test_long_route_rejects_missing_text(tmp_path, route, destination, warning):
    target = tmp_path / "test.png"
    result = generate_dpip_long_route(route, destination, "Central", "unused", object(), object(), target_path=target)
    assert (result.status, result.output_path, result.warnings) == ("failed", target, (warning,))
    assert not target.exists()


def test_long_route_preserves_template_and_draws_route_text(tmp_path):
    templates = _create_synthetic_templates(tmp_path)
    result = generate_dpip_long_route(
        "31", "石籬", "Shek Lei", "unused", _mock_font_assets(), templates,
        target_path=tmp_path / "runtime" / "~31_SL.png",
    )
    assert result.status == "complete", result.warnings
    with Image.open(result.output_path) as image:
        assert image.size == (2598, 755)
        assert image.getpixel((0, 0)) == (50, 50, 50)
        assert any(color == (225, 230, 237) for _, color in image.crop((1500, 10, 1680, 140)).getcolors())


@pytest.mark.parametrize("renderer, family", [
    (generate_dpip_long_color, "color"),
    (generate_dpip_long_dot, "dot"),
    (generate_dpip_long_stop_list, "stop-list"),
])
def test_long_renderers_report_empty_and_over_limit_inputs(tmp_path, renderer, family):
    output = tmp_path / family
    result, = renderer(DPIPLongInput((), (), {}), "test", output, object(), object())
    assert (result.status, result.output_path, result.warnings) == (
        "failed", output / "test.png", (f"No lines, cannot generate long-{family}",),
    )
    result, = renderer(DPIPLongInput(("A",) * 101, (), {}), "test", output, object(), object())
    assert (result.status, result.output_path, result.warnings) == (
        "failed", output / "test.png", ("Route has 101 raw lines, exceeds maximum 100",),
    )
    assert not result.output_path.exists()


def test_stop_list_controls_preserve_artwork_and_transparent_text(tmp_path):
    templates = _create_synthetic_templates(tmp_path)
    data = DPIPLongInput(
        ("-", "stop1", "stop2", "", ".", "stop3", "="), ("stop1", "stop2", "stop3"),
        {f"stop{i}": (f"站{i}", f"Stop {i}") for i in range(1, 4)},
    )
    result, = generate_dpip_long_stop_list(data, "test", tmp_path / "output", _mock_font_assets(), templates)
    assert result.status == "complete", result.warnings
    with Image.open(result.output_path) as image:
        assert image.size == (1906, 3002)
        assert image.mode == "RGBA"
        assert image.getpixel((0, 5)) == (0, 0, 0, 0)
        assert image.getpixel((0, 106)) == (200, 200, 200, 255)
        assert image.getpixel((0, 249)) == (150, 150, 150, 255)
        assert image.getpixel((0, 321)) == (200, 200, 200, 255)
        assert image.getpixel((0, 458)) == (0, 0, 0, 0)
        assert image.crop((131, 106, 921, 178)).getchannel("A").getextrema() == (0, 255)
