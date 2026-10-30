"""Reference GenList geometry, independent of the image renderers."""

import pytest

from app.kmb_hof.models import RouteSelection, RouteView, SequenceRecord, StopRecord
from app.kmb_hof.textures.dpip_long_input import DPIPLongInput, build_long_input


def _view(names):
    stops = tuple(StopRecord(str(i), name_tc=f"站{i}", name_en=name) for i, name in enumerate(dict.fromkeys(names)))
    ids = {stop.name_en: stop.stop_id for stop in stops}
    return RouteView(
        RouteSelection("1", "O", "1"), stops,
        tuple(SequenceRecord("1", "O", "1", i + 1, ids[name]) for i, name in enumerate(names)),
    )


def test_short_route_preserves_reference_spacing_and_translations():
    data = build_long_input(_view(["A", "B", "A"]))
    assert len(data.lines) == 40
    assert data.lines[3] == "-"
    assert [(i, line) for i, line in enumerate(data.lines) if line in {"A", "B"}] == [(14, "A"), (25, "B"), (36, "A")]
    assert data.lines[37] == "="
    assert data.effective_stops == ("A", "B", "A")
    assert data.translations["A"] == ("站0", "A")
    assert data.steps("dot") == (14, 25, 36)
    assert data.steps("color") == (-1, -1, 3, 14, 25, 36)


def test_effective_duplicates_repeat_prior_geometry():
    data = build_long_input(_view(["A", "A", "B"]))
    assert data.effective_stops == ("A", ")A", "B")
    assert data.steps("dot") == (20, 20, 31)
    assert data.steps("color") == (-1, -1, 9, 9, 20, 31)


def test_roll_boundary_has_family_specific_offsets():
    data = build_long_input(_view([f"Stop {i}" for i in range(38)]))
    assert data.lines[0] == "-"
    assert data.lines[38:44] == (".",) * 6
    assert data.lines[44:] == ("Stop 37", "=")
    assert data.steps("dot")[-2:] == (37, 2)
    assert data.steps("color")[-4:] == (41, 41, 41, 4)
    assert [data.page_count(family) for family in ("color", "dot", "stop_list")] == [2, 1, 2]


def test_raw_limit_and_effective_counts_are_distinct():
    data = DPIPLongInput(("-",) + ("A",) * 99 + ("=",), (), {})
    assert [data.page_count(family) for family in ("color", "dot", "stop_list")] == [1, 1, 1]


def test_second_roll_rows_count_towards_raw_limit():
    data = build_long_input(_view([f"Stop {i}" for i in range(87)]))
    assert len(data.lines) == 101
    assert data.lines[78:84] == (".",) * 6
    assert data.page_count("stop_list") == 1


@pytest.mark.parametrize("stops, raw, pages", [
    (37, 40, (1, 1, 1)), (38, 46, (2, 1, 2)),
    (72, 80, (2, 2, 2)), (73, 87, (2, 2, 3)),
    (82, 96, (3, 2, 3)), (86, 100, (3, 3, 3)),
    (87, 101, (1, 1, 1)),
])
def test_page_counts_follow_reference_rows_not_served_stop_thresholds(stops, raw, pages):
    data = build_long_input(_view([f"Stop {i}" for i in range(stops)]))
    assert len(data.lines) == raw
    assert tuple(data.page_count(family) for family in ("color", "dot", "stop_list")) == pages


def test_revisited_stops_are_not_deduplicated_by_id():
    data = build_long_input(_view(["A", "B"] * 21))
    assert len(data.effective_stops) == 42
    assert data.lines.count("A") == data.lines.count("B") == 21
    assert [data.page_count(family) for family in ("color", "dot", "stop_list")] == [2, 2, 2]


def test_control_records_and_missing_translations_keep_line_positions():
    view = RouteView(
        RouteSelection("1", "O", "1"), (StopRecord("A", "甲", "A"),),
        tuple(SequenceRecord("1", "O", "1", i, name, record_kind=kind)
              for i, (name, kind) in enumerate((("-", "annotation"), ("A", "stop"), ("", "annotation"), (".", "annotation"), ("missing", "stop"), ("=", "annotation")), 1)),
    )
    data = build_long_input(view)
    assert data.lines == ("-", "A", "", ".", "missing", "=")
    assert data.steps("dot") == (1, 4)


