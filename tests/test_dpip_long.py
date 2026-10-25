"""Tests for long DPIP texture generation."""

import tempfile
from pathlib import Path

import pytest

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
            output_dir=output_dir,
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
            output_dir=output_dir,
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
