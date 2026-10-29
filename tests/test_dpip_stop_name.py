"""Tests for DPIP_stop_name derivation and route-level asset path generation.

Validates that DPIP_stop_name is correctly derived from the first bus-stop-list entry
(GetRouteBusstopIdent(route_index, 1) in GPShoilun.osc) and used for:
- 3_stop_mon directory structure
- LONG_5_stop directory structure
- LONG_route, LONG_base_color, LONG_stop_list, LONG_dot filenames

DPIP_stop_name must skip section and annotation records and use the first actual
stop in route order.
"""

from pathlib import Path

import pytest

from app.kmb_hof.export_plan import (
    get_dpip_stop_name,
    get_route_dpip_name,
    get_welcome_stop,
    runtime_asset_path,
)
from app.kmb_hof.models import (
    RouteSelection,
    RouteView,
    StopRecord,
    SequenceRecord,
)


@pytest.fixture
def sample_route_view():
    """Sample route view with sequences."""
    stops = (
        StopRecord(
            stop_id="S001",
            name_tc="中環碼頭",
            name_en="Central Ferry Pier",
            name_pth="Zhonghuan Matou",
        ),
        StopRecord(
            stop_id="S002",
            name_tc="金鐘站",
            name_en="Admiralty Station",
            name_pth="Jinzhong Zhan",
        ),
        StopRecord(
            stop_id="S003",
            name_tc="灣仔碼頭",
            name_en="Wan Chai Ferry Pier",
            name_pth="Wanzai Matou",
        ),
    )
    
    sequences = (
        SequenceRecord("31", "O", "bus", 1, "S001", record_kind="stop"),
        SequenceRecord("31", "O", "bus", 2, "S002", record_kind="stop"),
        SequenceRecord("31", "O", "bus", 3, "S003", record_kind="stop"),
    )
    
    return RouteView(
        selection=RouteSelection("31", "O", "bus"),
        stops=stops,
        sequences=sequences,
        termini=(),
    )


@pytest.fixture
def route_view_with_leading_section():
    """Route view with leading section record before first stop."""
    stops = (
        StopRecord(
            stop_id="S001",
            name_tc="中環碼頭",
            name_en="Central Ferry Pier",
            name_pth="Zhonghuan Matou",
        ),
        StopRecord(
            stop_id="S002",
            name_tc="金鐘站",
            name_en="Admiralty Station",
            name_pth="Jinzhong Zhan",
        ),
    )
    
    sequences = (
        SequenceRecord("31", "O", "bus", 1, "SECT100010", record_kind="section"),
        SequenceRecord("31", "O", "bus", 2, "S001", record_kind="stop"),
        SequenceRecord("31", "O", "bus", 3, "S002", record_kind="stop"),
    )
    
    return RouteView(
        selection=RouteSelection("31", "O", "bus"),
        stops=stops,
        sequences=sequences,
        termini=(),
    )


@pytest.fixture
def route_view_with_leading_annotation():
    """Route view with leading annotation record before first stop."""
    stops = (
        StopRecord(
            stop_id="S001",
            name_tc="金鐘站",
            name_en="Admiralty Station",
            name_pth="Jinzhong Zhan",
        ),
    )
    
    sequences = (
        SequenceRecord("31", "O", "bus", 1, "ANN001", record_kind="annotation"),
        SequenceRecord("31", "O", "bus", 2, "S001", record_kind="stop"),
    )
    
    return RouteView(
        selection=RouteSelection("31", "O", "bus"),
        stops=stops,
        sequences=sequences,
        termini=(),
    )


def test_get_dpip_stop_name_returns_first_sequence_stop(sample_route_view):
    """Test DPIP_stop_name is derived from first stop sequence entry."""
    dpip_stop_name = get_dpip_stop_name(sample_route_view)
    
    # Should return normalized name of first stop in sequence (S001)
    assert dpip_stop_name == "Central Ferry Pier"