def test_annotations_like_atten_and_notes_are_excluded_from_long_stops():
    view = RouteView(
        RouteSelection("1", "O", "1"),
        (StopRecord("A", "站A", "Stop A"), StopRecord("B", "站B", "Stop B")),
        (
            SequenceRecord("1", "O", "1", 1, "A", record_kind="stop"),
            SequenceRecord("1", "O", "1", 2, "B", record_kind="stop"),
            SequenceRecord("1", "O", "1", 999, "ATTEN10010", record_kind="annotation"),
            SequenceRecord("1", "O", "1", 999, "NOTE000670", record_kind="annotation"),
        ),
        control_stops=(StopRecord("ATTEN10010", "請緊握扶手", "PLEASE HOLD THE HANDRAIL"),),
    )
    data = build_long_input(view)
    assert data.effective_stops == ("Stop A", "Stop B")
    assert [line for line in data.lines if line] == ["-", "Stop A", "Stop B", "="]


def test_completeness_counts_color_padding_and_raw_stop_list_pages(tmp_path):
    from app.kmb_hof.generation import _expected_assets

    view = _view([f"Stop {i}" for i in range(38)])
    assets = _expected_assets(view, frozenset({"dpip_long_color", "dpip_long_dot", "dpip_long_stop_list"}), tmp_path, False)
    assert [(family, path.name) for _, family, path in assets] == [
        ("LONG_base_color", "1_ST3.png"), ("LONG_base_color", "1_ST3_2.png"),
        ("LONG_dot", "1_ST3.png"),
        ("LONG_stop_list", "1_ST3.png"), ("LONG_stop_list", "1_ST3_2.png"),
    ]


def test_callers_write_reference_pages_for_repeated_occurrences(tmp_path):
    from pathlib import Path

    from PIL import ImageFont

    from app.kmb_hof.generation import (
        _run_dpip_long_color_family, _run_dpip_long_dot_family,
        _run_dpip_long_stop_list_family, check_asset_completeness,
    )
    from app.kmb_hof.textures.common import FontAssets, check_template_assets

    font = Path(ImageFont.truetype("DejaVuSans.ttf", 10).path)
    fonts = FontAssets(font, font)
    templates = check_template_assets(Path(__file__).parent / "fixtures" / "test_assets")
    view = _view(["A", "B"] * 21)
    for run in (_run_dpip_long_color_family, _run_dpip_long_dot_family, _run_dpip_long_stop_list_family):
        result, = run(view, fonts, templates, tmp_path)
        assert result.status == "complete", result.warnings
        assert [path.name for path in result.output_paths] == ["1_B.png", "1_B_2.png"]
        assert all(path.is_file() for path in result.output_paths)
    assert check_asset_completeness(
        view, frozenset({"dpip_long_color", "dpip_long_dot", "dpip_long_stop_list"}),
        tmp_path, tmp_path / "published",
    ) == []


def test_color_and_dot_only_runs_validate_templates_without_fonts(tmp_path, monkeypatch):
    from pathlib import Path

    from app.kmb_hof import generation
    from app.kmb_hof.models import FareDataset, GenerationOptions

    def no_font_check(_):
        raise AssertionError("Color and dot artwork do not require fonts")

    monkeypatch.setattr(generation, "check_font_assets", no_font_check)
    view = _view(["A", "B"])
    assets = Path(__file__).parent / "fixtures" / "test_assets"
    options = GenerationOptions("Hanover", frozenset({"dpip_long_color", "dpip_long_dot"}), tmp_path, assets, tmp_path)
    fares = FareDataset()
    for run, selection in ((generation.run_generation, view), (generation.run_generation_multi, (view,))):
        report = run(selection, fares, options, {})
        items = [item for item in report.items if item.family in options.families]
        assert len(items) == 2
        assert all(item.status == "complete" for item in items), items


def test_missing_artwork_fails_preflight_for_color_and_dot(tmp_path):
    from app.kmb_hof import generation
    from app.kmb_hof.models import FareDataset, GenerationOptions

    view = _view(["A"])
    options = GenerationOptions("Hanover", frozenset({"dpip_long_color", "dpip_long_dot"}), tmp_path, tmp_path / "missing", tmp_path)
    for run, selection in ((generation.run_generation, view), (generation.run_generation_multi, (view,))):
        report = run(selection, FareDataset(), options, {})
        assert {item.family for item in report.items} == {"dpip_long_color", "dpip_long_dot"}
        assert all(item.status == "failed" and item.item_key == "preflight" for item in report.items)
        assert all("longDot.png" in item.warnings[0] for item in report.items)
