"""Tests for runtime identifier generation and OMSI path planning."""

from pathlib import Path

import pytest

from app.kmb_hof.export_plan import (
    get_trip_key,
    RuntimeAsset,
    RouteExportPlan,
    ProjectExportPlan,
    build_project_export_plan,
    runtime_asset_path,
)
from app.kmb_hof.models import (
    RouteSelection,
    RouteView,
    StopRecord,
    TerminusRecord,
    SequenceRecord,
)


@pytest.fixture
def sample_stops():
    """Sample stop records with various display names."""
    return (
        StopRecord(
            stop_id="S001",
            name_tc="中環碼頭",
            name_en="Central Ferry Pier",
            name_pth="Zhonghuan Matou",
        ),
        StopRecord(
            stop_id="S002",
            name_tc="金鐘站",
            name_en="Admiralty Station@Line 2",
            name_pth="Jinzhong Zhan",
        ),
        StopRecord(
            stop_id="S003",
            name_tc="灣仔碼頭",
            name_en="Wan Chai Ferry Pier",
            name_pth="Wanzai Matou",
        ),
        StopRecord(
            stop_id="S004",
            name_tc="",
            name_en="",  # Missing display text
            name_pth="",
        ),
    )


@pytest.fixture
def sample_termini():
    """Sample terminus records."""
    return (
        TerminusRecord(
            code="SL",
            route="31",
            destination="Sai Lau Kok",
            welcome_display="Welcome to Route 31",
            thank_you_display="Thank you for travelling",
        ),
        TerminusRecord(
            code="TY",
            route="31",
            destination="Tsing Yi",
            welcome_display="Welcome aboard",
            thank_you_display="Thank you",
        ),
    )


@pytest.fixture
def sample_route_view(sample_stops, sample_termini):
    """Sample route view."""
    sequences = (
        SequenceRecord("31", "O", "bus", 1, "S001"),
        SequenceRecord("31", "O", "bus", 2, "S002"),
        SequenceRecord("31", "O", "bus", 3, "S003"),
    )
    
    return RouteView(
        selection=RouteSelection("31", "O", "bus"),
        stops=sample_stops,
        sequences=sequences,
        termini=sample_termini,
    )


def test_ordinary_workbook_names_preserved():
    """Test that ordinary workbook names are used as runtime identifiers."""
    stop = StopRecord(stop_id="S001", name_en="Central Ferry Pier")
    
    asset = RuntimeAsset(
        runtime_name="Central Ferry Pier",
        display_value="Central Ferry Pier",
        stop_id="S001",
    )
    
    assert asset.runtime_name == "Central Ferry Pier"
    assert asset.display_value == "Central Ferry Pier"


def test_names_with_separators_are_normalized_for_runtime_assets(sample_route_view):
    """Filesystem names fold @ to a space (spec 3.3) while display text stays verbatim."""
    asset = build_project_export_plan(
        route_views=(sample_route_view,),
        families={"Sound"},
        project_root=Path("/project"),
    ).route_plans[0].assets[1]

    assert asset.runtime_name == "Admiralty Station Line 2"
    assert "@" in asset.display_value


def test_welcome_record_naming_convention():
    """Test welcome records use ~<route>_<terminus-code> format."""
    route = "31"
    terminus_code = "SL"
    
    asset = RuntimeAsset(
        runtime_name=f"~{route}_{terminus_code}",
        display_value="Welcome to Route 31",
        stop_id=None,
    )
    
    assert asset.runtime_name == "~31_SL"
    assert asset.display_value == "Welcome to Route 31"
    assert not asset.stop_id


def test_thank_you_record_naming_convention():
    """Test thank-you records use #<route>_<terminus-code> format."""
    route = "31"
    terminus_code = "SL"
    
    asset = RuntimeAsset(
        runtime_name=f"#{route}_{terminus_code}",
        display_value="Thank you for travelling",
        stop_id=None,
    )
    
    assert asset.runtime_name == "#31_SL"
    assert asset.display_value == "Thank you for travelling"


def test_sound_asset_path():
    """Test Sound asset path generation."""
    runtime_name = "Central Ferry Pier"
    project_root = Path("/project")
    
    path = runtime_asset_path(
        family="Sound",
        runtime_name=runtime_name,
        project_root=project_root,
    )
    
    expected = Path("GX7767Electronics/GX7767_GPSHoilun/Sound/Central Ferry Pier.wav")
    assert path.relative_to(project_root) == expected


