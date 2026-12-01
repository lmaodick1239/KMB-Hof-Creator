"""Texture preflight and compatibility adapters keep their public contracts."""

from pathlib import Path

import pytest

from app.kmb_hof.textures.common import (
    AssetValidationError,
    InvalidNameError,
    TemplateAssets,
    TextureGeneratorInput,
    build_generator_input,
    check_font_assets,
    check_template_assets,
    normalize_output_name,
    safe_normalize_output_name,
)

FIXTURES_DIR = Path(__file__).parent / "fixtures" / "test_assets"


def test_output_name_wrapper_preserves_identity_and_only_replaces_unsafe_characters():
    for name, expected in (
        ("Central Station", "Central Station"),
        ("_!KWUN TONG TOWN CENTRE", "_!KWUN TONG TOWN CENTRE"),
        ("!!A B C!", "!!A B C!"),
        ("~31_PIT", "~31_PIT"),
        ("A/B", "A_B"),
        ("Central/Station-East", "Central_Station-East"),
        ('a\\b:c*d?e"f<g>h|i\x07j', "a_b_c_d_e_f_g_h_i_j"),
        ("Central    Station", "Central    Station"),
        ("  Central Station  ", "  Central Station  "),
    ):
        assert normalize_output_name(name) == expected, name


@pytest.mark.parametrize("text", ["", "   ", "CON", "COM1", "con", "Central/../Station", "../../etc/passwd"])
def test_invalid_output_names_raise_or_use_the_fallback(text):
    with pytest.raises(InvalidNameError, match="Invalid output name"):
        normalize_output_name(text)
    assert safe_normalize_output_name(text, "S001") == "S001"


def test_font_preflight_distinguishes_missing_and_unreadable_assets(tmp_path):
    with pytest.raises(AssetValidationError, match="Required font assets missing"):
        check_font_assets(tmp_path)
    fonts = tmp_path / "fonts"
    fonts.mkdir()
    for name in ("MicrosoftJhengHei-Bold.ttf", "NewKailun_MingLiU.ttf"):
        (fonts / name).write_bytes(b"not a font")
    with pytest.raises(AssetValidationError, match="Font asset unreadable"):
        check_font_assets(tmp_path)


def test_template_preflight_rejects_missing_files_and_returns_each_template(tmp_path):
    with pytest.raises(AssetValidationError, match="Required template assets missing"):
        check_template_assets(tmp_path)
    root = FIXTURES_DIR / "templates"
    assert check_template_assets(FIXTURES_DIR) == TemplateAssets(
        led_pixel=root / "pixel.png",
        dpip_rail=root / "rail.png",
        dpip_3stop_blank=root / "blank_3stop.png",
        dpip_5stop_base=root / "base_5stop.png",
        dpip_5stop_end=root / "end_5stop.png",
        dpip_long_route_base=root / "longRoute_Base.png",
        dpip_long_color_base=root / "longColor_Base.png",
        dpip_long_dot=root / "longDot.png",
        dpip_long_stop_head=root / "longStop_Head.png",
        dpip_long_stop_stop=root / "longStop_Stop.png",
        dpip_long_stop_pass=root / "longStop_Pass.png",
        dpip_long_stop_end=root / "longStop_End.png",
        dpip_long_stop_row=root / "longStop_Row.png",
    )


@pytest.mark.parametrize("name_tc,name_en,base,stem", [
    ("中環", "Central Station", "Central Station", "Central Station"),
    ("中環", "", "S001", "S001"),
    ("中環|西環", "Central|Western", "Central|Western", "!Central Western"),
    ("中環@西環@北角", "Central@Western>North", "Central@Western>North", "!!Central Western North!"),
])
def test_generator_input_preserves_source_names_but_uses_a_runtime_stem(name_tc, name_en, base, stem):
    assert build_generator_input("S001", name_tc, name_en) == TextureGeneratorInput(base, name_tc, name_en, stem)
