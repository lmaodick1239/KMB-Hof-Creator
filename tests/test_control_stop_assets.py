"""Control stops are autoskip-only and retain explicit display pages."""

from pathlib import Path

import pytest
from PIL import ImageFont

from app.kmb_hof import generation
from app.kmb_hof.hof_builder import build_hof_from_route
from app.kmb_hof.models import RouteSelection, RouteView, SequenceRecord, StopRecord
from app.kmb_hof.textures.common import FontAssets, check_template_assets


def control_view(kind, pages, autoskip=True):
    stop = StopRecord(
        "CONTROL", name_tc="甲@乙" if pages == 2 else "甲",
        name_en="Control", autoskip=autoskip,
    )
    served = StopRecord("S001", name_tc="站", name_en="Stop", autoskip=True)
    control_seq = SequenceRecord("1", "O", "1", 998 if kind == "section" else 999,
                                 stop.stop_id, record_kind=kind)
    served_seq = SequenceRecord("1", "O", "1", 1, served.stop_id)
    sequences = (control_seq, served_seq) if kind == "section" else (served_seq, control_seq)
    return RouteView(RouteSelection("1", "O", "1"), stops=(served,),
                     control_stops=(stop,), sequences=sequences)


@pytest.mark.parametrize("kind", ["section", "annotation"])
@pytest.mark.parametrize("pages", [1, 2])
@pytest.mark.parametrize("autoskip", [False, True])
def test_control_hof_has_only_autoskip_identity(kind, pages, autoskip):
    view = control_view(kind, pages, autoskip)
    hof = build_hof_from_route(view).hof
    expected = "_!Control" if pages == 2 else "_Control"
    assert {s.name for s in hof.stopreporter if s.EngDisplay == "Control"} == {expected}
    names = hof.infosystem[0].busstop_list1_class.db_export
    assert expected in names
    assert "Control" not in names and "!Control" not in names


@pytest.mark.parametrize("kind", ["section", "annotation"])
@pytest.mark.parametrize("text,stem,counts", [
    ("甲", "_Control", (1, 1, 1)),
    ("甲@乙", "_!Control", (2, 2, 2)),
    ("甲|乙", "_!Control", (2, 2, 2)),
    ("甲>乙", "_!Control", (2, 2, 2)),
    ("甲~乙", "_~Control", (1, 2, 1)),
    ("甲|乙~丙", "_~!Control", (2, 3, 2)),
])
def test_control_texture_files_follow_normal_stop_paging(tmp_path, kind, text, stem, counts):
    font = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
    try:
        ImageFont.truetype(str(font), size=10)
    except OSError:
        pytest.skip("No loadable test font")
    fonts = FontAssets(font, font)
    templates = check_template_assets(Path(__file__).parent / "fixtures" / "test_assets")
    from dataclasses import replace

    view = control_view(kind, 1)
    view = replace(view, control_stops=(replace(view.control_stops[0], name_tc=text),))
    for (runner, extension), count in zip(
        ((generation._run_led8_family, "bmp"),
         (generation._run_led6_family, "bmp"),
         (generation._run_dpip_8word_family, "png")), counts
    ):
        results = runner(view, fonts, templates, tmp_path)
        controls = [r for r in results if r.item_key.startswith("CONTROL:")]
        assert len(controls) == 1
        assert controls[0].status == "complete", controls[0].warnings
        assert [p.name for p in controls[0].output_paths] == [f"{stem}.{extension}"] + [
            f"{stem}_{page}.{extension}" for page in range(2, count + 1)
        ]
        assert all(p.is_file() for p in controls[0].output_paths)
    assert generation.check_asset_completeness(
        view, {"led8", "led6", "dpip_8word"}, tmp_path, tmp_path
    ) == []


def test_audio_writes_only_autoskip_files_and_completeness_agrees(tmp_path):
    from dataclasses import replace

    view = control_view("annotation", 2)
    plain = StopRecord("PLAIN", name_en="Plain", autoskip=False)
    view = replace(
        view,
        stops=view.stops + (plain,),
        sequences=view.sequences + (SequenceRecord("1", "O", "1", 2, plain.stop_id),),
    )
    results = generation._run_audio_family(view, tmp_path, tmp_path)
    assert all(r.status == "complete" for r in results)
    assert {p.name for r in results for p in r.output_paths} == {"_Stop.wav", "_!Control.wav"}
    assert generation.check_asset_completeness(view, {"audio"}, tmp_path, tmp_path) == []
