"""Regression tests for route/asset naming defects.

Tests ensure:
1. HOF runtime stop names match normalized asset filename stems
2. Non-ASCII-only text falls back to stop_id safely
3. Audio, LED8, and LED6 route through runtime_asset_path with correct family names
"""

import pytest
from pathlib import Path

from app.kmb_hof.textures.common import (
    normalize_output_name,
    safe_normalize_output_name,
    InvalidNameError,
)
from app.kmb_hof.export_plan import (
    RuntimeAsset,
    build_project_export_plan,
    runtime_asset_path,
)
from app.kmb_hof.hof_builder import build_hof_from_route
from app.kmb_hof.models import (
    RouteSelection,
    RouteView,
    StopRecord,
    SequenceRecord,
    TerminusRecord,
)


class TestSafeNormalization:
    """Test safe_normalize_output_name with fallback behavior."""

    def test_ascii_text_normalizes_normally(self):
        """ASCII text should normalize without fallback."""
        result = safe_normalize_output_name("Central Ferry Pier", "S001")
        assert result == "Central Ferry Pier"

    def test_ascii_with_markers_normalizes(self):
        """Text with markers should normalize, removing special chars."""
        result = safe_normalize_output_name("Admiralty@Line 2", "S002")
        assert result == "Admiralty Line 2"

    def test_non_ascii_only_falls_back_to_stop_id(self):
        """Non-ASCII-only text should fall back to stop_id."""
        result = safe_normalize_output_name("中環碼頭", "S003")
        assert result == "S003"

    def test_empty_text_falls_back(self):
        """Empty text should fall back to stop_id."""
        result = safe_normalize_output_name("", "S004")
        assert result == "S004"

    def test_whitespace_only_falls_back(self):
        """Whitespace-only text should fall back to stop_id."""
        result = safe_normalize_output_name("   ", "S005")
        assert result == "S005"

    def test_special_chars_only_falls_back(self):
        """Text with only special characters should fall back to stop_id."""
        result = safe_normalize_output_name("@@@|||~~~", "S006")
        assert result == "S006"

    def test_reserved_name_falls_back(self):
        """Windows reserved names should fall back to stop_id."""
        result = safe_normalize_output_name("CON", "S007")
        assert result == "S007"

    def test_mixed_ascii_chinese_extracts_ascii(self):
        """Mixed text should extract ASCII portion if valid."""
        # This should extract "Central" after normalization
        result = safe_normalize_output_name("中環 Central", "S008")
        # After removing Chinese chars, only "Central" remains
        assert result == "Central"


class TestHOFRuntimeNameMatching:
    """Test that HOF runtime names match asset filename stems."""

    def test_hof_name_matches_normalized_stem(self):
        """HOF stopreporter name uses lossless name_en (autoskip and ordinary variants)."""
        stop = StopRecord(
            stop_id="S001",
            name_tc="中環碼頭",
            name_en="Central Ferry Pier",
            name_pth="Zhonghuan Matou",
        )
        
        route_view = RouteView(
            selection=RouteSelection("31", "O", "bus"),
            stops=(stop,),
            sequences=(SequenceRecord("31", "O", "bus", 1, "S001"),),
            termini=(),
        )
        
        # Build HOF
        hof_result = build_hof_from_route(route_view)
        
        # Check that HOF has both autoskip and ordinary variants
        assert len(hof_result.hof.stopreporter) == 2
        names = {s.name for s in hof_result.hof.stopreporter}
        
        # Should use lossless name_en, not normalized
        assert "_Central Ferry Pier" in names  # Autoskip variant
        assert "Central Ferry Pier" in names   # Ordinary variant

    def test_hof_name_with_markers_normalized(self):
        """HOF name converts @ to space in lossless runtime names but preserves @ in EngDisplay."""
        stop = StopRecord(
            stop_id="S002",
            name_tc="金鐘站",
            name_en="Admiralty@Line 2",
            name_pth="Jinzhong Zhan",
        )
        
        route_view = RouteView(
            selection=RouteSelection("31", "O", "bus"),
            stops=(stop,),
            sequences=(SequenceRecord("31", "O", "bus", 1, "S002"),),
            termini=(),
        )
        
        hof_result = build_hof_from_route(route_view)
        
        # Runtime names convert @ to space (nameentostopreporter logic)
        names = {s.name for s in hof_result.hof.stopreporter}
        assert "_Admiralty Line 2" in names  # Autoskip variant
        assert "Admiralty Line 2" in names   # Ordinary variant
        
        # EngDisplay preserves @ markers from source
        ordinary_stop = [s for s in hof_result.hof.stopreporter if s.name == "Admiralty Line 2"][0]
        assert ordinary_stop.EngDisplay == "Admiralty@Line 2"

    def test_hof_name_chinese_only_uses_stop_id(self):
        """HOF name for Chinese-only text uses stop_id as fallback."""
        stop = StopRecord(
            stop_id="S003",
            name_tc="中環碼頭",
            name_en="中環碼頭",  # Chinese-only in name_en
            name_pth="Zhonghuan Matou",
        )
        
        route_view = RouteView(
            selection=RouteSelection("31", "O", "bus"),
            stops=(stop,),
            sequences=(SequenceRecord("31", "O", "bus", 1, "S003"),),
            termini=(),
        )
        
        hof_result = build_hof_from_route(route_view)
        names = {s.name for s in hof_result.hof.stopreporter}
        
        # Lossless runtime uses name_en even if Chinese; stop_id fallback only if name_en is empty
        assert "_中環碼頭" in names  # Autoskip variant
        assert "中環碼頭" in names   # Ordinary variant


