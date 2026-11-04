"""Regression tests for route/asset naming defects.

Tests ensure:
1. HOF runtime stop names match normalized asset filename stems
2. Non-ASCII-only text falls back to stop_id safely
3. Audio, LED8, and LED6 route through runtime_asset_path with correct family names
"""

import pytest
from pathlib import Path

from app.kmb_hof.textures.common import safe_normalize_output_name
from app.kmb_hof.naming import stop_identity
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

    def test_ascii_with_markers_is_verbatim(self):
        """Spec 3.3: the wrapper is asset_stem, so an identity is kept verbatim (@ is not unsafe)."""
        result = safe_normalize_output_name("Admiralty@Line 2", "S002")
        assert result == "Admiralty@Line 2"

    def test_non_ascii_text_is_kept(self):
        """Spec 3.3: only empty, '..' and reserved names fall back, so Chinese is kept."""
        result = safe_normalize_output_name("中環碼頭", "S003")
        assert result == "中環碼頭"

    def test_empty_text_falls_back(self):
        """Empty text should fall back to stop_id."""
        result = safe_normalize_output_name("", "S004")
        assert result == "S004"

    def test_whitespace_only_falls_back(self):
        """Whitespace-only text should fall back to stop_id."""
        result = safe_normalize_output_name("   ", "S005")
        assert result == "S005"

    def test_unsafe_chars_only_become_underscores(self):
        """Spec 3.3: | becomes _; @ and ~ are left alone (identities fold them upstream)."""
        result = safe_normalize_output_name("@@@|||~~~", "S006")
        assert result == "@@@___~~~"

    def test_reserved_name_falls_back(self):
        """Windows reserved names should fall back to stop_id."""
        result = safe_normalize_output_name("CON", "S007")
        assert result == "S007"

    def test_mixed_ascii_chinese_is_kept(self):
        """Spec 3.3: no ASCII extraction; the name is the stem."""
        result = safe_normalize_output_name("中環 Central", "S008")
        assert result == "中環 Central"


