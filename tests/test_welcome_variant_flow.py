"""Welcome assets follow announcement records; DDU rows retain grouped variants."""

import json
from pathlib import Path

from app.kmb_hof import generation
from app.kmb_hof.export_plan import get_welcome_stop
from app.kmb_hof.models import (FareDataset, GenerationOptions, RouteSelection, RouteView,
                                SequenceRecord, StopRecord)
from app.kmb_hof.textures.common import FontAssets, check_template_assets


def test_welcome_uses_exact_announcement_before_start_stop(tmp_path):
    welcome = StopRecord("TS21T13000249XW", name_tc="歡迎乘坐~九龍巴士", name_en="WELCOME ONBOARD")
    start = StopRecord("TS16N11500", name_tc="青衣轉車站|長安邨", name_en="BBI|ESTATE")
    view = RouteView(RouteSelection("249X", "I", "正常"), stops=(start, welcome),
                     sequences=(SequenceRecord("249X", "I", "正常", 0, welcome.stop_id,
                                               start=start.stop_id, record_kind="announcement"),
                                SequenceRecord("249X", "I", "正常", 1, start.stop_id)))
    assert get_welcome_stop(view) == ("歡迎乘坐~九龍巴士", "WELCOME ONBOARD")
    font = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
    templates = check_template_assets(Path(__file__).parent / "fixtures" / "test_assets")
    results = generation._run_dpip_8word_family(view, FontAssets(font, font), templates, tmp_path)
    welcome_results = [r for r in results if r.item_key == "249X:welcome"]
    assert len(welcome_results) == 1
    assert welcome_results[0].status == "complete"
    assert [p.name for p in welcome_results[0].output_paths] == ["~249X_BBE.png"]
    assert generation.check_asset_completeness(view, {"dpip_8word"}, tmp_path, tmp_path) == []


def test_ddu_groups_by_variant_preserving_unpaired_rows_and_labels(tmp_path):
    def view(route, variant, bound, destination):
        stop = StopRecord(route + variant + bound, name_en=destination)
        return RouteView(RouteSelection(route, bound, variant), stops=(stop,),
                         sequences=(SequenceRecord(route, bound, variant, 1, stop.stop_id),))

    views = (view("249X", "正常", "O", "A"), view("249X", "正常", "I", "B"),
             view("249X", "special", "O", "C"), view("49X", "正常", "O", "D"),
             view("49X", "正常", "I", "E"), view("49X", "special", "O", "F"),
             view("49X", "other", "O", "F"))
    options = GenerationOptions("Hanover", frozenset({"hof"}), tmp_path, tmp_path, tmp_path)
    report = generation.run_generation_multi(views, FareDataset(()), options, {})
    assert not [r for r in report.items if r.status == "failed"]
    text = (tmp_path / "hof" / "project_hof_v2.hof").read_text()
    lines = text.split("[addbusstop_list]\n", 1)[1].splitlines()[:5]
    assert [line.split("\t")[:3] for line in lines] == [
        ["249X", "A        0", "B        0"],
        ["49X", "D        0", "E        0"],
        ["249X1", "C        0", "(unresolved)        -1"],
        ["49X2", "F        0", "(unresolved)        -1"],
        ["49X1", "F        0", "(unresolved)        -1"],
    ]
    manifest = json.loads(report.manifest_path.read_text())
    assert len(manifest["routes"]) == len(views)
