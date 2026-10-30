"""Tests for long DPIP texture generation."""

import tempfile
from pathlib import Path

import pytest
from PIL import ImageFont

from app.kmb_hof.models import StopRecord
from app.kmb_hof.textures.common import AssetValidationError, FontAssets, TemplateAssets, check_template_assets
from app.kmb_hof.textures.dpip_long import (
    generate_dpip_long_color,
    generate_dpip_long_dot,
    generate_dpip_long_route,
    generate_dpip_long_stop_list,
)


# Test fixtures
FIXTURES_DIR = Path(__file__).parent / "fixtures" / "test_assets"


def _mock_font_assets() -> FontAssets:
    """Create mock font assets for testing without real fonts."""
    return FontAssets(
        ms_jhenghei_bold=FIXTURES_DIR / "fonts" / "MicrosoftJhengHei-Bold.ttf",
        new_kailun_mingliu=FIXTURES_DIR / "fonts" / "NewKailun_MingLiU.ttf",
    )


def _fonts_are_valid() -> bool:
    """Check if font fixtures are valid (not stubs)."""
    try:
        font_path = FIXTURES_DIR / "fonts" / "MicrosoftJhengHei-Bold.ttf"
        if font_path.exists():
            ImageFont.truetype(str(font_path), size=10)
            return True
    except Exception:
        pass
    return False


def test_generate_dpip_long_route_empty_route_text():
    """Test long-route generation fails with empty route text."""
    with tempfile.TemporaryDirectory() as tmpdir:
        output_dir = Path(tmpdir) / "dpip_long_route"
        fonts = _mock_font_assets()
        templates = check_template_assets(FIXTURES_DIR)
        
        result = generate_dpip_long_route(
            route_text="",
            destination_tc="中環",
            destination_en="Central",
            output_stem="test",
            target_path=output_dir / "test.png",
            fonts=fonts,
            templates=templates,
        )
        
        assert result.status == "failed"
        assert "Route text empty" in result.warnings[0]


def test_generate_dpip_long_route_empty_destination():
    """Test long-route generation fails with empty destination."""
    with tempfile.TemporaryDirectory() as tmpdir:
        output_dir = Path(tmpdir) / "dpip_long_route"
        fonts = _mock_font_assets()
        templates = check_template_assets(FIXTURES_DIR)
        
        result = generate_dpip_long_route(
            route_text="1",
            destination_tc="",
            destination_en="",
            output_stem="test",
            target_path=output_dir / "test.png",
            fonts=fonts,
            templates=templates,
        )
        
        assert result.status == "failed"
        assert "Destination Chinese text empty" in result.warnings[0]


def test_generate_dpip_long_color_empty_stops():
    """Test long-color generation fails with no served stops."""
    with tempfile.TemporaryDirectory() as tmpdir:
        output_dir = Path(tmpdir) / "dpip_long_color"
        fonts = _mock_font_assets()
        templates = check_template_assets(FIXTURES_DIR)
        
        results = generate_dpip_long_color(
            served_stops=(),
            output_stem="test",
            output_dir=output_dir,
            fonts=fonts,
            templates=templates,
        )
        
        assert len(results) == 1
        assert results[0].status == "failed"
        assert "No served stops" in results[0].warnings[0]


def test_generate_dpip_long_color_one_stop():
    """Test long-color generation with 1 served stop."""
    with tempfile.TemporaryDirectory() as tmpdir:
        output_dir = Path(tmpdir) / "dpip_long_color"
        fonts = _mock_font_assets()
        templates = check_template_assets(FIXTURES_DIR)
        
        stops = (StopRecord(stop_id="S001", name_tc="中環", name_en="Central"),)
        
        results = generate_dpip_long_color(
            served_stops=stops,
            output_stem="test",
            output_dir=output_dir,
            fonts=fonts,
            templates=templates,
        )
        
        assert len(results) == 1
        assert results[0].status == "complete"
        assert results[0].output_path.exists()


def test_generate_dpip_long_color_41_stops():
    """Test long-color generation with exactly 41 served stops (1 page)."""
    with tempfile.TemporaryDirectory() as tmpdir:
        output_dir = Path(tmpdir) / "dpip_long_color"
        fonts = _mock_font_assets()
        templates = check_template_assets(FIXTURES_DIR)
        
        stops = tuple(
            StopRecord(stop_id=f"S{i:03d}", name_tc=f"站{i}", name_en=f"Stop {i}")
            for i in range(41)
        )
        
        results = generate_dpip_long_color(
            served_stops=stops,
            output_stem="test",
            output_dir=output_dir,
            fonts=fonts,
            templates=templates,
        )
        
        assert len(results) == 1
        assert all(r.status == "complete" for r in results)