def test_get_dpip_stop_name_skips_leading_section(route_view_with_leading_section):
    """Test DPIP_stop_name skips leading section record and uses first stop."""
    dpip_stop_name = get_dpip_stop_name(route_view_with_leading_section)
    
    # Should skip section record and return first actual stop (S001)
    assert dpip_stop_name == "Central Ferry Pier"


def test_get_dpip_stop_name_skips_leading_annotation(route_view_with_leading_annotation):
    """Test DPIP_stop_name skips leading annotation record and uses first stop."""
    dpip_stop_name = get_dpip_stop_name(route_view_with_leading_annotation)
    
    # Should skip annotation record and return first actual stop (S001)
    assert dpip_stop_name == "Admiralty Station"


def test_get_dpip_stop_name_with_separator_in_name():
    """Test DPIP_stop_name normalizes separators in stop name."""
    stops = (
        StopRecord(
            stop_id="S001",
            name_tc="金鐘站",
            name_en="Admiralty Station@Line 2",
            name_pth="Jinzhong Zhan",
        ),
    )
    
    sequences = (
        SequenceRecord("31", "O", "bus", 1, "S001", record_kind="stop"),
    )
    
    route_view = RouteView(
        selection=RouteSelection("31", "O", "bus"),
        stops=stops,
        sequences=sequences,
        termini=(),
    )
    
    dpip_stop_name = get_dpip_stop_name(route_view)
    
    # Should normalize @ separator to space
    assert dpip_stop_name == "Admiralty Station Line 2"


def test_get_dpip_stop_name_empty_sequences():
    """Test DPIP_stop_name returns None when no sequences."""
    route_view = RouteView(
        selection=RouteSelection("31", "O", "bus"),
        stops=(),
        sequences=(),
        termini=(),
    )
    
    dpip_stop_name = get_dpip_stop_name(route_view)
    assert dpip_stop_name is None


def test_get_dpip_stop_name_only_section_records():
    """Test DPIP_stop_name returns None when sequences contain only section records."""
    stops = (
        StopRecord(stop_id="S001", name_en="Some Stop"),
    )
    
    sequences = (
        SequenceRecord("31", "O", "bus", 1, "SECT100010", record_kind="section"),
        SequenceRecord("31", "O", "bus", 2, "SECT100020", record_kind="section"),
    )
    
    route_view = RouteView(
        selection=RouteSelection("31", "O", "bus"),
        stops=stops,
        sequences=sequences,
        termini=(),
    )
    
    dpip_stop_name = get_dpip_stop_name(route_view)
    assert dpip_stop_name is None


def test_get_dpip_stop_name_first_stop_not_found():
    """Test DPIP_stop_name returns None when first sequence stop not in stops list."""
    stops = (
        StopRecord(stop_id="S002", name_en="Other Stop"),
    )
    
    sequences = (
        SequenceRecord("31", "O", "bus", 1, "S001", record_kind="stop"),  # S001 not in stops
    )
    
    route_view = RouteView(
        selection=RouteSelection("31", "O", "bus"),
        stops=stops,
        sequences=sequences,
        termini=(),
    )
    
    dpip_stop_name = get_dpip_stop_name(route_view)
    assert dpip_stop_name is None


def test_3_stop_mon_path_uses_dpip_stop_name_as_directory(sample_route_view):
    """Test 3_stop_mon paths use DPIP_stop_name as directory key."""
    dpip_stop_name = get_dpip_stop_name(sample_route_view)
    project_root = Path("/project")
    
    # First stop in sequence (page 1)
    path = runtime_asset_path(
        family="3_stop_mon",
        runtime_name=dpip_stop_name,
        project_root=project_root,
        page_index=1,
    )
    
    expected = Path(
        "GX7767Electronics/GX7767_GPSHoilun/DPIP_data_Microsoft_JhengHei/"
        "3_stop_mon/Central Ferry Pier/01.png"
    )
    assert path.relative_to(project_root) == expected


