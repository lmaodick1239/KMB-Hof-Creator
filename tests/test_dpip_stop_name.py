"""DPIP route keys follow the terminal stop; welcome text follows announcement IDs."""

from dataclasses import replace
from pathlib import Path

import pytest

from app.kmb_hof.export_plan import get_dpip_stop_name, get_trip_key, get_welcome_stop, runtime_asset_path
from app.kmb_hof.models import RouteSelection, RouteView, SequenceRecord, StopRecord


@pytest.fixture
def route_view():
    return RouteView(
        selection=RouteSelection("31", "O", "bus"),
        stops=(
            StopRecord("S001", name_tc="中環碼頭", name_en="Central Ferry Pier"),
            StopRecord("S002", name_tc="金鐘站", name_en="Admiralty Station"),
            StopRecord("S003", name_tc="灣仔碼頭", name_en="Wan Chai Ferry Pier"),
        ),
        sequences=tuple(SequenceRecord("31", "O", "bus", i, f"S00{i}") for i in range(1, 4)),
    )


@pytest.mark.parametrize("leading_kind", [None, "section", "annotation"])
def test_trip_key_uses_the_terminal_stop_despite_leading_controls(route_view, leading_kind):
    if leading_kind:
        route_view = replace(route_view, sequences=(
            SequenceRecord("31", "O", "bus", 0, "CONTROL", record_kind=leading_kind), *route_view.sequences,
        ))
    assert get_trip_key(route_view) == get_dpip_stop_name(route_view) == "31_WCFP"


def test_terminal_name_separators_are_folded_before_building_the_key(route_view):
    view = replace(route_view, stops=(*route_view.stops[:-1], replace(route_view.stops[-1], name_en="Admiralty Station@Line 2")))
    assert get_trip_key(view) == get_dpip_stop_name(view) == "31_ASL2"


@pytest.mark.parametrize(
    "stops, sequences, expected_name",
    [
        ((), (), None),
        ((StopRecord("S001", name_en="Some Stop"),),
         (SequenceRecord("31", "O", "bus", 1, "SECTION", record_kind="section"),), None),
        ((StopRecord("S002", name_en="Other Stop"),), (SequenceRecord("31", "O", "bus", 1, "S001"),), None),
        ((StopRecord("S001", name_en=""),), (SequenceRecord("31", "O", "bus", 1, "S001"),), None),
        ((StopRecord("S001", name_en="Only Announced"),),
         (SequenceRecord("31", "O", "bus", 1, "S001G", record_kind="announcement"),), None),
        ((StopRecord("S001", name_en="Admiralty Station"), StopRecord("S002", name_en="")),
         (SequenceRecord("31", "O", "bus", 1, "S001"), SequenceRecord("31", "O", "bus", 2, "S002")), "Admiralty Station"),
    ],
    ids=["empty", "only-controls", "missing-stop", "nameless", "only-announcements", "first-stop-fallback"],
)
def test_missing_terminal_name_uses_a_first_stop_stem_when_available(stops, sequences, expected_name):
    view = RouteView(selection=RouteSelection("31", "O", "bus"), stops=stops, sequences=sequences)
    assert get_trip_key(view) is None
    assert get_dpip_stop_name(view) == expected_name


@pytest.mark.parametrize("family", ["3_stop_mon", "LONG_5_stop"])
def test_route_pages_share_the_trip_directory_and_use_numbered_files(route_view, family):
    root = Path("/project")
    key = get_dpip_stop_name(route_view)
    folder = root / "GX7767Electronics/GX7767_GPSHoilun/DPIP_data_Microsoft_JhengHei" / family / "31_WCFP"
    paths = [runtime_asset_path(family, key, root, page_index=i) for i in range(1, 4)]
    assert [path.relative_to(folder).as_posix() for path in paths] == ["01.png", "02.png", "03.png"]


@pytest.mark.parametrize(
    "route, bound, stop_id, announcement_id, name_tc, name_en",
    [
        ("275R", "富蝶總站", "BR03E12000", "BR03E12000275RW", "大埔中心", "Tai Po Centre"),
        ("101", "堅尼地城", "KW16T11000", "KW16T11000101W", "觀塘總站", "KWUN TONG TERMINUS"),
    ],
)
def test_welcome_stop_resolves_live_announcement_ids(route, bound, stop_id, announcement_id, name_tc, name_en):
    view = RouteView(
        selection=RouteSelection(route, bound, "正常"),
        stops=(StopRecord(stop_id, name_tc, name_en),),
        sequences=(SequenceRecord(route, bound, "正常", 0, announcement_id, record_kind="stop"),),
    )
    assert get_welcome_stop(view) == (name_tc, name_en)


def test_trip_identity_ignores_announcement_rows_and_changes_to_origin_text():
    view = RouteView(
        selection=RouteSelection("101", "O", "1"),
        stops=(StopRecord("S001", name_tc="起", name_en="Origin One"), StopRecord("S002", name_tc="終", name_en="Tai Po Centre")),
        sequences=(
            SequenceRecord("101", "O", "1", 0, "S001101W", record_kind="announcement"),
            SequenceRecord("101", "O", "1", 1, "S001"),
            SequenceRecord("101", "O", "1", 2, "S002"),
            SequenceRecord("101", "O", "1", 3, "S002101G", record_kind="announcement"),
        ),
    )
    changed = replace(view, stops=(replace(view.stops[0], name_en="Origin Two"), view.stops[1]))
    assert get_trip_key(view) == get_dpip_stop_name(view) == get_dpip_stop_name(changed) == "101_TPC"