class TestHOFRuntimeNameMatching:
    """Test that HOF runtime names match asset filename stems."""

    def test_hof_name_matches_normalized_stem(self):
        """HOF stopreporter name uses lossless name_en (autoskip and ordinary variants)."""
        stop = StopRecord(
            stop_id="S001",
            name_tc="中環碼頭",
            name_en="Central Ferry Pier",
            name_pth="Zhonghuan Matou",
            autoskip=True,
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
        """HOF name preserves @ in lossless runtime names and in EngDisplay."""
        stop = StopRecord(
            stop_id="S002",
            name_tc="金鐘站",
            name_en="Admiralty@Line 2",
            name_pth="Jinzhong Zhan",
            autoskip=True,
        )
        
        route_view = RouteView(
            selection=RouteSelection("31", "O", "bus"),
            stops=(stop,),
            sequences=(SequenceRecord("31", "O", "bus", 1, "S002"),),
            termini=(),
        )
        
        hof_result = build_hof_from_route(route_view)
        
        # Spec 3.1: markers fold to spaces in the HOF name
        names = {s.name for s in hof_result.hof.stopreporter}
        assert "_Admiralty Line 2" in names  # Autoskip variant
        assert "Admiralty Line 2" in names   # Ordinary variant
        assert not any("@" in n for n in names)  # spec 3.1: markers fold to spaces in the name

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
            autoskip=True,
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
        normalized = stop_identity("Admiralty@Line 2", "金鐘站", fallback_id="S002").asset_stem
        
        mon_path = runtime_asset_path("mon", normalized, Path("/staging"))
        six_mon_path = runtime_asset_path("6mon", normalized, Path("/staging"))
        
        assert normalized == "Admiralty Line 2"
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
        
        # Spec 3.3: the stem is the identity verbatim; only an empty name, "..", or a
        # reserved device name falls back to stop_id, so a Chinese name_en is kept.
        asset2 = next(a for a in route_plan.assets if a.stop_id == "S002")
        assert asset2.runtime_name == "中環碼頭"


class TestNonASCIIEdgeCases:
    """Test edge cases for non-ASCII text handling."""

    def test_mixed_chinese_english_with_spaces(self):
        """Spec 3.3: mixed Chinese and English is kept verbatim."""
        result = safe_normalize_output_name("中環 Central 碼頭", "S001")
        assert result == "中環 Central 碼頭"

    def test_numbers_preserved_in_normalization(self):
        """Numbers should be preserved during normalization."""
        result = safe_normalize_output_name("Line 2", "S001")
        assert result == "Line 2"

    def test_path_traversal_blocked_with_fallback(self):
        """Path traversal attempts should fall back to stop_id."""
        result = safe_normalize_output_name("../../../etc/passwd", "S001")
        assert result == "S001"

    def test_very_long_chinese_text_is_kept(self):
        """Spec 3.3 has no length or script rule, so long Chinese text is the stem."""
        long_chinese = "中" * 500
        result = safe_normalize_output_name(long_chinese, "STOP123")
        assert result == long_chinese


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
        # LED assets use the stop identity's asset_stem, which folds markers upstream
        result = stop_identity("Central|Ferry@Pier", "中環|碼頭", fallback_id="S001").asset_stem
        assert "@" not in result
        assert "|" not in result
        assert result == "!Central Ferry Pier!"
        
    def test_route_level_names_have_no_tilde_prefix(self):
        """The trip key is ``<route>_<code>`` with no ``~``; the DPIP stop name equals it."""
        from app.kmb_hof.export_plan import get_dpip_stop_name, get_trip_key

        stops = (
            StopRecord(stop_id="FUT000", name_tc="起", name_en="Origin"),
            StopRecord(stop_id="FUT001", name_tc="富泰", name_en="Fu Tai", name_pth="Fu Tai"),
        )
        route_view = RouteView(
            selection=RouteSelection("307P", "O", "bus"),
            stops=stops,
            sequences=(
                SequenceRecord("307P", "O", "bus", 1, "FUT000"),
                SequenceRecord("307P", "O", "bus", 2, "FUT001"),
                SequenceRecord("307P", "O", "bus", 99, "FUT001G", start="FUT001", record_kind="announcement"),
            ),
            termini=(),
        )

        trip_key = get_trip_key(route_view)
        assert trip_key == "307P_FUT"
        assert "~" not in trip_key
        assert get_dpip_stop_name(route_view) == trip_key


def _stem_view(stops):
    return RouteView(
        selection=RouteSelection("31", "O", "bus"),
        stops=tuple(stops),
        sequences=tuple(
            SequenceRecord("31", "O", "bus", i + 1, s.stop_id, record_kind="stop")
            for i, s in enumerate(stops)
        ),
        termini=(),
    )


def _trip_view(origin_en):
    stops = (
        StopRecord("S001", name_tc="起", name_en=origin_en, autoskip=True),
        StopRecord("S002", name_tc="終", name_en="Tai Po Centre", autoskip=True),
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
        termini=(),
    )


class TestRuntimeAssetStems:
    def _capture_audio(self, monkeypatch):
        from types import SimpleNamespace
        from app.kmb_hof import generation

        stems = []

        def fake(**kwargs):
            stems.append(kwargs["target_path"].stem)
            return SimpleNamespace(status="complete", output_path=kwargs["target_path"], warnings=())

        monkeypatch.setattr(generation, "assemble_audio", fake)
        return stems

    def test_audio_omits_ordinary_identity(self, tmp_path, monkeypatch):
        from app.kmb_hof import generation

        stems = self._capture_audio(monkeypatch)
        view = _stem_view([StopRecord("S001", name_tc="一", name_en="Pier|Gate", autoskip=True)])
        generation._run_audio_family(view, tmp_path, tmp_path)
        assert stems == ["_Pier Gate"]

    def test_one_audio_output_per_semantic_identity(self, tmp_path, monkeypatch):
        from app.kmb_hof import generation

        stems = self._capture_audio(monkeypatch)
        view = _stem_view([
            StopRecord("S001", name_tc="一", name_en="Pier", autoskip=True),
            StopRecord("S002", name_tc="二", name_en="Pier", autoskip=True),
        ])
        generation._run_audio_family(view, tmp_path, tmp_path)
        assert stems == ["_Pier"]

    def test_welcome_stem_follows_trip_identity_not_welcome_text(self, tmp_path, monkeypatch):
        from app.kmb_hof import generation

        stems = []

        def spy(*args, **kwargs):
            stems.append(kwargs["output_stem"])
            return [generation.DPIPItemResult(output_path=kwargs["target_path"], status="complete")]

        monkeypatch.setattr(generation, "generate_dpip_8word_item", spy)
        welcomes = []
        for origin in ("Origin One", "Origin Two"):
            stems.clear()
            generation._run_dpip_8word_family(_trip_view(origin), object(), object(), tmp_path)
            welcomes.append(stems[0])
        assert welcomes == ["~101_TPC", "~101_TPC"]

    def test_welcome_stem_is_tilde_trip_key(self, tmp_path, monkeypatch):
        from app.kmb_hof import generation
        from app.kmb_hof.export_plan import get_trip_key

        stems = []

        def spy(*args, **kwargs):
            stems.append(kwargs["output_stem"])
            return [generation.DPIPItemResult(output_path=kwargs["target_path"], status="complete")]

        monkeypatch.setattr(generation, "generate_dpip_8word_item", spy)
        view = _trip_view("Origin")
        generation._run_dpip_8word_family(view, object(), object(), tmp_path)
        assert stems[0] == f"~{get_trip_key(view)}" == "~101_TPC"

    def test_long_route_destination_uses_terminal_chinese_and_english(self, tmp_path, monkeypatch):
        from app.kmb_hof import generation

        seen = {}

        def spy(**kwargs):
            seen.update(kwargs)
            return generation.DPIPLongItemResult(output_path=kwargs["target_path"], status="complete")

        monkeypatch.setattr(generation, "generate_dpip_long_route", spy)
        generation._run_dpip_long_route_family(_trip_view("Origin"), object(), object(), tmp_path)
        assert (seen["destination_tc"], seen["destination_en"]) == ("終", "Tai Po Centre")

    def test_long_families_share_one_trip_key(self, tmp_path, monkeypatch):
        from app.kmb_hof import generation

        keys = {}

        def spy(name):
            def _spy(**kwargs):
                keys[name] = kwargs["output_stem"]
                return [generation.DPIPLongItemResult(output_path=kwargs["output_dir"] / "x.png", status="complete")] \
                    if name != "route" else generation.DPIPLongItemResult(output_path=tmp_path / "x.png", status="complete")
            return _spy

        monkeypatch.setattr(generation, "generate_dpip_long_route", spy("route"))
        monkeypatch.setattr(generation, "generate_dpip_long_color", spy("color"))
        monkeypatch.setattr(generation, "generate_dpip_long_dot", spy("dot"))
        monkeypatch.setattr(generation, "generate_dpip_long_stop_list", spy("stop_list"))
        view = _trip_view("Origin One")
        for runner in (
            generation._run_dpip_long_route_family,
            generation._run_dpip_long_color_family,
            generation._run_dpip_long_dot_family,
            generation._run_dpip_long_stop_list_family,
        ):
            runner(view, object(), object(), tmp_path)
        assert keys == {k: "101_TPC" for k in ("route", "color", "dot", "stop_list")}

    def test_blank_stop_uses_rail_asset_without_fonts(self, tmp_path):
        from types import SimpleNamespace
        from app.kmb_hof import generation

        rail = Path(__file__).parent / "fixtures" / "test_assets" / "templates" / "rail.png"
        fonts = SimpleNamespace(ms_jhenghei_bold=tmp_path / "missing.ttf")
        templates = SimpleNamespace(dpip_rail=rail)
        view = _stem_view([StopRecord("S001", name_tc="", name_en="Pier", autoskip=True)])
        results = generation._run_dpip_8word_family(view, fonts, templates, tmp_path)
        assert [r.status for r in results] == ["complete", "complete"]
        assert all(r.output_paths[0].read_bytes() == rail.read_bytes() for r in results)


class TestStemCollisionsAndTripKeys:
    def test_distinct_identities_sharing_a_stem_are_reported(self, tmp_path, monkeypatch):
        from types import SimpleNamespace
        from app.kmb_hof import generation

        stems = []

        def fake(**kwargs):
            stems.append(kwargs["target_path"].stem)
            return SimpleNamespace(status="complete", output_path=kwargs["target_path"], warnings=())

        monkeypatch.setattr(generation, "assemble_audio", fake)
        view = _stem_view([
            StopRecord("S001", name_tc="一", name_en="CON"),
            StopRecord("S002", name_tc="二", name_en="S001"),
        ])
        results = generation._run_audio_family(view, tmp_path, tmp_path)
        # A reserved name falls back to its stop id (spec 3.3), which here is another stop's identity
        assert stems == []
        assert results == []
        conflicts = generation._stem_conflicts(view)
        assert [(r.family, r.status, r.item_key) for r in conflicts] == [("asset_stem", "failed", "31_O_bus:S002:S001")]
        assert "S001" in conflicts[0].warnings[0] and "S002" in conflicts[0].warnings[0]

    def test_8word_emits_autoskip_and_ordinary_stems(self, tmp_path, monkeypatch):
        from app.kmb_hof import generation

        stems = []

        def spy(*args, **kwargs):
            stems.append(kwargs["output_stem"])
            return [generation.DPIPItemResult(output_path=kwargs["target_path"], status="complete")]

        monkeypatch.setattr(generation, "generate_dpip_8word_item", spy)
        view = _stem_view([StopRecord("S001", name_tc="一", name_en="Pier|Gate", autoskip=True)])
        generation._run_dpip_8word_family(view, object(), object(), tmp_path)
        assert stems == ["_Pier Gate", "Pier Gate"]

    def test_trip_key_is_route_and_terminal_code(self):
        from app.kmb_hof.export_plan import get_dpip_stop_name, get_trip_key

        view = _trip_view("Origin")
        assert get_trip_key(view) == "101_TPC"
        assert get_dpip_stop_name(view) == "101_TPC"

    def test_circular_route_bounds_get_distinct_trip_keys(self):
        from app.kmb_hof.export_plan import get_dpip_stop_name

        def view(bound, terminal_en):
            stops = (
                StopRecord("S001", name_tc="起", name_en="Origin"),
                StopRecord("S002", name_tc="終", name_en=terminal_en),
            )
            return RouteView(
                selection=RouteSelection("285A", bound, "1"), stops=stops,
                sequences=(
                    SequenceRecord("285A", bound, "1", 1, "S001", record_kind="stop"),
                    SequenceRecord("285A", bound, "1", 2, "S002", record_kind="stop"),
                ),
            )

        assert get_dpip_stop_name(view("火炭駿洋", "FO TAN|CHUN YEUNG")) == "285A_FTCY"
        assert get_dpip_stop_name(view("駿洋火炭", "CHUN YEUNG|FO TAN")) == "285A_CYFT"

    def test_shared_trip_key_across_views_is_reported(self):
        from app.kmb_hof import generation
        from app.kmb_hof.models import TerminusRecord

        def view(route_type):
            base = _trip_view("Origin")
            return RouteView(
                selection=RouteSelection("101", "O", route_type), stops=base.stops, sequences=base.sequences,
                termini=(TerminusRecord(code="101-O", route="101", destination="O"),),
            )

        first, second = view("1"), view("2")
        assert generation._trip_key_conflicts((first, second)) == {}
        from dataclasses import replace
        changed = replace(second, stops=(replace(second.stops[0], name_tc="不同起點"), *second.stops[1:]))
        conflicts = generation._trip_key_conflicts((first, changed))
        assert list(conflicts) == [id(changed)]
        assert (conflicts[id(changed)].status, conflicts[id(changed)].item_key) == ("failed", "101_O_2")
        assert generation._trip_key_conflicts((first,)) == {}


    def test_terminus_ownership_follows_bound_alias_not_code(self):
        from app.kmb_hof.fare_data import terminus_owned_by
        from app.kmb_hof.models import TerminusRecord

        base = _trip_view("Origin")
        view = RouteView(
            selection=RouteSelection("101", "I", "1"), stops=base.stops, sequences=base.sequences,
        )
        # legacy records (no bound): the code suffix decides, aliases included
        assert terminus_owned_by(TerminusRecord(code="101-2", route="101", destination="2"), view)
        assert not terminus_owned_by(TerminusRecord(code="101-O", route="101", destination="O"), view)
        # new records: the explicit bound decides, whatever the code looks like
        assert terminus_owned_by(TerminusRecord(code="101-TPC", route="101", destination="", bound="2"), view)
        assert terminus_owned_by(TerminusRecord(code="101-TPC", route="101", destination="", bound="I"), view)
        assert not terminus_owned_by(TerminusRecord(code="101-TPC", route="101", destination="", bound="O"), view)

    def test_unowned_termini_do_not_collide(self):
        from app.kmb_hof import generation, naming
        from app.kmb_hof.export_plan import get_trip_key
        from app.kmb_hof.models import TerminusRecord

        def view(bound, terminal_en):
            stops = (
                StopRecord("S001", name_tc="起", name_en="Origin"),
                StopRecord("S002", name_tc="終", name_en=terminal_en),
            )
            return RouteView(
                selection=RouteSelection("101", bound, "1"), stops=stops,
                sequences=(
                    SequenceRecord("101", bound, "1", 1, "S001", record_kind="stop"),
                    SequenceRecord("101", bound, "1", 2, "S002", record_kind="stop"),
                    SequenceRecord("101", bound, "1", 3, "S002101G", record_kind="announcement"),
                ),
                termini=(TerminusRecord(code="101-O", route="101", destination="O"),),
            )

        inbound, alias = view("I", "Tai Po Centre"), view("2", "Kwun Tong Ferry")
        assert get_trip_key(inbound) != naming.welcome_name("101", "101-O")
        assert generation._trip_key_conflicts((inbound, alias)) == {}

    def test_colliding_view_writes_nothing(self, tmp_path, monkeypatch):
        from types import SimpleNamespace

        from PIL import Image

        from app.kmb_hof import generation
        from app.kmb_hof.models import GenerationOptions, TerminusRecord
        from app.kmb_hof.textures.common import check_template_assets

        fixtures = Path(__file__).parent / "fixtures" / "test_assets"
        templates = check_template_assets(fixtures)
        monkeypatch.setattr(generation, "check_font_assets", lambda _: SimpleNamespace())
        monkeypatch.setattr(generation, "check_template_assets", lambda _: templates)
        calls = {"8word": [], "3stop": [], "route": []}

        def write(path):
            path.parent.mkdir(parents=True, exist_ok=True)
            Image.new("RGB", (2598, 1088), "white").save(path)
            return path

        def fake_8word(**kw):
            calls["8word"].append(kw["output_stem"])
            return [generation.DPIPItemResult(output_path=write(kw["target_path"]), status="complete")]

        def fake_3stop(**kw):
            calls["3stop"].append(kw["target_dir"])
            return generation.DPIPItemResult(output_path=write(kw["target_dir"] / f"{kw['page_index']:02d}.png"), status="complete")

        def fake_route(**kw):
            calls["route"].append(kw["target_path"])
            return generation.DPIPLongItemResult(output_path=write(kw["target_path"]), status="complete")

        monkeypatch.setattr(generation, "generate_dpip_8word_item", fake_8word)
        monkeypatch.setattr(generation, "generate_dpip_3stop_item", fake_3stop)
        monkeypatch.setattr(generation, "generate_dpip_long_route", fake_route)

        def view(route_type):
            base = _trip_view("Origin")
            return RouteView(
                selection=RouteSelection("101", "O", route_type), stops=base.stops, sequences=base.sequences,
                termini=(TerminusRecord(code="101-O", route="101", destination="O"),),
            )

        options = GenerationOptions(
            display_system="Hanover",
            families=frozenset({"dpip_8word", "dpip_3stop", "dpip_long_route"}),
            audio_root=tmp_path, asset_root=tmp_path, project_root=tmp_path / "out", reviewed_hof_values={},
        )
        from app.kmb_hof.models import FareDataset
        report = generation.run_generation_multi(
            route_views=(view("1"), view("2")),
            fare_dataset=FareDataset(routes=(), source_url="u", source_sha256="a", cache_status="fresh"),
            options=options,
            workbook_metadata={"source_id": "t", "sha256": "d", "cache_status": "fresh"},
        )
        assert [(i.family, i.status, i.item_key) for i in report.items if i.family == "dpip_trip_key"] == [
            ("dpip_trip_key", "failed", "101_O_2")
        ]
        assert calls["8word"].count("~101_TPC") == 1
        assert len(calls["route"]) == 1
        assert len(calls["3stop"]) == 2