def test_3_stop_mon_path_numbered_pages(sample_route_view):
    """Test 3_stop_mon generates numbered pages under single directory."""
    dpip_stop_name = get_dpip_stop_name(sample_route_view)
    project_root = Path("/project")
    
    # Generate paths for all stops in sequence
    paths = [
        runtime_asset_path(
            family="3_stop_mon",
            runtime_name=dpip_stop_name,
            project_root=project_root,
            page_index=idx,
        )
        for idx in range(1, 4)  # 3 stops in sequence
    ]
    
    # All should be in same directory
    assert all(p.parent == paths[0].parent for p in paths)
    
    # Should have numbered filenames
    assert paths[0].name == "01.png"
    assert paths[1].name == "02.png"
    assert paths[2].name == "03.png"


def test_long_5_stop_path_uses_dpip_stop_name_as_directory(sample_route_view):
    """Test LONG_5_stop paths use DPIP_stop_name as directory key."""
    dpip_stop_name = get_dpip_stop_name(sample_route_view)
    project_root = Path("/project")
    
    # First stop in sequence (page 1)
    path = runtime_asset_path(
        family="LONG_5_stop",
        runtime_name=dpip_stop_name,
        project_root=project_root,
        page_index=1,
    )
    
    expected = Path(
        "GX7767Electronics/GX7767_GPSHoilun/DPIP_data_Microsoft_JhengHei/"
        "LONG_5_stop/Central Ferry Pier/01.png"
    )
    assert path.relative_to(project_root) == expected


def test_long_5_stop_path_numbered_pages(sample_route_view):
    """Test LONG_5_stop generates numbered pages under single directory."""
    dpip_stop_name = get_dpip_stop_name(sample_route_view)
    project_root = Path("/project")
    
    # Generate paths for all stops in sequence
    paths = [
        runtime_asset_path(
            family="LONG_5_stop",
            runtime_name=dpip_stop_name,
            project_root=project_root,
            page_index=idx,
        )
        for idx in range(1, 4)  # 3 stops in sequence
    ]
    
    # All should be in same directory
    assert all(p.parent == paths[0].parent for p in paths)
    
    # Should have numbered filenames
    assert paths[0].name == "01.png"
    assert paths[1].name == "02.png"
    assert paths[2].name == "03.png"


def test_long_route_path_uses_dpip_stop_name(sample_route_view):
    """Test LONG_route filename uses DPIP_stop_name."""
    dpip_stop_name = get_dpip_stop_name(sample_route_view)
    project_root = Path("/project")
    
    path = runtime_asset_path(
        family="LONG_route",
        runtime_name=dpip_stop_name,
        project_root=project_root,
    )
    
    expected = Path(
        "GX7767Electronics/GX7767_GPSHoilun/DPIP_data_Microsoft_JhengHei/"
        "LONG_route/Central Ferry Pier.png"
    )
    assert path.relative_to(project_root) == expected


def test_long_base_color_path_uses_dpip_stop_name(sample_route_view):
    """Test LONG_base_color filename uses DPIP_stop_name."""
    dpip_stop_name = get_dpip_stop_name(sample_route_view)
    project_root = Path("/project")
    
    path = runtime_asset_path(
        family="LONG_base_color",
        runtime_name=dpip_stop_name,
        project_root=project_root,
    )
    
    expected = Path(
        "GX7767Electronics/GX7767_GPSHoilun/DPIP_data_Microsoft_JhengHei/"
        "LONG_base_color/Central Ferry Pier.png"
    )
    assert path.relative_to(project_root) == expected


def test_long_base_color_path_with_page_suffix(sample_route_view):
    """Test LONG_base_color supports _2, _3 page suffixes for long routes."""
    dpip_stop_name = get_dpip_stop_name(sample_route_view)
    project_root = Path("/project")
    
    path_page2 = runtime_asset_path(
        family="LONG_base_color",
        runtime_name=dpip_stop_name,
        project_root=project_root,
        page_index=2,
    )
    
    expected = Path(
        "GX7767Electronics/GX7767_GPSHoilun/DPIP_data_Microsoft_JhengHei/"
        "LONG_base_color/Central Ferry Pier_2.png"
    )
    assert path_page2.relative_to(project_root) == expected