def test_paper_sign_asset_path():
    """Test Paper_Sign asset path generation."""
    runtime_name = "Admiralty Station"
    project_root = Path("/project")
    
    path = runtime_asset_path(
        family="Paper_Sign",
        runtime_name=runtime_name,
        project_root=project_root,
    )
    
    expected = Path("GX7767Electronics/GX7767_GPSHoilun/Paper_Sign/Admiralty Station.png")
    assert path.relative_to(project_root) == expected


def test_mon_asset_path():
    """Test mon (LED monitor) asset path generation."""
    runtime_name = "Central Ferry Pier"
    project_root = Path("/project")
    
    path = runtime_asset_path(
        family="mon",
        runtime_name=runtime_name,
        project_root=project_root,
    )
    
    expected = Path("GX7767Electronics/GX7767_GPSHoilun/mon/Central Ferry Pier.bmp")
    assert path.relative_to(project_root) == expected


def test_8_words_chi_asset_path():
    """Test 8_words_chi asset path generation."""
    runtime_name = "Central Ferry Pier"
    project_root = Path("/project")
    
    path = runtime_asset_path(
        family="8_words_chi",
        runtime_name=runtime_name,
        project_root=project_root,
    )
    
    expected = Path("GX7767Electronics/GX7767_GPSHoilun/DPIP_data_Microsoft_JhengHei/8_words_chi/Central Ferry Pier.png")
    assert path.relative_to(project_root) == expected


def test_3_stop_mon_asset_path_with_index():
    """Test 3_stop_mon asset path with page index."""
    runtime_name = "Admiralty Station"
    project_root = Path("/project")
    page_index = 2
    
    path = runtime_asset_path(
        family="3_stop_mon",
        runtime_name=runtime_name,
        project_root=project_root,
        page_index=page_index,
    )
    
    expected = Path("GX7767Electronics/GX7767_GPSHoilun/DPIP_data_Microsoft_JhengHei/3_stop_mon/Admiralty Station/02.png")
    assert path.relative_to(project_root) == expected


def test_long_route_asset_path():
    """Test LONG_route asset path generation."""
    runtime_name = "31_O"
    project_root = Path("/project")
    
    path = runtime_asset_path(
        family="LONG_route",
        runtime_name=runtime_name,
        project_root=project_root,
    )
    
    expected = Path("GX7767Electronics/GX7767_GPSHoilun/DPIP_data_Microsoft_JhengHei/LONG_route/31_O.png")
    assert path.relative_to(project_root) == expected


def test_long_5_stop_asset_path_with_index():
    """Test LONG_5_stop asset path with page index."""
    runtime_name = "Central Ferry Pier"
    project_root = Path("/project")
    page_index = 2
    
    path = runtime_asset_path(
        family="LONG_5_stop",
        runtime_name=runtime_name,
        project_root=project_root,
        page_index=page_index,
    )
    
    expected = Path("GX7767Electronics/GX7767_GPSHoilun/DPIP_data_Microsoft_JhengHei/LONG_5_stop/Central Ferry Pier/02.png")
    assert path.relative_to(project_root) == expected


def test_long_base_color_asset_path():
    """Test LONG_base_color asset path generation."""
    runtime_name = "31_O"
    project_root = Path("/project")
    
    path = runtime_asset_path(
        family="LONG_base_color",
        runtime_name=runtime_name,
        project_root=project_root,
    )
    
    expected = Path("GX7767Electronics/GX7767_GPSHoilun/DPIP_data_Microsoft_JhengHei/LONG_base_color/31_O.png")
    assert path.relative_to(project_root) == expected


def test_long_stop_list_asset_path():
    """Test LONG_stop_list asset path generation."""
    runtime_name = "31_O"
    project_root = Path("/project")
    
    path = runtime_asset_path(
        family="LONG_stop_list",
        runtime_name=runtime_name,
        project_root=project_root,
    )
    
    expected = Path("GX7767Electronics/GX7767_GPSHoilun/DPIP_data_Microsoft_JhengHei/LONG_stop_list/31_O.png")
    assert path.relative_to(project_root) == expected


def test_long_dot_asset_path():
    """Test LONG_dot asset path generation."""
    runtime_name = "31_O"
    project_root = Path("/project")
    
    path = runtime_asset_path(
        family="LONG_dot",
        runtime_name=runtime_name,
        project_root=project_root,
    )
    
    expected = Path("GX7767Electronics/GX7767_GPSHoilun/DPIP_data_Microsoft_JhengHei/LONG_dot/31_O.png")
    assert path.relative_to(project_root) == expected


