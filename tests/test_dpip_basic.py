"""Basic DPIP rendering, blank fallback, and trip-page numbering."""

from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image, ImageFont

from app.kmb_hof.textures import dpip_basic
from app.kmb_hof.textures.common import FontAssets, TemplateAssets, check_template_assets
from app.kmb_hof.textures.dpip_basic import generate_dpip_8word_item

FIXTURES_DIR = Path(__file__).parent / "fixtures" / "test_assets"


@pytest.mark.parametrize("family", ["3stop", "5stop"])
def test_stop_rendering_normalizes_separators_and_uses_the_expected_canvas(family, monkeypatch, tmp_path):
    base, end = tmp_path / "base.png", tmp_path / "end.png"
    Image.new("RGB", (1094, 934), "white").save(base)
    Image.new("RGB", (1094, 384), "red").save(end)
    drawn, canvases = [], []

    class Font:
        size = 100

    class Draw:
        def __init__(self, image):
            canvases.append(image.size)

        def text(self, position, text, **kwargs):
            drawn.append(text)

    monkeypatch.setattr(dpip_basic.ImageFont, "truetype", lambda *args, **kwargs: Font())
    monkeypatch.setattr(dpip_basic, "_textsize", lambda text, font: (1, 1))
    monkeypatch.setattr(dpip_basic.ImageDraw, "Draw", Draw)
    fonts = FontAssets(base, base)
    templates = TemplateAssets(base, base, base, base, end, base, base, base, base, base, base, base, base)
    target = tmp_path / "runtime" / "~31_SL"
    if family == "3stop":
        result = dpip_basic.generate_dpip_3stop_item(
            "中@環|碼頭", "  Central @  Ferry|Pier  ", "unused", fonts, templates,
            target_dir=target, page_index=7,
        )
        expected_path, expected_size = target / "07.png", (2598, 558)
    else:
        result = dpip_basic.generate_dpip_5stop_item(
            "中@環|碼頭", "Central|Ferry", "unused", fonts, templates,
            target_path=target / "custom.png",
        )
        expected_path, expected_size = target / "custom.png", (1094, 934)
    assert result.status == "complete", result.warnings
    assert result.output_path == expected_path
    assert drawn == ["中環碼頭", "Central Ferry Pier" if family == "3stop" else "Central Ferry"]
    assert canvases == [expected_size]
    with Image.open(result.output_path) as image:
        assert image.size == expected_size
        assert image.getpixel((0, 0)) == ((225, 230, 237) if family == "3stop" else (255, 255, 255))


def test_8word_pages_preserve_target_marker_and_copy_blank_page(tmp_path, monkeypatch):
    font = ImageFont.load_default(size=20)
    monkeypatch.setattr(dpip_basic.ImageFont, "truetype", lambda *a, **k: font)
    rail = FIXTURES_DIR / "templates" / "rail.png"
    target = tmp_path / "runtime" / "~31_SL.png"
    results = generate_dpip_8word_item(
        stop_name="Pier", eng_text="Pier", chi_text="ab>  >cd", output_stem="unused",
        target_path=target, fonts=SimpleNamespace(ms_jhenghei_bold=tmp_path / "f.ttf"),
        templates=SimpleNamespace(dpip_rail=rail),
    )
    assert [r.output_path for r in results] == [target, target.with_stem("~31_SL_2"), target.with_stem("~31_SL_3")]
    assert all(r.status == "complete" and r.output_path.exists() for r in results)
    assert results[1].output_path.read_bytes() == rail.read_bytes()


def test_8word_blank_text_copies_rail_without_loading_fonts(tmp_path):
    rail = FIXTURES_DIR / "templates" / "rail.png"
    results = generate_dpip_8word_item(
        stop_name="Pier", eng_text="Pier", chi_text="  ", output_stem="unused",
        target_path=tmp_path / "Pier.png", fonts=SimpleNamespace(ms_jhenghei_bold=tmp_path / "missing.ttf"),
        templates=SimpleNamespace(dpip_rail=rail),
    )
    assert [r.status for r in results] == ["complete"]
    assert results[0].output_path.read_bytes() == rail.read_bytes()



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
    with Image.open(templates.dpip_5stop_end) as end, Image.open(trip_dir / "02.png") as last:
        assert last.getpixel((10, 560)) == end.convert("RGB").getpixel((10, 10))



def test_seed_trip_pages_missing_end_page_raises(tmp_path):
    from app.kmb_hof.textures.common import check_template_assets
    from app.kmb_hof.textures.dpip_basic import seed_dpip_trip_pages

    templates = check_template_assets(FIXTURES_DIR)
    with pytest.raises(FileNotFoundError):
        seed_dpip_trip_pages(tmp_path, templates, leading_blanks=1, last_page=2, trailing_blanks=4, end_on_last=True)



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