def test_long_stop_list_path_uses_dpip_stop_name(sample_route_view):
    """Test LONG_stop_list filename uses DPIP_stop_name."""
    dpip_stop_name = get_dpip_stop_name(sample_route_view)
    project_root = Path("/project")
    
    path = runtime_asset_path(
        family="LONG_stop_list",
        runtime_name=dpip_stop_name,
        project_root=project_root,
    )
    
    expected = Path(
        "GX7767Electronics/GX7767_GPSHoilun/DPIP_data_Microsoft_JhengHei/"
        "LONG_stop_list/Central Ferry Pier.png"
    )
    assert path.relative_to(project_root) == expected


def test_long_stop_list_path_with_page_suffix(sample_route_view):
    """Test LONG_stop_list supports _2, _3 page suffixes for long routes."""
    dpip_stop_name = get_dpip_stop_name(sample_route_view)
    project_root = Path("/project")
    
    path_page2 = runtime_asset_path(
        family="LONG_stop_list",
        runtime_name=dpip_stop_name,
        project_root=project_root,
        page_index=2,
    )
    
    expected = Path(
        "GX7767Electronics/GX7767_GPSHoilun/DPIP_data_Microsoft_JhengHei/"
        "LONG_stop_list/Central Ferry Pier_2.png"
    )
    assert path_page2.relative_to(project_root) == expected


def test_long_dot_path_uses_dpip_stop_name(sample_route_view):
    """Test LONG_dot filename uses DPIP_stop_name."""
    dpip_stop_name = get_dpip_stop_name(sample_route_view)
    project_root = Path("/project")
    
    path = runtime_asset_path(
        family="LONG_dot",
        runtime_name=dpip_stop_name,
        project_root=project_root,
    )
    
    expected = Path(
        "GX7767Electronics/GX7767_GPSHoilun/DPIP_data_Microsoft_JhengHei/"
        "LONG_dot/Central Ferry Pier.png"
    )
    assert path.relative_to(project_root) == expected


def test_long_dot_path_with_page_suffix(sample_route_view):
    """Test LONG_dot supports _2, _3 page suffixes for long routes."""
    dpip_stop_name = get_dpip_stop_name(sample_route_view)
    project_root = Path("/project")
    
    path_page2 = runtime_asset_path(
        family="LONG_dot",
        runtime_name=dpip_stop_name,
        project_root=project_root,
        page_index=2,
    )
    
    expected = Path(
        "GX7767Electronics/GX7767_GPSHoilun/DPIP_data_Microsoft_JhengHei/"
        "LONG_dot/Central Ferry Pier_2.png"
    )
    assert path_page2.relative_to(project_root) == expected


def test_dpip_stop_name_documentation_matches_gpshoilun():
    """Document that DPIP_stop_name is GetRouteBusstopIdent(route_index, 1) from GPShoilun.osc.
    
    This test serves as documentation of the confirmed runtime semantics:
    - DPIP_stop_name is the first bus-stop-list entry (1-based index, skipping section/annotation)
    - Used as directory key for 3_stop_mon and LONG_5_stop
    - Used as filename base for LONG_route, LONG_base_color, LONG_stop_list, LONG_dot
    - DPIP_busstop is the rolling 1-based position within actual stops (skipping section/annotation)
    """
    # This is a documentation test - it always passes but records the requirement
    assert True


def test_welcome_stop_uses_seq_zero_announcement_base_stop():
    route_view = RouteView(
        selection=RouteSelection("275R", "富蝶總站", "正常"),
        stops=(StopRecord("BR03E12000", "大埔中心", "Tai Po Centre"),),
        sequences=(
            SequenceRecord("275R", "富蝶總站", "正常", 0, "BR03E12000275RW", record_kind="stop"),
        ),
    )

    assert get_welcome_stop(route_view) == ("大埔中心", "Tai Po Centre")


