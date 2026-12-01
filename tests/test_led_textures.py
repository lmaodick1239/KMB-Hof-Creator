"""LED marker decoding, page layout, and planner/renderer boundaries."""

from pathlib import Path

import pytest
from PIL import Image, ImageFont

from app.kmb_hof.textures.common import FontAssets, check_template_assets
from app.kmb_hof.textures.led import generate_led8_item, led_pages

FIXTURES_DIR = Path(__file__).parent / "fixtures" / "test_assets"


@pytest.mark.parametrize(
    "stop_name, chi_text, expected_8w, expected_6w",
    [
        ("Central", "中環", ["中環"], ["中環"]),
        ("_Central", "中環", ["中環"], ["中環"]),
        ("_!Central", "中環@西環", ["中環", "西環"], ["中環", "西環"]),
        ("!!Central", "中環@西環@北環", ["中環", "西環", "北環"], ["中環", "西環", "北環"]),
        ("~Central", "中環@西環", ["中環西環"], ["中環", "西環"]),
        ("_!~Central", "中環@西環@北環", ["中環西環", "北環"], ["中環", "西環", "北環"]),
        ("Central", "", [""], [""]),
        ("!!Central", "中環@西環", ["中環", "西環", ""], ["中環", "西環", ""]),
    ],
    ids=["single", "autoskip", "two-pages", "three-pages", "different-two", "different-three-autoskip", "empty", "missing-page"],
)
def test_led_markers_select_both_page_layouts(stop_name, chi_text, expected_8w, expected_6w):
    assert led_pages(stop_name, chi_text, six_word=False) == expected_8w
    assert led_pages(stop_name, chi_text, six_word=True) == expected_6w


def test_led_multipage_output_preserves_runtime_path_and_skips_blank_tail(tmp_path):
    font = Path(ImageFont.truetype("DejaVuSans.ttf", 10).path)
    target = tmp_path / "GX7767Electronics/GX7767_GPSHoilun/mon/~31_SL.bmp"
    results = generate_led8_item(
        "!!Station", "A@B@", "unused", FontAssets(font, font), check_template_assets(FIXTURES_DIR),
        target_path=target,
    )
    assert [r.output_path for r in results] == [target, target.with_stem("~31_SL_2")]
    assert all(r.status == "complete" for r in results)
    for result in results:
        with Image.open(result.output_path) as image:
            assert (image.format, image.mode, image.size) == ("BMP", "RGB", (896, 224))
    assert not target.with_stem("~31_SL_3").exists()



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



@pytest.mark.parametrize("runner, name_tc", [
    ("_run_led8_family", ""),
    ("_run_led6_family", "~"),
], ids=["8word-empty", "6word-tilde-only"])
def test_led_blank_page_one_fails_explicitly_with_a_reason(runner, name_tc, tmp_path):
    """A blank (or ~-only) name has no page 1 text: the generator fails with a reason, never skips silently."""
    from app.kmb_hof import generation

    results = getattr(generation, runner)(_led_view(name_tc), object(), object(), tmp_path)
    assert [r.status for r in results] == ["failed", "failed"]  # autoskip twin and ordinary identity
    assert all("No page 1 text" in r.warnings[0] and "blank" in r.warnings[0] for r in results)
    assert all(len(r.output_paths) == 1 and not r.output_paths[0].exists() for r in results)
    assert not any(tmp_path.rglob("*.bmp"))