def test_planner_never_includes_old_generic_led8_folder():
    """Test that the planner does not generate paths under old generic led8/ folder."""
    runtime_name = "Central Ferry Pier"
    project_root = Path("/project")
    
    # Generate a mon path
    path = runtime_asset_path(
        family="mon",
        runtime_name=runtime_name,
        project_root=project_root,
    )
    
    # Should NOT contain "led8" anywhere in the path
    assert "led8" not in str(path)
    # Should use GX7767_GPSHoilun structure
    assert "GX7767_GPSHoilun" in str(path)


def test_planner_never_includes_old_generic_dpip_3stop_folder():
    """Test that the planner does not generate paths under old generic dpip_3stop/ folder."""
    runtime_name = "Central Ferry Pier"
    project_root = Path("/project")
    page_index = 2
    
    # Generate a 3_stop_mon path
    path = runtime_asset_path(
        family="3_stop_mon",
        runtime_name=runtime_name,
        project_root=project_root,
        page_index=page_index,
    )
    
    # Should NOT contain "dpip_3stop" anywhere in the path
    assert "dpip_3stop" not in str(path)
    # Should use DPIP_data_Microsoft_JhengHei structure
    assert "DPIP_data_Microsoft_JhengHei" in str(path)


def test_missing_name_en_creates_unresolved_item():
    """Test that missing name_en is recorded as unresolved."""
    route_view = RouteView(
        selection=RouteSelection("31", "O", "bus"),
        stops=(
            StopRecord(stop_id="S001", name_en=""),  # Missing
        ),
        sequences=(
            SequenceRecord("31", "O", "bus", 1, "S001"),
        ),
        termini=(),
    )
    
    plan = build_project_export_plan(
        route_views=(route_view,),
        families={"Sound", "mon"},
        project_root=Path("/project"),
    )
    
    # Should have unresolved items for missing display text
    assert len(plan.unresolved) > 0
    assert any("name_en" in item or "display" in item.lower() for item in plan.unresolved)


def test_route_and_terminus_code_extraction():
    """Test that route and terminus code are extracted correctly for synthetic names."""
    route = "31"
    terminus_code = "SL"
    
    # Welcome record
    welcome_name = f"~{route}_{terminus_code}"
    assert welcome_name == "~31_SL"
    
    # Thank-you record
    thank_you_name = f"#{route}_{terminus_code}"
    assert thank_you_name == "#31_SL"


def test_runtime_asset_immutability():
    """Test that RuntimeAsset records are immutable."""
    asset = RuntimeAsset(
        runtime_name="Central Ferry Pier",
        display_value="Central Ferry Pier",
        stop_id="S001",
    )
    
    # Should be frozen dataclass
    with pytest.raises(AttributeError):
        asset.runtime_name = "New Name"


def test_project_export_plan_contains_all_route_plans(sample_route_view):
    """Test that project export plan aggregates all route plans."""
    plan = build_project_export_plan(
        route_views=(sample_route_view,),
        families={"Sound"},
        project_root=Path("/project"),
    )
    
    assert isinstance(plan, ProjectExportPlan)
    assert len(plan.route_plans) >= 1
    assert all(isinstance(rp, RouteExportPlan) for rp in plan.route_plans)


def test_path_separators_platform_independent():
    """Test that paths use platform-independent separators in the model."""
    runtime_name = "Central Ferry Pier"
    project_root = Path("/project")
    
    path = runtime_asset_path(
        family="Sound",
        runtime_name=runtime_name,
        project_root=project_root,
    )
    
    # Path object should be used, which handles platform differences
    assert isinstance(path, Path)


def test_welcome_display_from_workbook_preserved():
    """Test that welcome display values from workbook are preserved verbatim."""
    terminus = TerminusRecord(
        code="SL",
        route="31",
        destination="Sai Lau Kok",
        welcome_display="Welcome to Route 31@Next stop Central",
    )
    
    route_view = RouteView(
        selection=RouteSelection("31", "O", "bus"),
        stops=(),
        sequences=(),
        termini=(terminus,),
    )
    
    plan = build_project_export_plan(
        route_views=(route_view,),
        families={"Sound"},
        project_root=Path("/project"),
    )
    
    # Find the welcome asset
    welcome_assets = [
        a for rp in plan.route_plans 
        for a in rp.assets 
        if a.runtime_name.startswith("~")
    ]
    assert len(welcome_assets) == 1
    assert welcome_assets[0].display_value == "Welcome to Route 31@Next stop Central"
    assert "@" in welcome_assets[0].display_value  # @ separator preserved