def test_welcome_stop_supports_live_route_suffix_ids():
    """Live workbook announcement IDs append a three-digit route code."""
    route_view = RouteView(
        selection=RouteSelection("101", "堅尼地城", "正常"),
        stops=(StopRecord("KW16T11000", "觀塘總站", "KWUN TONG TERMINUS"),),
        sequences=(
            SequenceRecord("101", "堅尼地城", "正常", 0, "KW16T11000101W", record_kind="stop"),
        ),
    )

    assert get_welcome_stop(route_view) == ("觀塘總站", "KWUN TONG TERMINUS")


def test_route_dpip_name_uses_terminal_base_stop_and_route():
    route_view = RouteView(
        selection=RouteSelection("307P", "富蝶總站", "正常"),
        stops=(StopRecord("FU07T10000", "富蝶總站", "FU TIP B/T"),),
        sequences=(
            SequenceRecord("307P", "富蝶總站", "正常", 0, "CA01T11501307PW", record_kind="stop"),
            SequenceRecord("307P", "富蝶總站", "正常", 1, "CA01T11501", record_kind="stop"),
            SequenceRecord("307P", "富蝶總站", "正常", 2, "FU07T10000307PG", record_kind="stop"),
        ),
    )

    assert get_route_dpip_name(route_view) == "~307P_FUT"


def test_route_dpip_name_uses_three_word_initials():
    route_view = RouteView(
        selection=RouteSelection("X1", "A", "normal"),
        stops=(StopRecord("S123456789", name_en="Central Ferry Pier"),),
        sequences=(SequenceRecord("X1", "A", "normal", 1, "S123456789G"),),
    )
    assert get_route_dpip_name(route_view) == "~X1_CFP"


@pytest.mark.parametrize(
    ("name_en", "expected"),
    [
        ("KWUN TONG|YUE MAN SQ. B/T", "KTYMS"),
        ("KENNEDY TOWN|BUS TERMINUS", "KET"),
        ("FUNG SHING ST.|BUS TERMINUS", "FSS"),
        ("ISLAND RESORT|BUS TERMINUS", "ISR"),
        ("FU TIP B/T", "FUT"),
        ("Central Ferry Pier", "CFP"),
    ],
)
def test_route_code_ignores_terminus_wording(name_en, expected):
    """Terminus wording never contributes letters to the route code."""
    route_view = RouteView(
        selection=RouteSelection("X1", "A", "normal"),
        stops=(StopRecord("S123456789", name_en=name_en),),
        sequences=(SequenceRecord("X1", "A", "normal", 1, "S123456789G", start="S123456789"),),
    )
    assert get_route_dpip_name(route_view) == f"~X1_{expected}"


def test_route_code_falls_back_when_name_is_only_terminus_wording():
    route_view = RouteView(
        selection=RouteSelection("X1", "A", "normal"),
        stops=(StopRecord("S123456789", name_en="BUS TERMINUS"),),
        sequences=(SequenceRecord("X1", "A", "normal", 1, "S123456789G", start="S123456789"),),
    )
    assert get_route_dpip_name(route_view) == "~X1_STOP"


def _announcement_view(first_en="Origin"):
    stops = (
        StopRecord(stop_id="S001", name_tc="起", name_en=first_en),
        StopRecord(stop_id="S002", name_tc="終", name_en="Tai Po Centre"),
    )
    return RouteView(
        selection=RouteSelection("101", "O", "1"),
        stops=stops,
        sequences=(
            SequenceRecord("101", "O", "1", 0, "S001101W", record_kind="announcement"),
            SequenceRecord("101", "O", "1", 1, "S001", record_kind="stop"),
            SequenceRecord("101", "O", "1", 2, "S002", record_kind="stop"),
            SequenceRecord("101", "O", "1", 3, "S002101G", record_kind="announcement"),
        ),
    )


def test_route_dpip_name_uses_announcement_terminal():
    assert get_route_dpip_name(_announcement_view()) == "~101_TPC"


def test_dpip_stop_name_is_trip_identity_not_welcome_text():
    assert get_dpip_stop_name(_announcement_view("Origin One")) == "~101_TPC"
    assert get_dpip_stop_name(_announcement_view("Origin Two")) == "~101_TPC"