def test_generate_dpip_long_color_42_stops():
    """Test long-color generation with 42 served stops (2 pages)."""
    with tempfile.TemporaryDirectory() as tmpdir:
        output_dir = Path(tmpdir) / "dpip_long_color"
        fonts = _mock_font_assets()
        templates = check_template_assets(FIXTURES_DIR)
        
        stops = tuple(
            StopRecord(stop_id=f"S{i:03d}", name_tc=f"站{i}", name_en=f"Stop {i}")
            for i in range(42)
        )
        
        results = generate_dpip_long_color(
            served_stops=stops,
            output_stem="test",
            output_dir=output_dir,
            fonts=fonts,
            templates=templates,
        )
        
        assert len(results) == 2
        assert all(r.status == "complete" for r in results)
        assert results[0].output_path.name == "test.png"
        assert results[1].output_path.name == "test_2.png"


def test_generate_dpip_long_color_82_stops():
    """Test long-color generation with exactly 82 served stops (2 pages)."""
    with tempfile.TemporaryDirectory() as tmpdir:
        output_dir = Path(tmpdir) / "dpip_long_color"
        fonts = _mock_font_assets()
        templates = check_template_assets(FIXTURES_DIR)
        
        stops = tuple(
            StopRecord(stop_id=f"S{i:03d}", name_tc=f"站{i}", name_en=f"Stop {i}")
            for i in range(82)
        )
        
        results = generate_dpip_long_color(
            served_stops=stops,
            output_stem="test",
            output_dir=output_dir,
            fonts=fonts,
            templates=templates,
        )
        
        assert len(results) == 2
        assert all(r.status == "complete" for r in results)


def test_generate_dpip_long_color_83_stops():
    """Test long-color generation with 83 served stops (3 pages)."""
    with tempfile.TemporaryDirectory() as tmpdir:
        output_dir = Path(tmpdir) / "dpip_long_color"
        fonts = _mock_font_assets()
        templates = check_template_assets(FIXTURES_DIR)
        
        stops = tuple(
            StopRecord(stop_id=f"S{i:03d}", name_tc=f"站{i}", name_en=f"Stop {i}")
            for i in range(83)
        )
        
        results = generate_dpip_long_color(
            served_stops=stops,
            output_stem="test",
            output_dir=output_dir,
            fonts=fonts,
            templates=templates,
        )
        
        assert len(results) == 3
        assert all(r.status == "complete" for r in results)
        assert results[0].output_path.name == "test.png"
        assert results[1].output_path.name == "test_2.png"
        assert results[2].output_path.name == "test_3.png"


def test_generate_dpip_long_color_100_stops():
    """Test long-color generation with exactly 100 served stops (maximum)."""
    with tempfile.TemporaryDirectory() as tmpdir:
        output_dir = Path(tmpdir) / "dpip_long_color"
        fonts = _mock_font_assets()
        templates = check_template_assets(FIXTURES_DIR)
        
        stops = tuple(
            StopRecord(stop_id=f"S{i:03d}", name_tc=f"站{i}", name_en=f"Stop {i}")
            for i in range(100)
        )
        
        results = generate_dpip_long_color(
            served_stops=stops,
            output_stem="test",
            output_dir=output_dir,
            fonts=fonts,
            templates=templates,
        )
        
        assert len(results) == 3
        assert all(r.status == "complete" for r in results)


def test_generate_dpip_long_color_101_stops_exceeds_maximum():
    """Test long-color generation fails with 101 served stops (exceeds maximum)."""
    with tempfile.TemporaryDirectory() as tmpdir:
        output_dir = Path(tmpdir) / "dpip_long_color"
        fonts = _mock_font_assets()
        templates = check_template_assets(FIXTURES_DIR)
        
        stops = tuple(
            StopRecord(stop_id=f"S{i:03d}", name_tc=f"站{i}", name_en=f"Stop {i}")
            for i in range(101)
        )
        
        results = generate_dpip_long_color(
            served_stops=stops,
            output_stem="test",
            output_dir=output_dir,
            fonts=fonts,
            templates=templates,
        )
        
        assert len(results) == 1
        assert results[0].status == "failed"
        assert "exceeds maximum 100" in results[0].warnings[0]


def test_generate_dpip_long_dot_empty_stops():
    """Test long-dot generation fails with no served stops."""
    with tempfile.TemporaryDirectory() as tmpdir:
        output_dir = Path(tmpdir) / "dpip_long_dot"
        fonts = _mock_font_assets()
        templates = check_template_assets(FIXTURES_DIR)
        
        results = generate_dpip_long_dot(
            served_stops=(),
            output_stem="test",
            output_dir=output_dir,
            fonts=fonts,
            templates=templates,
        )
        
        assert len(results) == 1
        assert results[0].status == "failed"
        assert "No served stops" in results[0].warnings[0]


def test_generate_dpip_long_dot_42_stops():
    """Test long-dot generation with 42 served stops (2 pages)."""
    with tempfile.TemporaryDirectory() as tmpdir:
        output_dir = Path(tmpdir) / "dpip_long_dot"
        fonts = _mock_font_assets()
        templates = check_template_assets(FIXTURES_DIR)
        
        stops = tuple(
            StopRecord(stop_id=f"S{i:03d}", name_tc=f"站{i}", name_en=f"Stop {i}")
            for i in range(42)
        )
        
        results = generate_dpip_long_dot(
            served_stops=stops,
            output_stem="test",
            output_dir=output_dir,
            fonts=fonts,
            templates=templates,
        )
        
        assert len(results) == 2
        assert all(r.status == "complete" for r in results)


