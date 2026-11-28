"""Large DPIP pages use fast PNG encoding without changing rendered content."""

from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image, ImageFont

from app.kmb_hof.textures import dpip_basic
from app.kmb_hof.textures.common import FontAssets, check_font_assets, check_template_assets


ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures" / "test_assets"
LICENSED_ASSETS = ROOT / ".gitignorefolder" / "NF" / "assets"


def _assets(source):
    if source == "licensed":
        if not (LICENSED_ASSETS / "fonts" / "MicrosoftJhengHei-Bold.ttf").is_file():
            pytest.skip("Local licensed DPIP assets are unavailable")
        return check_font_assets(LICENSED_ASSETS), check_template_assets(LICENSED_ASSETS)
    font = Path(ImageFont.truetype("DejaVuSans.ttf", 10).path)
    return FontAssets(font, font), check_template_assets(FIXTURES)


def _render(family, target_dir, fonts, templates, chi_text, eng_text, page_index):
    if family == "3stop":
        return dpip_basic.generate_dpip_3stop_item(
            chi_text, eng_text, "unused", fonts, templates,
            target_dir=target_dir, page_index=page_index,
        )
    return dpip_basic.generate_dpip_5stop_item(
        chi_text, eng_text, "unused", fonts, templates,
        target_path=target_dir / f"{page_index:02d}.png",
    )


@pytest.mark.parametrize("family", ["3stop", "5stop"])
@pytest.mark.parametrize("asset_source", ["portable", "licensed"])
def test_large_dpip_png_uses_fast_lossless_encoding(monkeypatch, tmp_path, family, asset_source):
    """Removing fast encoding or changing pixels/mode/size must fail this contract."""
    fonts, templates = _assets(asset_source)
    real_save = Image.Image.save
    reference_pngs = []
    save_options = []

    def save_with_reference(image, path, format=None, **options):
        reference = BytesIO()
        real_save(image, reference, format="PNG", compress_level=6)
        reference_pngs.append(reference.getvalue())
        save_options.append(options)
        return real_save(image, path, format=format, **options)

    monkeypatch.setattr(Image.Image, "save", save_with_reference)
    rendered_pixels = []
    for index, (chi_text, eng_text) in enumerate([
        ("長沙灣", "CHEUNG SHA WAN"),
        ("@荃灣|如心廣場", "TSUEN WAN|NINA TOWER"),
    ], start=7):
        result = _render(family, tmp_path, fonts, templates, chi_text, eng_text, index)
        assert result.status == "complete"
        assert result.warnings == ()
        assert result.output_path == tmp_path / f"{index:02d}.png"
        with Image.open(BytesIO(reference_pngs[-1])) as reference, Image.open(result.output_path) as actual:
            assert actual.format == "PNG"
            assert actual.mode == reference.mode == "RGB"
            assert actual.size == reference.size
            if family == "3stop":
                assert actual.size == (2598, 558)
            else:
                with Image.open(templates.dpip_5stop_base) as template:
                    assert actual.size == template.size
            pixels = actual.tobytes()
            assert pixels == reference.tobytes()
            rendered_pixels.append(pixels)

    assert rendered_pixels[0] != rendered_pixels[1], "Different stop pages must retain their own content"
    assert len(save_options) == 2
    assert all(1 <= options.get("compress_level", 6) <= 3 for options in save_options)
    assert all(not options.get("optimize", False) for options in save_options)


@pytest.mark.parametrize("family", ["3stop", "5stop"])
def test_fast_dpip_encoding_preserves_save_failure_and_closes_canvas(monkeypatch, tmp_path, family):
    fonts, templates = _assets("portable")
    canvases = []

    def fail_save(image, *args, **kwargs):
        canvases.append(image)
        raise OSError("PNG encoder failed")

    monkeypatch.setattr(Image.Image, "save", fail_save)
    result = _render(family, tmp_path, fonts, templates, "長沙灣", "CHEUNG SHA WAN", 7)

    assert result.status == "failed"
    assert result.warnings == (f"Failed to render {family.removesuffix('stop')}-stop: PNG encoder failed",)
    assert result.output_path == tmp_path / "07.png"
    assert not result.output_path.exists()
    assert len(canvases) == 1
    with pytest.raises(ValueError):
        canvases[0].getpixel((0, 0))