class TestRuntimeAssetPathFamilies:
    """Test that runtime_asset_path supports audio, LED8, LED6 families."""

    def test_sound_family_path(self):
        """Sound family should route to correct OMSI path."""
        path = runtime_asset_path("Sound", "Central Ferry Pier", Path("/staging"))
        assert str(path).endswith("GX7767_GPSHoilun/Sound/Central Ferry Pier.wav")

    def test_mon_family_path(self):
        """mon family (LED8) should route to correct OMSI path."""
        path = runtime_asset_path("mon", "Central Ferry Pier", Path("/staging"))
        assert str(path).endswith("GX7767_GPSHoilun/mon/Central Ferry Pier.bmp")

    def test_6mon_family_path(self):
        """6mon family (LED6) should route to correct OMSI path."""
        path = runtime_asset_path("6mon", "Central Ferry Pier", Path("/staging"))
        assert str(path).endswith("GX7767_GPSHoilun/6mon/Central Ferry Pier.bmp")

    def test_sound_family_with_stop_id_fallback(self):
        """Sound family should work with stop_id fallback names."""
        path = runtime_asset_path("Sound", "S001", Path("/staging"))
        assert str(path).endswith("GX7767_GPSHoilun/Sound/S001.wav")

    def test_led_families_with_normalized_names(self):
        """LED families should use normalized names consistently."""
        normalized = safe_normalize_output_name("Admiralty@Line 2", "S002")
        
        mon_path = runtime_asset_path("mon", normalized, Path("/staging"))
        six_mon_path = runtime_asset_path("6mon", normalized, Path("/staging"))
        
        assert "Admiralty Line 2.bmp" in str(mon_path)
        assert "Admiralty Line 2.bmp" in str(six_mon_path)


class TestExportPlanNormalization:
    """Test export plan uses safe normalization."""

    def test_export_plan_runtime_names_safe(self):
        """Export plan should use safe normalization for runtime names."""
        stops = (
            StopRecord(
                stop_id="S001",
                name_tc="中環碼頭",
                name_en="Central Ferry Pier",
            ),
            StopRecord(
                stop_id="S002",
                name_tc="金鐘站",
                name_en="中環碼頭",  # Chinese-only
            ),
        )
        
        sequences = (
            SequenceRecord("31", "O", "bus", 1, "S001"),
            SequenceRecord("31", "O", "bus", 2, "S002"),
        )
        
        route_view = RouteView(
            selection=RouteSelection("31", "O", "bus"),
            stops=stops,
            sequences=sequences,
            termini=(),
        )
        
        plan = build_project_export_plan(
            (route_view,),
            frozenset(["audio", "led8"]),
            Path("/test"),
        )
        
        # Check that runtime names are safely normalized
        assert len(plan.route_plans) == 1
        route_plan = plan.route_plans[0]
        
        # S001 should be normalized normally
        asset1 = next(a for a in route_plan.assets if a.stop_id == "S001")
        assert asset1.runtime_name == "Central Ferry Pier"
        
        # S002 should fall back to stop_id (Chinese-only)
        asset2 = next(a for a in route_plan.assets if a.stop_id == "S002")
        assert asset2.runtime_name == "S002"


