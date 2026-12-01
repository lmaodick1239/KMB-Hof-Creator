"""OMSI paths and export plans preserve route identities and source displays."""

from dataclasses import replace
from pathlib import Path

import pytest

from app.kmb_hof.export_plan import RuntimeAsset, build_project_export_plan, get_trip_key, runtime_asset_path
from app.kmb_hof.models import RouteSelection, RouteView, SequenceRecord, StopRecord, TerminusRecord


@pytest.mark.parametrize(
    "family, page_index, relative_path",
    [
        ("Sound", None, "Sound/Central Ferry Pier.wav"),
        ("Paper_Sign", None, "Paper_Sign/Central Ferry Pier.png"),
        ("mon", None, "mon/Central Ferry Pier.bmp"),
        ("6mon", None, "6mon/Central Ferry Pier.bmp"),
        ("8_words_chi", None, "DPIP_data_Microsoft_JhengHei/8_words_chi/Central Ferry Pier.png"),
        ("3_stop_mon", 2, "DPIP_data_Microsoft_JhengHei/3_stop_mon/Central Ferry Pier/02.png"),
        ("LONG_route", None, "DPIP_data_Microsoft_JhengHei/LONG_route/Central Ferry Pier.png"),
        ("LONG_5_stop", 2, "DPIP_data_Microsoft_JhengHei/LONG_5_stop/Central Ferry Pier/02.png"),
        ("LONG_base_color", None, "DPIP_data_Microsoft_JhengHei/LONG_base_color/Central Ferry Pier.png"),
        ("LONG_base_color", 2, "DPIP_data_Microsoft_JhengHei/LONG_base_color/Central Ferry Pier_2.png"),
        ("LONG_stop_list", None, "DPIP_data_Microsoft_JhengHei/LONG_stop_list/Central Ferry Pier.png"),
        ("LONG_stop_list", 2, "DPIP_data_Microsoft_JhengHei/LONG_stop_list/Central Ferry Pier_2.png"),
        ("LONG_dot", None, "DPIP_data_Microsoft_JhengHei/LONG_dot/Central Ferry Pier.png"),
        ("LONG_dot", 2, "DPIP_data_Microsoft_JhengHei/LONG_dot/Central Ferry Pier_2.png"),
    ],
)
def test_runtime_asset_paths_use_the_omsi_layout(family, page_index, relative_path):
    root = Path("/project")
    path = runtime_asset_path(family, "Central Ferry Pier", root, page_index=page_index)
    assert path.relative_to(root) == Path("GX7767Electronics/GX7767_GPSHoilun") / relative_path


def test_project_plan_keeps_each_routes_assets_and_source_displays():
    stops = (
        StopRecord("S001", name_en="Central Ferry Pier"),
        StopRecord("S002", name_en="Admiralty Station@Line 2"),
        StopRecord("S003", name_en="中環碼頭"),
    )
    first = RouteView(
        selection=RouteSelection("31", "O", "bus"),
        stops=stops,
        sequences=tuple(SequenceRecord("31", "O", "bus", i, stop.stop_id) for i, stop in enumerate(stops, 1)),
    )
    second = RouteView(
        selection=RouteSelection("32", "I", "bus"),
        stops=(stops[0],),
        sequences=(SequenceRecord("32", "I", "bus", 1, "S001"),),
    )
    plan = build_project_export_plan((first, second), {"Sound", "mon"}, Path("/project"))

    assert [(p.route_id, p.bound, p.route_type) for p in plan.route_plans] == [("31", "O", "bus"), ("32", "I", "bus")]
    assert plan.route_plans[0].assets == (
        RuntimeAsset("Central Ferry Pier", "Central Ferry Pier", "S001"),
        RuntimeAsset("Admiralty Station Line 2", "Admiralty Station@Line 2", "S002"),
        RuntimeAsset("中環碼頭", "中環碼頭", "S003"),
    )
    assert plan.route_plans[1].assets == (plan.route_plans[0].assets[0],)
    assert plan.families == frozenset({"Sound", "mon"})
    assert plan.project_root == Path("/project")
    assert plan.unresolved == ()


@pytest.mark.parametrize("missing", [None, "welcome_display", "thank_you_display"])
def test_announcement_plan_preserves_messages_and_reports_missing_displays(missing):
    terminus = TerminusRecord(
        code="SL", route="31", destination="Sai Lau Kok",
        welcome_display="Custom Welcome@Next stop Central",
        thank_you_display="Custom Thank You@Goodbye",
    )
    if missing:
        terminus = replace(terminus, **{missing: ""})
    view = RouteView(selection=RouteSelection("31", "O", "bus"), stops=(), sequences=(), termini=(terminus,))
    plan = build_project_export_plan((view,), {"Sound"}, Path("/project"))
    expected = []
    if missing != "welcome_display":
        expected.append(RuntimeAsset("~31_SL", "Custom Welcome@Next stop Central", None))
    if missing != "thank_you_display":
        expected.append(RuntimeAsset("#31_SL", "Custom Thank You@Goodbye", None))
    assert plan.route_plans[0].assets == tuple(expected)
    if missing:
        assert len(plan.unresolved) == 1
        assert missing in plan.unresolved[0] and "SL" in plan.unresolved[0]
        assert plan.route_plans[0].unresolved == plan.unresolved
    else:
        assert plan.unresolved == ()


def test_missing_stop_display_is_unresolved():
    view = RouteView(
        selection=RouteSelection("31", "O", "bus"),
        stops=(StopRecord("S001", name_en=""),),
        sequences=(SequenceRecord("31", "O", "bus", 1, "S001"),),
    )
    plan = build_project_export_plan((view,), {"Sound", "mon"}, Path("/project"))
    assert plan.route_plans[0].assets == ()
    assert plan.unresolved == ("Missing name_en for stop S001",)
    assert plan.route_plans[0].unresolved == plan.unresolved


def test_runtime_asset_is_immutable():
    asset = RuntimeAsset("Central Ferry Pier", "Central Ferry Pier", "S001")
    with pytest.raises(AttributeError):
        asset.runtime_name = "New Name"


def test_trip_key_ignores_trailing_controls_after_terminal_stop():
    view = RouteView(
        selection=RouteSelection("307P", "O", "bus"),
        stops=(StopRecord("CA01T11501", "起", "Origin"), StopRecord("FU07T10000", "富蝶總站", "FU TIP B/T")),
        sequences=(
            SequenceRecord("307P", "O", "bus", 1, "CA01T11501", record_kind="stop"),
            SequenceRecord("307P", "O", "bus", 2, "FU07T10000", record_kind="stop"),
            SequenceRecord("307P", "O", "bus", 3, "FU07T10000307PG", record_kind="announcement"),
            SequenceRecord("307P", "O", "bus", 998, "SECT100010", record_kind="section"),
            SequenceRecord("307P", "O", "bus", 999, "BLANK00001G", record_kind="annotation"),
        ),
    )
    assert get_trip_key(view) == "307P_FUT"