def test_generate_dpip_long_dot_101_stops_exceeds_maximum():
    """Test long-dot generation fails with 101 served stops (exceeds maximum)."""
    with tempfile.TemporaryDirectory() as tmpdir:
        output_dir = Path(tmpdir) / "dpip_long_dot"
        fonts = _mock_font_assets()
        templates = check_template_assets(FIXTURES_DIR)
        
        stops = tuple(
            StopRecord(stop_id=f"S{i:03d}", name_tc=f"站{i}", name_en=f"Stop {i}")
            for i in range(101)
        )
        
        results = generate_dpip_long_dot(
            served_stops=stops,
            output_stem="test",
            output_dir=output_dir,
            fonts=fonts,
            templates=templates,
        )
        
        assert len(results) == 1
        assert results[0].status == "failed"
        assert "exceeds maximum 100" in results[0].warnings[0]


def test_generate_dpip_long_stop_list_empty_stops():
    """Test long-stop-list generation fails with no served stops."""
    with tempfile.TemporaryDirectory() as tmpdir:
        output_dir = Path(tmpdir) / "dpip_long_stop_list"
        fonts = _mock_font_assets()
        templates = check_template_assets(FIXTURES_DIR)
        
        results = generate_dpip_long_stop_list(
            served_stops=(),
            output_stem="test",
            output_dir=output_dir,
            fonts=fonts,
            templates=templates,
        )
        
        assert len(results) == 1
        assert results[0].status == "failed"
        assert "No served stops" in results[0].warnings[0]


def test_generate_dpip_long_stop_list_101_stops_exceeds_maximum():
    """Test long-stop-list generation fails with 101 served stops (exceeds maximum)."""
    with tempfile.TemporaryDirectory() as tmpdir:
        output_dir = Path(tmpdir) / "dpip_long_stop_list"
        fonts = _mock_font_assets()
        templates = check_template_assets(FIXTURES_DIR)
        
        stops = tuple(
            StopRecord(stop_id=f"S{i:03d}", name_tc=f"站{i}", name_en=f"Stop {i}")
            for i in range(101)
        )
        
        results = generate_dpip_long_stop_list(
            served_stops=stops,
            output_stem="test",
            output_dir=output_dir,
            fonts=fonts,
            templates=templates,
        )
        
        assert len(results) == 1
        assert results[0].status == "failed"
        assert "exceeds maximum 100" in results[0].warnings[0]


@pytest.mark.skipif(
    not _fonts_are_valid(),
    reason="Licensed font assets not available"
)
def test_generate_dpip_long_route_with_runtime_target_path():
    """Test long-route generation uses planner-provided target path."""
    with tempfile.TemporaryDirectory() as tmpdir:
        project_root = Path(tmpdir)
        
        # Create runtime path structure
        target_path = (
            project_root / "GX7767Electronics" / "GX7767_GPSHoilun" / 
            "DPIP_data_Microsoft_JhengHei" / "LONG_route" / "31.png"
        )
        
        fonts = _mock_font_assets()
        templates = check_template_assets(FIXTURES_DIR)
        
        result = generate_dpip_long_route(
            route_text="31",
            destination_tc="石籬",
            destination_en="Shek Lei",
            output_stem="31",
            target_path=target_path,
            fonts=fonts,
            templates=templates,
        )
        
        # Verify file was created at runtime path
        assert result.output_path == target_path
        assert target_path.exists()


@pytest.mark.skipif(
    not _fonts_are_valid(),
    reason="Licensed font assets not available"
)
def test_generate_dpip_long_stop_list_with_runtime_target_dir():
    """Test long-stop-list generation uses planner-provided target directory."""
    with tempfile.TemporaryDirectory() as tmpdir:
        project_root = Path(tmpdir)
        
        # Create runtime path structure (multi-page uses directory with numbered pages)
        target_dir = (
            project_root / "GX7767Electronics" / "GX7767_GPSHoilun" / 
            "DPIP_data_Microsoft_JhengHei" / "LONG_5_stop" / "31"
        )
        
        fonts = _mock_font_assets()
        templates = check_template_assets(FIXTURES_DIR)
        
        stops = tuple(
            StopRecord(stop_id=f"S{i:03d}", name_tc=f"站{i}", name_en=f"Stop {i}")
            for i in range(12)
        )
        
        results = generate_dpip_long_stop_list(
            served_stops=stops,
            output_stem="31",
            target_dir=target_dir,
            fonts=fonts,
            templates=templates,
        )
        
        # Verify pages were created at runtime path with page indices
        assert len(results) >= 1
        for idx, result in enumerate(results):
            expected_path = target_dir / f"{idx + 1:02d}.png"
            assert result.output_path == expected_path
            assert expected_path.exists()