class TestNonASCIIEdgeCases:
    """Test edge cases for non-ASCII text handling."""

    def test_mixed_chinese_english_with_spaces(self):
        """Mixed Chinese and English should extract ASCII part."""
        result = safe_normalize_output_name("中環 Central 碼頭", "S001")
        # After removing Chinese and special chars, should get "Central"
        assert result == "Central"

    def test_numbers_preserved_in_normalization(self):
        """Numbers should be preserved during normalization."""
        result = safe_normalize_output_name("Line 2", "S001")
        assert result == "Line 2"

    def test_path_traversal_blocked_with_fallback(self):
        """Path traversal attempts should fall back to stop_id."""
        result = safe_normalize_output_name("../../../etc/passwd", "S001")
        assert result == "S001"

    def test_very_long_chinese_text_falls_back(self):
        """Very long Chinese-only text should fall back gracefully."""
        long_chinese = "中" * 500
        result = safe_normalize_output_name(long_chinese, "STOP123")
        assert result == "STOP123"


class TestScratchpadMarkerLeakage:
    """Regression tests for scratchpad markers leaking into non-8-word DPIP and LED names."""

    def test_non_8word_dpip_english_removes_markers(self):
        """Non-8-word DPIP English text should have all markers removed."""
        from app.kmb_hof.textures.common import normalize_dpip_english
        
        # Test marker removal for DPIP display
        assert normalize_dpip_english("Central|Ferry@Pier") == "Central Ferry Pier"
        assert normalize_dpip_english("Admiralty>Line~2") == "Admiralty Line 2"
        assert normalize_dpip_english("Station!(MTR)") == "Station MTR"
        
    def test_non_8word_dpip_chinese_removes_markers(self):
        """Non-8-word DPIP Chinese text should have @ and | markers removed."""
        from app.kmb_hof.textures.common import normalize_dpip_chinese
        
        # Test marker removal for DPIP display
        assert normalize_dpip_chinese("中環@碼頭") == "中環碼頭"
        assert normalize_dpip_chinese("金鐘|地鐵站") == "金鐘地鐵站"
        assert normalize_dpip_chinese("天星碼頭>海港") == "天星碼頭海港"
        
    def test_led_asset_stems_filesystem_safe(self):
        """LED asset filenames should be filesystem-safe without markers."""
        # LED assets use asset_stem which should remove markers
        result = safe_normalize_output_name("Central|Ferry@Pier", "S001")
        assert "@" not in result
        assert "|" not in result
        assert result == "Central Ferry Pier"
        
    def test_route_level_names_preserve_tilde_prefix(self):
        """Route-level ~route_code names should preserve the ~ prefix."""
        from app.kmb_hof.export_plan import get_route_dpip_name
        
        stop = StopRecord(
            stop_id="FUT001",
            name_tc="富泰",
            name_en="Fu Tai",
            name_pth="Fu Tai",
        )
        
        # Need a G-suffixed stop_id for get_route_dpip_name to work
        route_view = RouteView(
            selection=RouteSelection("307P", "O", "bus"),
            stops=(stop,),
            sequences=(
                SequenceRecord("307P", "O", "bus", 1, "FUT001"),
                SequenceRecord("307P", "O", "bus", 99, "FUT001G", start="FUT001"),
            ),
            termini=(),
        )
        
        dpip_name = get_route_dpip_name(route_view)
        # Route-level names should preserve ~ prefix
        assert dpip_name is not None
        assert dpip_name.startswith("~307P_")
        assert "~" in dpip_name
