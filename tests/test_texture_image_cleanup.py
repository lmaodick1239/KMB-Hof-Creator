"""Image buffers and template files must not outlive a rendering call or page."""

import shutil
import sys
import weakref
from contextlib import closing
from dataclasses import fields
from pathlib import Path

import pytest
from PIL import Image, ImageDraw, ImageFont

from app.kmb_hof.textures import dpip_basic, dpip_long, led
from app.kmb_hof.textures.common import FontAssets, TemplateAssets
from app.kmb_hof.textures.dpip_long_input import DPIPLongInput


@pytest.fixture
def assets(tmp_path):
    paths = {}
    for field in fields(TemplateAssets):
        path = tmp_path / f"{field.name}.png"
        size = (8, 560) if field.name == "dpip_3stop_blank" else (8, 8)
        with closing(Image.new("RGB", size, "white")) as image:
            image.save(path)
        paths[field.name] = path
    font_path = Path(ImageFont.truetype("DejaVuSans.ttf", 10).path)
    return FontAssets(font_path, font_path), TemplateAssets(**paths)


def _render(family, tmp_path, fonts, templates):
    target = tmp_path / "output.png"
    lines = tuple(["-", *[f"stop{i}" for i in range(42)], "="])
    dpip_input = DPIPLongInput(lines, lines[1:-1], {})
    if family in ("led8", "led6"):
        renderer = led.generate_led8_item if family == "led8" else led.generate_led6_item
        return renderer("!Stop", "First@Second", "unused", fonts, templates, target_path=target.with_suffix(".bmp"))
    if family == "8word":
        return dpip_basic.generate_dpip_8word_item("Stop", "Stop", "First@Second", "unused", fonts, templates, target_path=target)
    if family == "3stop":
        return [dpip_basic.generate_dpip_3stop_item("Stop", "Stop", "unused", fonts, templates, target_dir=tmp_path, page_index=1)]
    if family == "5stop":
        return [dpip_basic.generate_dpip_5stop_item("Stop", "Stop", "unused", fonts, templates, target_path=target)]
    if family == "route":
        return [dpip_long.generate_dpip_long_route("1", "Stop", "Stop", "unused", fonts, templates, target_path=target)]
    if family == "color":
        return dpip_long.generate_dpip_long_color(dpip_input, "output", tmp_path, fonts, templates)
    if family == "dot":
        return dpip_long.generate_dpip_long_dot(dpip_input, "output", tmp_path, fonts, templates)
    if family == "stop_list":
        return dpip_long.generate_dpip_long_stop_list(dpip_input, "output", tmp_path, fonts, templates)
    return dpip_basic.seed_dpip_trip_pages(tmp_path, templates, 1, 0, 0, end_on_last=True)


def _is_closed(image):
    try:
        image.getpixel((0, 0))
    except ValueError:
        return True
    return False


@pytest.mark.parametrize(("family", "failure"), [
    (family, failure)
    for family in ("led8", "led6", "8word", "3stop", "5stop", "route", "color", "dot", "stop_list", "seed")
    for failure in (None, "save", "draw")
    if failure != "draw" or family in ("led8", "led6", "8word", "3stop", "5stop", "route", "stop_list")
] + [
    (family, "open") for family in ("led8", "led6", "5stop", "route", "color", "dot", "stop_list", "seed")
] + [
    (family, "copyfile") for family in ("color", "dot")
] + [(family, "convert") for family in ("5stop", "seed")] + [
    (family, "copy") for family in ("route", "color", "dot", "stop_list")
])
def test_rendering_closes_image_buffers_and_files(monkeypatch, tmp_path, assets, family, failure):
    fonts, templates = assets
    images = {}
    files = []
    draws = []
    peak_canvases = 0
    peak_draws = 0
    open_calls = 0

    real_draw = ImageDraw.Draw

    def track_draw(*args, **kwargs):
        nonlocal peak_draws
        draw = real_draw(*args, **kwargs)
        draws.append(weakref.ref(draw))
        peak_draws = max(peak_draws, sum(reference() is not None for reference in draws))
        return draw

    monkeypatch.setattr(ImageDraw, "Draw", track_draw)

    def track(function, operation):
        def wrapped(*args, **kwargs):
            nonlocal peak_canvases, open_calls
            if sys._getframe(1).f_globals.get("__name__") not in (led.__name__, dpip_basic.__name__, dpip_long.__name__):
                return function(*args, **kwargs)
            if operation == "open":
                open_calls += 1
                fail_at = 2 if family in ("stop_list", "seed") else 1
                if failure == "open" and open_calls == fail_at:
                    raise OSError("template unavailable")
            if operation in ("convert", "copy") and failure == operation:
                raise OSError(f"{operation} failed")
            image = function(*args, **kwargs)
            images[id(image)] = image
            if operation == "open" and image.fp is not None:
                files.append(image.fp)
            if operation == "new":
                peak_canvases = max(peak_canvases, sum(
                    other.size == image.size and not _is_closed(other)
                    for other in images.values()
                ))
            return image
        return wrapped

    for owner, operation in ((Image, "new"), (Image, "open"), (Image.Image, "copy"), (Image.Image, "convert")):
        monkeypatch.setattr(owner, operation, track(getattr(owner, operation), operation))
    if failure in ("save", "draw", "copyfile"):
        def fail_operation(*args, **kwargs):
            raise OSError(f"{failure} failed")
        if failure == "save":
            monkeypatch.setattr(Image.Image, "save", fail_operation)
        elif failure == "copyfile":
            monkeypatch.setattr(shutil, "copyfile", fail_operation)
        else:
            monkeypatch.setattr(ImageDraw.ImageDraw, "text", fail_operation)

    try:
        try:
            results = _render(family, tmp_path, fonts, templates)
        except (led.LEDGenerationError, OSError):
            assert failure is not None
            assert family in ("led8", "led6", "seed")
        else:
            if failure is None and family != "seed":
                assert all(result.status == "complete" for result in results)
            if failure in ("save", "copyfile") and family != "seed":
                assert all(result.status == "failed" for result in results)
                assert all(f"{failure} failed" in result.warnings[0] for result in results)
            if failure == "copyfile":
                assert len(results) == 1
                assert results[0].output_path == tmp_path / "output.png"
                assert results[0].warnings == (f"Failed to render long-{family}: copyfile failed",)
                assert results[0].output_path.is_file()

        if failure != "open":
            assert images
        assert all(file.closed for file in files)
        assert all(_is_closed(image) for image in images.values())
        if family in ("8word", "stop_list"):
            assert peak_canvases <= 1
            assert peak_draws <= 1
    finally:
        for image in images.values():
            image.close()