def test_thank_you_display_from_workbook_preserved():
    """Test that thank-you display values from workbook are preserved verbatim."""
    terminus = TerminusRecord(
        code="TY",
        route="31",
        destination="Tsing Yi",
        thank_you_display="Thank you for choosing KMB@Goodbye",
    )
    
    route_view = RouteView(
        selection=RouteSelection("31", "O", "bus"),
        stops=(),
        sequences=(),
        termini=(terminus,),
    )
    
    plan = build_project_export_plan(
        route_views=(route_view,),
        families={"Sound"},
        project_root=Path("/project"),
    )
    
    # Find the thank-you asset
    thank_you_assets = [
        a for rp in plan.route_plans 
        for a in rp.assets 
        if a.runtime_name.startswith("#")
    ]
    assert len(thank_you_assets) == 1
    assert thank_you_assets[0].display_value == "Thank you for choosing KMB@Goodbye"


def test_missing_welcome_display_creates_unresolved():
    """Test that missing welcome_display creates unresolved item."""
    terminus = TerminusRecord(
        code="SL",
        route="31",
        destination="Sai Lau Kok",
        welcome_display="",  # Missing
        thank_you_display="Thank you",
    )
    
    route_view = RouteView(
        selection=RouteSelection("31", "O", "bus"),
        stops=(),
        sequences=(),
        termini=(terminus,),
    )
    
    plan = build_project_export_plan(
        route_views=(route_view,),
        families={"Sound"},
        project_root=Path("/project"),
    )
    
    # Should have unresolved item for missing welcome_display
    assert len(plan.unresolved) > 0
    assert any("welcome_display" in item and "SL" in item for item in plan.unresolved)
    
    # Welcome asset should not be created
    welcome_assets = [
        a for rp in plan.route_plans 
        for a in rp.assets 
        if a.runtime_name.startswith("~")
    ]
    assert len(welcome_assets) == 0


def test_missing_thank_you_display_creates_unresolved():
    """Test that missing thank_you_display creates unresolved item."""
    terminus = TerminusRecord(
        code="TY",
        route="31",
        destination="Tsing Yi",
        welcome_display="Welcome",
        thank_you_display="",  # Missing
    )
    
    route_view = RouteView(
        selection=RouteSelection("31", "O", "bus"),
        stops=(),
        sequences=(),
        termini=(terminus,),
    )
    
    plan = build_project_export_plan(
        route_views=(route_view,),
        families={"Sound"},
        project_root=Path("/project"),
    )
    
    # Should have unresolved item for missing thank_you_display
    assert len(plan.unresolved) > 0
    assert any("thank_you_display" in item and "TY" in item for item in plan.unresolved)
    
    # Thank-you asset should not be created
    thank_you_assets = [
        a for rp in plan.route_plans 
        for a in rp.assets 
        if a.runtime_name.startswith("#")
    ]
    assert len(thank_you_assets) == 0


def test_synthetic_display_values_never_hardcoded():
    """Test that no hardcoded 'Welcome' or 'Thank you' defaults are used."""
    # When display values are provided, they should be used exactly
    terminus_with_values = TerminusRecord(
        code="SL",
        route="31",
        destination="Sai Lau Kok",
        welcome_display="Custom Welcome Message",
        thank_you_display="Custom Thank You Message",
    )
    
    route_view = RouteView(
        selection=RouteSelection("31", "O", "bus"),
        stops=(),
        sequences=(),
        termini=(terminus_with_values,),
    )
    
    plan = build_project_export_plan(
        route_views=(route_view,),
        families={"Sound"},
        project_root=Path("/project"),
    )
    
    # Check that custom values are used, not defaults
    all_assets = [a for rp in plan.route_plans for a in rp.assets]
    display_values = [a.display_value for a in all_assets]
    
    assert "Custom Welcome Message" in display_values
    assert "Custom Thank You Message" in display_values
    assert "Welcome" not in display_values  # No hardcoded default
    assert "Thank you" not in display_values  # No hardcoded default


def test_trip_key_ignores_trailing_controls_after_terminal_stop():
    route_view = RouteView(
        selection=RouteSelection("307P", "O", "bus"),
        stops=(
            StopRecord("CA01T11501", "起", "Origin"),
            StopRecord("FU07T10000", "富蝶總站", "FU TIP B/T"),
        ),
        sequences=(
            SequenceRecord("307P", "O", "bus", 1, "CA01T11501", record_kind="stop"),
            SequenceRecord("307P", "O", "bus", 2, "FU07T10000", record_kind="stop"),
            SequenceRecord("307P", "O", "bus", 3, "FU07T10000307PG", record_kind="announcement"),
            SequenceRecord("307P", "O", "bus", 998, "SECT100010", record_kind="section"),
            SequenceRecord("307P", "O", "bus", 999, "BLANK00001G", record_kind="annotation"),
        ),
    )

    assert get_trip_key(route_view) == "307P_FUT"
