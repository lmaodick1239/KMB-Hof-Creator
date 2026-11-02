"""Tests for generation orchestration and manifest publishing."""

import json
import shutil
import tempfile
from types import SimpleNamespace
from pathlib import Path

import pytest

from app.kmb_hof.generation import run_generation, run_generation_multi
from app.kmb_hof.models import (
    FareDataset,
    FareRecord,
    GenerationOptions,
    RouteFareRecord,
    RouteFareList,
    RouteSelection,
    RouteView,
    SectionBoundary,
    SequenceRecord,
    StopRecord,
    TerminusRecord,
)


@pytest.fixture
def temp_project_dir(tmp_path):
    """Create temporary project directory."""
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    return project_dir


@pytest.fixture
def temp_audio_dir(tmp_path):
    """Create temporary audio directory with test files."""
    audio_dir = tmp_path / "audio"
    audio_dir.mkdir()
    
    # Create minimal audio files (stub MP3 headers)
    for name in ["canton.mp3", "english.mp3", "mandarin.mp3"]:
        audio_file = audio_dir / name
        # Write minimal MP3 header (ID3v2 + frame header)
        audio_file.write_bytes(
            b"ID3\x04\x00\x00\x00\x00\x00\x00"  # ID3v2.4 header
            b"\xff\xfb\x90\x00"  # MPEG frame header
            + b"\x00" * 100  # Padding
        )
    
    return audio_dir


@pytest.fixture
def temp_asset_dir(tmp_path):
    """Create temporary asset directory with stub fonts/templates."""
    asset_dir = tmp_path / "assets"
    asset_dir.mkdir()
    
    # Create fonts directory with stub files
    fonts_dir = asset_dir / "fonts"
    fonts_dir.mkdir()
    (fonts_dir / "MicrosoftJhengHei-Bold.ttf").write_bytes(b"stub font")
    (fonts_dir / "NewKailun_MingLiU.ttf").write_bytes(b"stub font")
    
    # Create templates directory with stub files
    templates_dir = asset_dir / "templates"
    templates_dir.mkdir()
    
    from PIL import Image
    
    # Create minimal template images
    Image.new("RGB", (7, 7), color="white").save(templates_dir / "pixel.png")
    Image.new("RGB", (1080, 181), color="#e1e6ed").save(templates_dir / "rail.png")
    Image.new("RGB", (2598, 558), color="#e1e6ed").save(templates_dir / "blank_3stop.png")
    Image.new("RGB", (2598, 1088), color="#e1e6ed").save(templates_dir / "base_5stop.png")
    Image.new("RGB", (2598, 307), color="#e1e6ed").save(templates_dir / "end_5stop.png")
    for path in (Path(__file__).parent / "fixtures" / "test_assets" / "templates").glob("long*.png"):
        shutil.copyfile(path, templates_dir / path.name)
    
    return asset_dir


@pytest.fixture
def sample_stops():
    """Sample stop records."""
    return (
        StopRecord(
            stop_id="S001",
            name_tc="中環碼頭",
            name_en="Central Ferry Pier",
            name_pth="Zhonghuan Matou",
            audio_tc="canton.mp3",
            audio_en="english.mp3",
            audio_pth="mandarin.mp3",
            autoskip=True,
        ),
        StopRecord(
            stop_id="S002",
            name_tc="金鐘站",
            name_en="Admiralty Station",
            name_pth="Jinzhong Zhan",
            audio_tc="canton.mp3",
            audio_en="english.mp3",
            audio_pth="mandarin.mp3",
            autoskip=True,
        ),
    )


@pytest.fixture
def sample_route_view(sample_stops):
    """Sample route view."""
    return RouteView(
        selection=RouteSelection(route="101", bound="O", route_type="1"),
        stops=sample_stops,
        sequences=(
            SequenceRecord(
                route="101",
                bound="O",
                route_type="1",
                sequence=1,
                stop_id="S001",
                record_kind="stop",
            ),
            SequenceRecord(
                route="101",
                bound="O",
                route_type="1",
                sequence=2,
                stop_id="S002",
                record_kind="stop",
            ),
        ),
        termini=(
            TerminusRecord(
                code="T001",
                route="101",
                destination="Central",
                busfull="Bus Full",
            ),
        ),
    )


@pytest.fixture
def sample_fare_dataset():
    """Sample fare dataset."""
    return FareDataset(
        routes=(
            RouteFareRecord(
                route_id="101-O",
                company_code="KMB",
                route_name_en="101",
                full_fare="4.90",
                route_seq=1,
                section_fares=(),
            ),
        ),
        source_url="https://example.com/fares.json",
        source_sha256="abc123",
        cache_status="fresh",
    )


@pytest.fixture
def workbook_metadata():
    """Sample workbook metadata."""
    return {
        "source_id": "test_workbook",
        "sha256": "def456",
        "cache_status": "fresh",
    }


def test_run_generation_success_audio_only(
    temp_project_dir,
    temp_audio_dir,
    temp_asset_dir,
    sample_route_view,
    sample_fare_dataset,
    workbook_metadata,
):
    """Test successful generation with audio family only."""
    options = GenerationOptions(
        display_system="Hanover",
        families=frozenset({"audio"}),
        audio_root=temp_audio_dir,
        asset_root=temp_asset_dir,
        project_root=temp_project_dir,
        reviewed_hof_values={},
    )
    
    report = run_generation(
        route_view=sample_route_view,
        fare_dataset=sample_fare_dataset,
        options=options,
        workbook_metadata=workbook_metadata,
    )
    
    assert report.run_id
    assert report.selection.route == "101"
    assert len(report.items) == 4  # Both runtime identities are assembled per stop
    
    # Check manifest exists
    assert report.manifest_path.exists()
    
    # Parse manifest
    with open(report.manifest_path, encoding="utf-8") as f:
        manifest = json.load(f)
    
    assert manifest["run_id"] == report.run_id
    assert manifest["route"] == "101"
    assert manifest["bound"] == "O"
    assert manifest["enabled_families"] == ["audio"]
    assert len(manifest["output_items"]) == 4
    
    # Check audio files published to OMSI runtime path structure
    sound_dir = temp_project_dir / "GX7767Electronics" / "GX7767_GPSHoilun" / "Sound"
    assert sound_dir.exists()
    assert (sound_dir / "Central Ferry Pier.wav").exists()
    assert (sound_dir / "Central Ferry Pier.wav").exists()
    assert (sound_dir / "Admiralty Station.wav").exists()
    assert (sound_dir / "Admiralty Station.wav").exists()


def test_hof_runtime_markers_are_preserved_in_generated_sound_and_mon_paths(
    temp_project_dir, temp_audio_dir, temp_asset_dir, sample_route_view, sample_fare_dataset, workbook_metadata
):
    options = GenerationOptions(
        display_system="Hanover",
        families=frozenset({"audio"}),
        audio_root=temp_audio_dir,
        asset_root=temp_asset_dir,
        project_root=temp_project_dir,
        reviewed_hof_values={},
    )

    run_generation(sample_route_view, sample_fare_dataset, options, workbook_metadata)

    runtime_root = temp_project_dir / "GX7767Electronics" / "GX7767_GPSHoilun"
    assert (runtime_root / "Sound" / "Central Ferry Pier.wav").exists()


def test_run_generation_passes_route_fare_list_to_hof_builder(
    temp_project_dir, temp_audio_dir, temp_asset_dir, sample_route_view,
    sample_fare_dataset, workbook_metadata, monkeypatch,
):
    from app.kmb_hof import generation

    route_fare_list = RouteFareList(entries=(), source_url="test")
    received = []

    class Hof:
        def export_hof(self, path): pass
        def export_hof_v2(self, path): pass
        def save_to_db(self, path): pass

    hof_result = SimpleNamespace(hof=Hof(), unresolved=(), warnings=())

    monkeypatch.setattr(generation, "build_hof_from_route", lambda **kwargs: (
        received.append(kwargs.get("route_fare_list")) or hof_result
    ))
    options = GenerationOptions(
        display_system="Hanover", families=frozenset({"hof"}),
        audio_root=temp_audio_dir, asset_root=temp_asset_dir,
        project_root=temp_project_dir,
    )

    generation.run_generation(
        sample_route_view, sample_fare_dataset, options, workbook_metadata,
        route_fare_list=route_fare_list,
    )

    assert received == [route_fare_list]


def test_run_generation_multi_passes_route_fare_list_to_hof_builder(
    temp_project_dir, temp_audio_dir, temp_asset_dir, sample_route_view,
    sample_fare_dataset, workbook_metadata, monkeypatch,
):
    from app.kmb_hof import generation

    route_fare_list = RouteFareList(entries=(), source_url="test")
    received = []

    class Hof:
        def export_hof(self, path): pass
        def export_hof_v2(self, path): pass
        def save_to_db(self, path): pass

    hof_result = SimpleNamespace(hof=Hof(), unresolved=(), warnings=())
    monkeypatch.setattr(generation, "build_hof_from_route", lambda **kwargs: (
        received.append(kwargs.get("route_fare_list")) or hof_result
    ))
    options = GenerationOptions(
        display_system="Hanover", families=frozenset({"hof"}),
        audio_root=temp_audio_dir, asset_root=temp_asset_dir,
        project_root=temp_project_dir,
    )

    generation.run_generation_multi(
        (sample_route_view,), sample_fare_dataset, options, workbook_metadata,
        route_fare_list=route_fare_list,
    )

    assert received == [route_fare_list]


def test_run_generation_dpip_8word_passes_stop_name(
    temp_project_dir,
    temp_audio_dir,
    temp_asset_dir,
    sample_route_view,
    sample_fare_dataset,
    workbook_metadata,
    monkeypatch,
):
    """DPIP 8-word orchestration supplies the generator's required stop name."""
    from app.kmb_hof import generation

    calls = []

    def fake_generate(**kwargs):
        calls.append(kwargs)
        kwargs["target_path"].parent.mkdir(parents=True, exist_ok=True)
        kwargs["target_path"].write_bytes(b"png")
        return generation.DPIPItemResult(
            output_path=kwargs["target_path"],
            status="complete",
        )

    monkeypatch.setattr(generation, "generate_dpip_8word_item", fake_generate)
    monkeypatch.setattr(generation, "check_font_assets", lambda _: object())
    monkeypatch.setattr(generation, "check_template_assets", lambda _: object())

    options = GenerationOptions(
        display_system="Hanover",
        families=frozenset({"dpip_8word"}),
        audio_root=temp_audio_dir,
        asset_root=temp_asset_dir,
        project_root=temp_project_dir,
    )
    report = run_generation(sample_route_view, sample_fare_dataset, options, workbook_metadata)

    assert report.items
    assert all(call["stop_name"] for call in calls)


def test_dpip_8word_family_calls_generator_with_real_signature(tmp_path, monkeypatch):
    """Welcome and stop calls satisfy the real generator signature and pass English text."""
    import inspect

    from app.kmb_hof import generation
    from app.kmb_hof.textures.dpip_basic import generate_dpip_8word_item

    real_signature = inspect.signature(generate_dpip_8word_item)
    calls = []

    def spy(*args, **kwargs):
        bound = real_signature.bind(*args, **kwargs)
        calls.append(dict(bound.arguments))
        return [generation.DPIPItemResult(output_path=kwargs["target_path"], status="complete")]

    monkeypatch.setattr(generation, "generate_dpip_8word_item", spy)

    stop = StopRecord(
        stop_id="S001",
        name_tc="中環~碼頭",
        name_en="Central Ferry Pier",
        name_pth="Zhonghuan Matou",
        audio_tc="canton.mp3",
        audio_en="english.mp3",
        audio_pth="mandarin.mp3",
        autoskip=True,
    )
    route_view = RouteView(
        selection=RouteSelection(route="101", bound="O", route_type="1"),
        stops=(stop,),
        sequences=(
            SequenceRecord(route="101", bound="O", route_type="1", sequence=0,
                           stop_id="S001101W", record_kind="stop"),
            SequenceRecord(route="101", bound="O", route_type="1", sequence=1,
                           stop_id="S001", record_kind="stop"),
        ),
        termini=(),
    )

    results = generation._run_dpip_8word_family(route_view, object(), object(), tmp_path)

    assert [r.warnings for r in results] == [()] * 3
    assert [r.status for r in results] == ["complete"] * 3
    assert [c["eng_text"] for c in calls] == ["Central Ferry Pier"] * 3
    assert [c["chi_text"] for c in calls] == ["中環碼頭"] * 3
    # name_tc "中環~碼頭" has one "~" -> pagecode "~" (spec 3.1); stem == HOF name (spec 3.3)
    assert [c["output_stem"] for c in calls[1:]] == ["_~Central Ferry Pier", "~Central Ferry Pier"]


def test_run_generation_disabled_family(
    temp_project_dir,
    temp_audio_dir,
    temp_asset_dir,
    sample_route_view,
    sample_fare_dataset,
    workbook_metadata,
):
    """Test generation with disabled family (not in enabled set)."""
    options = GenerationOptions(
        display_system="Hanover",
        families=frozenset({"audio"}),  # Only audio, no LED
        audio_root=temp_audio_dir,
        asset_root=temp_asset_dir,
        project_root=temp_project_dir,
        reviewed_hof_values={},
    )
    
    report = run_generation(
        route_view=sample_route_view,
        fare_dataset=sample_fare_dataset,
        options=options,
        workbook_metadata=workbook_metadata,
    )
    
    # Check only audio items generated
    assert all(item.family == "audio" for item in report.items)
    assert not any(item.family == "led8" for item in report.items)
    
    # Check manifest reflects enabled families
    with open(report.manifest_path, encoding="utf-8") as f:
        manifest = json.load(f)
    
    assert "led8" not in manifest["enabled_families"]
    assert "audio" in manifest["enabled_families"]


def test_run_generation_one_family_failure_others_succeed(
    temp_project_dir,
    temp_audio_dir,
    temp_asset_dir,
    sample_route_view,
    sample_fare_dataset,
    workbook_metadata,
    monkeypatch,
):
    """Test one family failure does not affect other families."""
    # Make audio generation fail by removing audio files
    shutil.rmtree(temp_audio_dir)
    temp_audio_dir.mkdir()
    
    options = GenerationOptions(
        display_system="Hanover",
        families=frozenset({"audio", "dpip_long_color", "dpip_long_dot"}),
        audio_root=temp_audio_dir,
        asset_root=temp_asset_dir,
        project_root=temp_project_dir,
        reviewed_hof_values={},
    )
    
    report = run_generation(
        route_view=sample_route_view,
        fare_dataset=sample_fare_dataset,
        options=options,
        workbook_metadata=workbook_metadata,
    )
    
    # Check audio items are partial (missing files)
    audio_items = [item for item in report.items if item.family == "audio"]
    assert all(item.status == "partial" for item in audio_items)
    
    # Check long color/dot items still generated
    long_color_items = [item for item in report.items if item.family == "dpip_long_color"]
    assert len(long_color_items) == 1
    assert long_color_items[0].status in ("complete", "failed")
    
    long_dot_items = [item for item in report.items if item.family == "dpip_long_dot"]
    assert len(long_dot_items) == 1
    assert long_dot_items[0].status in ("complete", "failed")


def test_run_generation_partial_item_publishing(
    temp_project_dir,
    temp_audio_dir,
    temp_asset_dir,
    sample_route_view,
    sample_fare_dataset,
    workbook_metadata,
):
    """Test partial items are published with warnings."""
    # Remove mandarin audio to create partial items
    (temp_audio_dir / "mandarin.mp3").unlink()
    
    options = GenerationOptions(
        display_system="Hanover",
        families=frozenset({"audio"}),
        audio_root=temp_audio_dir,
        asset_root=temp_asset_dir,
        project_root=temp_project_dir,
        reviewed_hof_values={},
    )
    
    report = run_generation(
        route_view=sample_route_view,
        fare_dataset=sample_fare_dataset,
        options=options,
        workbook_metadata=workbook_metadata,
    )
    
    # Check items are marked partial
    assert all(item.status == "partial" for item in report.items if item.family == "audio")
    
    # Check audio files still published to OMSI runtime path
    sound_dir = temp_project_dir / "GX7767Electronics" / "GX7767_GPSHoilun" / "Sound"
    assert (sound_dir / "Central Ferry Pier.wav").exists()
    assert (sound_dir / "Admiralty Station.wav").exists()
    
    # Check manifest records partial status
    with open(report.manifest_path, encoding="utf-8") as f:
        manifest = json.load(f)
    
    audio_items = [item for item in manifest["output_items"] if item["family"] == "audio"]
    assert all(item["status"] == "partial" for item in audio_items)


def test_run_generation_manifest_deterministic_order(
    temp_project_dir,
    temp_audio_dir,
    temp_asset_dir,
    sample_route_view,
    sample_fare_dataset,
    workbook_metadata,
):
    """Test manifest output items are in deterministic order."""
    options = GenerationOptions(
        display_system="Hanover",
        families=frozenset({"audio", "dpip_long_color"}),
        audio_root=temp_audio_dir,
        asset_root=temp_asset_dir,
        project_root=temp_project_dir,
        reviewed_hof_values={},
    )
    
    report = run_generation(
        route_view=sample_route_view,
        fare_dataset=sample_fare_dataset,
        options=options,
        workbook_metadata=workbook_metadata,
    )
    
    with open(report.manifest_path, encoding="utf-8") as f:
        manifest = json.load(f)
    
    # Check items are sorted by family then item_key
    items = manifest["output_items"]
    families = [item["family"] for item in items]
    
    # Audio items should come before dpip_long_color (alphabetical)
    audio_idx = next(i for i, f in enumerate(families) if f == "audio")
    dpip_idx = next((i for i, f in enumerate(families) if f == "dpip_long_color"), None)
    
    if dpip_idx is not None:
        assert audio_idx < dpip_idx
    
    # Within audio family, items should be sorted by item_key
    audio_items = [item for item in items if item["family"] == "audio"]
    item_keys = [item["item_key"] for item in audio_items]
    assert item_keys == sorted(item_keys)


def test_run_generation_manifest_includes_full_metadata(
    temp_project_dir,
    temp_audio_dir,
    temp_asset_dir,
    sample_route_view,
    sample_fare_dataset,
    workbook_metadata,
):
    """Test manifest includes comprehensive metadata."""
    options = GenerationOptions(
        display_system="Hanover",
        families=frozenset({"audio"}),
        audio_root=temp_audio_dir,
        asset_root=temp_asset_dir,
        project_root=temp_project_dir,
        reviewed_hof_values={"test_key": "test_value"},
    )
    
    report = run_generation(
        route_view=sample_route_view,
        fare_dataset=sample_fare_dataset,
        options=options,
        workbook_metadata=workbook_metadata,
    )
    
    with open(report.manifest_path, encoding="utf-8") as f:
        manifest = json.load(f)
    
    # Check required metadata fields
    assert manifest["run_id"]
    assert manifest["route"] == "101"
    assert manifest["bound"] == "O"
    assert manifest["route_type"] == "1"
    assert manifest["workbook_id"] == "test_workbook"
    assert manifest["workbook_sha256"] == "def456"
    assert manifest["workbook_cache_status"] == "fresh"
    assert manifest["fare_source_url"] == "https://example.com/fares.json"
    assert manifest["fare_source_sha256"] == "abc123"
    assert manifest["fare_cache_status"] == "fresh"
    assert manifest["full_fare"] == "4.90"
    assert manifest["enabled_families"] == ["audio"]
    assert manifest["display_system"] == "Hanover"
    assert manifest["audio_root"] == str(temp_audio_dir)
    assert manifest["asset_root"] == str(temp_asset_dir)
    assert manifest["project_root"] == str(temp_project_dir)
    assert manifest["reviewed_hof_values"] == {"test_key": "test_value"}
    assert isinstance(manifest["input_asset_hashes"], dict)
    assert isinstance(manifest["output_items"], list)
    assert isinstance(manifest["warnings"], list)


def test_run_generation_manifest_includes_output_hashes(
    temp_project_dir,
    temp_audio_dir,
    temp_asset_dir,
    sample_route_view,
    sample_fare_dataset,
    workbook_metadata,
):
    """Test manifest includes output file hashes."""
    options = GenerationOptions(
        display_system="Hanover",
        families=frozenset({"audio"}),
        audio_root=temp_audio_dir,
        asset_root=temp_asset_dir,
        project_root=temp_project_dir,
        reviewed_hof_values={},
    )
    
    report = run_generation(
        route_view=sample_route_view,
        fare_dataset=sample_fare_dataset,
        options=options,
        workbook_metadata=workbook_metadata,
    )
    
    with open(report.manifest_path, encoding="utf-8") as f:
        manifest = json.load(f)
    
    # Check output hashes exist
    for item in manifest["output_items"]:
        if item["output_paths"]:
            assert "output_hashes" in item
            assert isinstance(item["output_hashes"], dict)
            
            # Check each output path has a hash
            for output_path in item["output_paths"]:
                assert output_path in item["output_hashes"]
                assert len(item["output_hashes"][output_path]) == 64  # SHA-256 hex


def test_run_generation_missing_assets_fails_texture_families(
    temp_project_dir,
    temp_audio_dir,
    sample_route_view,
    sample_fare_dataset,
    workbook_metadata,
    tmp_path,
):
    """Test missing assets fail texture families but not audio."""
    # Create asset dir without fonts
    empty_asset_dir = tmp_path / "empty_assets"
    empty_asset_dir.mkdir()
    
    options = GenerationOptions(
        display_system="Hanover",
        families=frozenset({"audio", "led8", "dpip_8word", "hof"}),
        audio_root=temp_audio_dir,
        asset_root=empty_asset_dir,
        project_root=temp_project_dir,
        reviewed_hof_values={},
    )
    
    report = run_generation(
        route_view=sample_route_view,
        fare_dataset=sample_fare_dataset,
        options=options,
        workbook_metadata=workbook_metadata,
    )
    
    # Check audio items succeeded
    audio_items = [item for item in report.items if item.family == "audio"]
    assert len(audio_items) == 4
    assert all(item.status in ("complete", "partial") for item in audio_items)
    
    # Check texture families failed with asset errors
    texture_items = [item for item in report.items if item.family in ("led8", "dpip_8word")]
    assert all(item.status == "failed" for item in texture_items)
    assert all("Asset validation failed" in str(item.warnings) for item in texture_items)

    hof_items = [item for item in report.items if item.family == "hof"]
    assert len(hof_items) == 1
    assert hof_items[0].status in ("complete", "partial")
    assert all(path.exists() for path in hof_items[0].output_paths)


def test_run_generation_empty_route_view(
    temp_project_dir,
    temp_audio_dir,
    temp_asset_dir,
    sample_fare_dataset,
    workbook_metadata,
):
    """Test generation with empty route view (no stops)."""
    empty_route_view = RouteView(
        selection=RouteSelection(route="999", bound="I", route_type="1"),
        stops=(),
        sequences=(),
        termini=(),
    )
    
    options = GenerationOptions(
        display_system="Hanover",
        families=frozenset({"audio"}),
        audio_root=temp_audio_dir,
        asset_root=temp_asset_dir,
        project_root=temp_project_dir,
        reviewed_hof_values={},
    )
    
    report = run_generation(
        route_view=empty_route_view,
        fare_dataset=sample_fare_dataset,
        options=options,
        workbook_metadata=workbook_metadata,
    )
    
    # Check no items generated (no stops)
    audio_items = [item for item in report.items if item.family == "audio"]
    assert len(audio_items) == 0
    
    # Check manifest still written
    assert report.manifest_path.exists()


def test_run_generation_staging_cleanup(
    temp_project_dir,
    temp_audio_dir,
    temp_asset_dir,
    sample_route_view,
    sample_fare_dataset,
    workbook_metadata,
):
    """Test staging directory is cleaned up after generation."""
    options = GenerationOptions(
        display_system="Hanover",
        families=frozenset({"audio"}),
        audio_root=temp_audio_dir,
        asset_root=temp_asset_dir,
        project_root=temp_project_dir,
        reviewed_hof_values={},
    )
    
    report = run_generation(
        route_view=sample_route_view,
        fare_dataset=sample_fare_dataset,
        options=options,
        workbook_metadata=workbook_metadata,
    )
    
    # Check no staging directories remain
    staging_dirs = list(temp_project_dir.glob(".staging_*"))
    assert len(staging_dirs) == 0


def test_run_generation_long_families_single_item(
    temp_project_dir,
    temp_audio_dir,
    temp_asset_dir,
    sample_route_view,
    sample_fare_dataset,
    workbook_metadata,
):
    """Test long families generate single route-level item."""
    options = GenerationOptions(
        display_system="Hanover",
        families=frozenset({"dpip_long_color", "dpip_long_dot"}),
        audio_root=temp_audio_dir,
        asset_root=temp_asset_dir,
        project_root=temp_project_dir,
        reviewed_hof_values={},
    )
    
    report = run_generation(
        route_view=sample_route_view,
        fare_dataset=sample_fare_dataset,
        options=options,
        workbook_metadata=workbook_metadata,
    )
    
    # Check one item per long family (route-level, not per-stop)
    long_color_items = [item for item in report.items if item.family == "dpip_long_color"]
    assert len(long_color_items) == 1
    assert long_color_items[0].item_key == "101"
    
    long_dot_items = [item for item in report.items if item.family == "dpip_long_dot"]
    assert len(long_dot_items) == 1
    assert long_dot_items[0].item_key == "101"


def test_section_fare_resolution_exact_match(
    temp_project_dir,
    temp_audio_dir,
    temp_asset_dir,
    sample_stops,
    workbook_metadata,
):
    """Test section fare exact match resolution."""
    # Create route view with section marker BETWEEN stops
    route_view = RouteView(
        selection=RouteSelection(route="101", bound="O", route_type="1"),
        stops=sample_stops,
        sequences=(
            SequenceRecord(
                route="101",
                bound="O",
                route_type="1",
                sequence=1,
                stop_id="S001",
                record_kind="stop",
            ),
            SequenceRecord(
                route="101",
                bound="O",
                route_type="1",
                sequence=50,
                stop_id="SECT_A",
                record_kind="section",
            ),
            SequenceRecord(
                route="101",
                bound="O",
                route_type="1",
                sequence=100,
                stop_id="S002",

                record_kind="stop",

            ),
        ),
        termini=(),
    )
    
    # Create fare dataset with section fare
    fare_dataset = FareDataset(
        routes=(
            RouteFareRecord(
                route_id="101-O",
                company_code="KMB",
                route_name_en="101",
                full_fare="4.90",
                route_seq=1,
                section_fares=(
                    FareRecord(
                        route_id="101-O",
                        route_seq=1,
                        day_code=1,
                        on_seq=1,
                        off_seq=100,
                        price="2.50",
                        last_update_date="2024-01-01",
                    ),
                ),
            ),
        ),
        source_url="https://example.com/fares.json",
        source_sha256="abc123",
        cache_status="fresh",
    )
    
    options = GenerationOptions(
        display_system="Hanover",
        families=frozenset({"audio"}),
        audio_root=temp_audio_dir,
        asset_root=temp_asset_dir,
        project_root=temp_project_dir,
        reviewed_hof_values={},
    )
    
    report = run_generation(
        route_view=route_view,
        fare_dataset=fare_dataset,
        options=options,
        workbook_metadata=workbook_metadata,
    )
    
    # Check manifest has resolved section fare
    with open(report.manifest_path, encoding="utf-8") as f:
        manifest = json.load(f)
    
    assert len(manifest["resolved_section_fares"]) == 1
    resolved = manifest["resolved_section_fares"][0]
    assert resolved["route_id"] == "101-O"
    assert resolved["route_seq"] == 1
    assert resolved["section_seq"] == 50
    assert resolved["on_seq"] == 1
    assert resolved["off_seq"] == 100
    assert resolved["day_code"] == 1
    assert resolved["price"] == "2.50"
    assert resolved["last_update_date"] == "2024-01-01"
    
    assert len(manifest["unresolved_section_fares"]) == 0


def test_section_fare_resolution_no_match(
    temp_project_dir,
    temp_audio_dir,
    temp_asset_dir,
    sample_stops,
    workbook_metadata,
):
    """Test section fare unresolved when no matching fare record."""
    # Create route view with section marker
    route_view = RouteView(
        selection=RouteSelection(route="101", bound="O", route_type="1"),
        stops=sample_stops,
        sequences=(
            SequenceRecord(
                route="101",
                bound="O",
                route_type="1",
                sequence=1,
                stop_id="S001",
                record_kind="stop",
            ),
            SequenceRecord(
                route="101",
                bound="O",
                route_type="1",
                sequence=50,
                stop_id="SECT_A",
                record_kind="section",
            ),
            SequenceRecord(
                route="101",
                bound="O",
                route_type="1",
                sequence=100,
                stop_id="S002",
                record_kind="stop",
            ),
        ),
        termini=(),
    )
    
    # Create fare dataset WITHOUT section fare
    fare_dataset = FareDataset(
        routes=(
            RouteFareRecord(
                route_id="101-O",
                company_code="KMB",
                route_name_en="101",
                full_fare="4.90",
                route_seq=1,
                section_fares=(),  # Empty
            ),
        ),
        source_url="https://example.com/fares.json",
        source_sha256="abc123",
        cache_status="fresh",
    )
    
    options = GenerationOptions(
        display_system="Hanover",
        families=frozenset({"audio"}),
        audio_root=temp_audio_dir,
        asset_root=temp_asset_dir,
        project_root=temp_project_dir,
        reviewed_hof_values={},
    )
    
    report = run_generation(
        route_view=route_view,
        fare_dataset=fare_dataset,
        options=options,
        workbook_metadata=workbook_metadata,
    )
    
    # Check manifest has unresolved section fare
    with open(report.manifest_path, encoding="utf-8") as f:
        manifest = json.load(f)
    
    assert len(manifest["resolved_section_fares"]) == 0
    assert len(manifest["unresolved_section_fares"]) == 1
    
    unresolved = manifest["unresolved_section_fares"][0]
    assert unresolved["route_id"] == "101-O"
    assert unresolved["route_seq"] == 1
    assert unresolved["section_seq"] == 50
    assert unresolved["on_seq"] == 1
    assert unresolved["off_seq"] == 100
    assert "No matching fare record found" in unresolved["reason"]


def test_section_fare_resolution_conflicting_records(
    temp_project_dir,
    temp_audio_dir,
    temp_asset_dir,
    sample_stops,
    workbook_metadata,
):
    """Test section fare unresolved when conflicting fare records exist."""
    # Create route view with section marker
    route_view = RouteView(
        selection=RouteSelection(route="101", bound="O", route_type="1"),
        stops=sample_stops,
        sequences=(
            SequenceRecord(
                route="101",
                bound="O",
                route_type="1",
                sequence=1,
                stop_id="S001",
                record_kind="stop",
            ),
            SequenceRecord(
                route="101",
                bound="O",
                route_type="1",
                sequence=50,
                stop_id="SECT_A",
                record_kind="section",
            ),
            SequenceRecord(
                route="101",
                bound="O",
                route_type="1",
                sequence=100,
                stop_id="S002",
                record_kind="stop",
            ),
        ),
        termini=(),
    )
    
    # Create fare dataset with CONFLICTING section fares (different day_code)
    fare_dataset = FareDataset(
        routes=(
            RouteFareRecord(
                route_id="101-O",
                company_code="KMB",
                route_name_en="101",
                full_fare="4.90",
                route_seq=1,
                section_fares=(
                    FareRecord(
                        route_id="101-O",
                        route_seq=1,
                        day_code=1,
                        on_seq=1,
                        off_seq=100,
                        price="2.50",
                        last_update_date="2024-01-01",
                    ),
                    FareRecord(
                        route_id="101-O",
                        route_seq=1,
                        day_code=2,
                        on_seq=1,
                        off_seq=100,
                        price="3.00",
                        last_update_date="2024-01-01",
                    ),
                ),
            ),
        ),
        source_url="https://example.com/fares.json",
        source_sha256="abc123",
        cache_status="fresh",
    )
    
    options = GenerationOptions(
        display_system="Hanover",
        families=frozenset({"audio"}),
        audio_root=temp_audio_dir,
        asset_root=temp_asset_dir,
        project_root=temp_project_dir,
        reviewed_hof_values={},
    )
    
    report = run_generation(
        route_view=route_view,
        fare_dataset=fare_dataset,
        options=options,
        workbook_metadata=workbook_metadata,
    )
    
    # Check manifest has unresolved with conflict reason
    with open(report.manifest_path, encoding="utf-8") as f:
        manifest = json.load(f)
    
    assert len(manifest["resolved_section_fares"]) == 0
    assert len(manifest["unresolved_section_fares"]) == 1
    
    unresolved = manifest["unresolved_section_fares"][0]
    assert unresolved["route_id"] == "101-O"
    assert unresolved["section_seq"] == 50
    assert "Conflicting fares: 2 records" in unresolved["reason"]
    assert "conflicting_fares" in unresolved
    assert len(unresolved["conflicting_fares"]) == 2


def test_section_fare_resolution_route_not_in_dataset(
    temp_project_dir,
    temp_audio_dir,
    temp_asset_dir,
    sample_stops,
    workbook_metadata,
):
    """Test section fare unresolved when route not in FareDataset."""
    # Create route view with section marker
    route_view = RouteView(
        selection=RouteSelection(route="999", bound="I", route_type="1"),
        stops=sample_stops,
        sequences=(
            SequenceRecord(
                route="999",
                bound="I",
                route_type="1",
                sequence=1,
                stop_id="S001",
                record_kind="stop",
            ),
            SequenceRecord(
                route="999",
                bound="I",
                route_type="1",
                sequence=50,
                stop_id="SECT_A",
                record_kind="section",
            ),
            SequenceRecord(
                route="999",
                bound="I",
                route_type="1",
                sequence=100,
                stop_id="S002",
                record_kind="stop",
            ),
        ),
        termini=(),
    )
    
    # Create fare dataset WITHOUT route 999-I
    fare_dataset = FareDataset(
        routes=(
            RouteFareRecord(
                route_id="101-O",
                company_code="KMB",
                route_name_en="101",
                full_fare="4.90",
                route_seq=1,
                section_fares=(),
            ),
        ),
        source_url="https://example.com/fares.json",
        source_sha256="abc123",
        cache_status="fresh",
    )
    
    options = GenerationOptions(
        display_system="Hanover",
        families=frozenset({"audio"}),
        audio_root=temp_audio_dir,
        asset_root=temp_asset_dir,
        project_root=temp_project_dir,
        reviewed_hof_values={},
    )
    
    report = run_generation(
        route_view=route_view,
        fare_dataset=fare_dataset,
        options=options,
        workbook_metadata=workbook_metadata,
    )
    
    # Check manifest has unresolved with route not found reason
    with open(report.manifest_path, encoding="utf-8") as f:
        manifest = json.load(f)
    
    assert len(manifest["resolved_section_fares"]) == 0
    assert len(manifest["unresolved_section_fares"]) == 1
    
    unresolved = manifest["unresolved_section_fares"][0]
    assert unresolved["route_id"] == "999-I"
    assert "Route 999-I not found in FareDataset" in unresolved["reason"]


def test_section_fare_resolution_no_sections(
    temp_project_dir,
    temp_audio_dir,
    temp_asset_dir,
    sample_route_view,
    sample_fare_dataset,
    workbook_metadata,
):
    """Test section fare resolution with no section markers."""
    options = GenerationOptions(
        display_system="Hanover",
        families=frozenset({"audio"}),
        audio_root=temp_audio_dir,
        asset_root=temp_asset_dir,
        project_root=temp_project_dir,
        reviewed_hof_values={},
    )
    
    report = run_generation(
        route_view=sample_route_view,
        fare_dataset=sample_fare_dataset,
        options=options,
        workbook_metadata=workbook_metadata,
    )
    
    # Check manifest has no section fares
    with open(report.manifest_path, encoding="utf-8") as f:
        manifest = json.load(f)
    
    assert len(manifest["resolved_section_fares"]) == 0
    assert len(manifest["unresolved_section_fares"]) == 0


def test_run_generation_multi_single_hof_output(
    temp_project_dir,
    temp_audio_dir,
    temp_asset_dir,
    sample_stops,
    workbook_metadata,
):
    """Test multi-route generation produces single project-level HOF output."""
    route1_view = RouteView(
        selection=RouteSelection(route="101", bound="O", route_type="1"),
        stops=sample_stops[:1],
        sequences=(
            SequenceRecord(
                route="101",
                bound="O",
                route_type="1",
                sequence=1,
                stop_id="S001",
                record_kind="stop",
            ),
        ),
        termini=(),
    )
    
    route2_view = RouteView(
        selection=RouteSelection(route="102", bound="I", route_type="1"),
        stops=sample_stops[1:],
        sequences=(
            SequenceRecord(
                route="102",
                bound="I",
                route_type="1",
                sequence=1,
                stop_id="S002",
                record_kind="stop",
            ),
        ),
        termini=(),
    )
    
    fare_dataset = FareDataset(
        routes=(
            RouteFareRecord(
                route_id="101-O",
                company_code="KMB",
                route_name_en="101",
                full_fare="4.90",
                route_seq=1,
                section_fares=(),
            ),
            RouteFareRecord(
                route_id="102-I",
                company_code="KMB",
                route_name_en="102",
                full_fare="5.50",
                route_seq=1,
                section_fares=(),
            ),
        ),
        source_url="https://example.com/fares.json",
        source_sha256="abc123",
        cache_status="fresh",
    )
    
    options = GenerationOptions(
        display_system="Hanover",
        families=frozenset({"hof"}),
        audio_root=temp_audio_dir,
        asset_root=temp_asset_dir,
        project_root=temp_project_dir,
        reviewed_hof_values={},
    )
    
    report = run_generation_multi(
        route_views=(route1_view, route2_view),
        fare_dataset=fare_dataset,
        options=options,
        workbook_metadata=workbook_metadata,
    )
    
    # Check single project-level HOF item
    hof_items = [item for item in report.items if item.family == "hof"]
    assert len(hof_items) == 1
    assert hof_items[0].item_key == "project"
    assert hof_items[0].status in ("complete", "partial")
    
    # Check HOF outputs published to project root
    hof_dir = temp_project_dir / "hof"
    assert hof_dir.exists()
    assert (hof_dir / "project_hof_v1.hof").exists()
    assert (hof_dir / "project_hof_v2.hof").exists()
    assert (hof_dir / "project_hof.db").exists()
    
    # Check manifest has multiple routes
    with open(report.manifest_path, encoding="utf-8") as f:
        manifest = json.load(f)
    
    assert "routes" in manifest
    assert len(manifest["routes"]) == 2
    assert manifest["routes"][0]["route"] == "101"
    assert manifest["routes"][0]["bound"] == "O"
    assert manifest["routes"][0]["full_fare"] == "4.90"
    assert manifest["routes"][1]["route"] == "102"
    assert manifest["routes"][1]["bound"] == "I"
    assert manifest["routes"][1]["full_fare"] == "5.50"


def test_run_generation_multi_texture_families_separate(
    temp_project_dir,
    temp_audio_dir,
    temp_asset_dir,
    sample_stops,
    workbook_metadata,
):
    """Test multi-route generation keeps texture families separate per route."""
    route1_view = RouteView(
        selection=RouteSelection(route="101", bound="O", route_type="1"),
        stops=sample_stops[:1],
        sequences=(
            SequenceRecord(
                route="101",
                bound="O",
                route_type="1",
                sequence=1,
                stop_id="S001",
                record_kind="stop",
            ),
        ),
        termini=(),
    )
    
    route2_view = RouteView(
        selection=RouteSelection(route="102", bound="I", route_type="1"),
        stops=sample_stops[1:],
        sequences=(
            SequenceRecord(
                route="102",
                bound="I",
                route_type="1",
                sequence=1,
                stop_id="S002",
                record_kind="stop",
            ),
        ),
        termini=(),
    )
    
    fare_dataset = FareDataset(
        routes=(),
        source_url="https://example.com/fares.json",
        source_sha256="abc123",
        cache_status="fresh",
    )
    
    options = GenerationOptions(
        display_system="Hanover",
        families=frozenset({"audio", "dpip_long_color"}),
        audio_root=temp_audio_dir,
        asset_root=temp_asset_dir,
        project_root=temp_project_dir,
        reviewed_hof_values={},
    )
    
    report = run_generation_multi(
        route_views=(route1_view, route2_view),
        fare_dataset=fare_dataset,
        options=options,
        workbook_metadata=workbook_metadata,
    )
    
    # Check audio items for both routes
    audio_items = [item for item in report.items if item.family == "audio"]
    assert len(audio_items) == 4  # Autoskip and ordinary HOF identities per stop
    
    # Check long color items (one per route)
    long_color_items = [item for item in report.items if item.family == "dpip_long_color"]
    assert len(long_color_items) == 2  # One per route
    
    # Check outputs published to OMSI runtime path
    sound_dir = temp_project_dir / "GX7767Electronics" / "GX7767_GPSHoilun" / "Sound"
    assert sound_dir.exists()
    assert (sound_dir / "Central Ferry Pier.wav").exists()
    assert (sound_dir / "Admiralty Station.wav").exists()


def test_run_generation_multi_manifest_route_level_fares(
    temp_project_dir,
    temp_audio_dir,
    temp_asset_dir,
    sample_stops,
    workbook_metadata,
):
    """Test multi-route manifest includes route-level fare metadata."""
    route1_view = RouteView(
        selection=RouteSelection(route="101", bound="O", route_type="1"),
        stops=sample_stops[:1],
        sequences=(
            SequenceRecord(
                route="101",
                bound="O",
                route_type="1",
                sequence=1,
                stop_id="S001",
                record_kind="stop",
            ),
            SequenceRecord(
                route="101",
                bound="O",
                route_type="1",
                sequence=50,
                stop_id="SECT_A",
                record_kind="section",
            ),
            SequenceRecord(
                route="101",
                bound="O",
                route_type="1",
                sequence=100,
                stop_id="S002",
                record_kind="stop",
            ),
        ),
        termini=(),
    )
    
    route2_view = RouteView(
        selection=RouteSelection(route="102", bound="I", route_type="1"),
        stops=sample_stops[1:],
        sequences=(
            SequenceRecord(
                route="102",
                bound="I",
                route_type="1",
                sequence=1,
                stop_id="S002",
                record_kind="stop",
            ),
        ),
        termini=(),
    )
    
    fare_dataset = FareDataset(
        routes=(
            RouteFareRecord(
                route_id="101-O",
                company_code="KMB",
                route_name_en="101",
                full_fare="4.90",
                route_seq=1,
                section_fares=(
                    FareRecord(
                        route_id="101-O",
                        route_seq=1,
                        day_code=1,
                        on_seq=1,
                        off_seq=100,
                        price="2.50",
                        last_update_date="2024-01-01",
                    ),
                ),
            ),
            RouteFareRecord(
                route_id="102-I",
                company_code="KMB",
                route_name_en="102",
                full_fare="5.50",
                route_seq=1,
                section_fares=(),
            ),
        ),
        source_url="https://example.com/fares.json",
        source_sha256="abc123",
        cache_status="fresh",
    )
    
    options = GenerationOptions(
        display_system="Hanover",
        families=frozenset({"audio"}),
        audio_root=temp_audio_dir,
        asset_root=temp_asset_dir,
        project_root=temp_project_dir,
        reviewed_hof_values={},
    )
    
    report = run_generation_multi(
        route_views=(route1_view, route2_view),
        fare_dataset=fare_dataset,
        options=options,
        workbook_metadata=workbook_metadata,
    )
    
    # Check manifest has route-level fare metadata
    with open(report.manifest_path, encoding="utf-8") as f:
        manifest = json.load(f)
    
    assert "routes" in manifest
    assert len(manifest["routes"]) == 2
    
    # Check route 1 has section fare resolved
    route1_info = manifest["routes"][0]
    assert route1_info["route"] == "101"
    assert route1_info["full_fare"] == "4.90"
    assert len(route1_info["resolved_section_fares"]) == 1
    assert route1_info["resolved_section_fares"][0]["section_seq"] == 50
    assert route1_info["resolved_section_fares"][0]["price"] == "2.50"
    
    # Check route 2 has no section fares
    route2_info = manifest["routes"][1]
    assert route2_info["route"] == "102"
    assert route2_info["full_fare"] == "5.50"
    assert len(route2_info["resolved_section_fares"]) == 0


def test_run_generation_multi_staging_cleanup(
    temp_project_dir,
    temp_audio_dir,
    temp_asset_dir,
    sample_stops,
    sample_fare_dataset,
    workbook_metadata,
):
    """Test multi-route staging directory is cleaned up after generation."""
    route_view = RouteView(
        selection=RouteSelection(route="101", bound="O", route_type="1"),
        stops=sample_stops[:1],
        sequences=(
            SequenceRecord(
                route="101",
                bound="O",
                route_type="1",
                sequence=1,
                stop_id="S001",
                record_kind="stop",
            ),
        ),
        termini=(),
    )
    
    options = GenerationOptions(
        display_system="Hanover",
        families=frozenset({"audio"}),
        audio_root=temp_audio_dir,
        asset_root=temp_asset_dir,
        project_root=temp_project_dir,
        reviewed_hof_values={},
    )
    
    report = run_generation_multi(
        route_views=(route_view,),
        fare_dataset=sample_fare_dataset,
        options=options,
        workbook_metadata=workbook_metadata,
    )
    
    # Check no staging directories remain
    staging_dirs = list(temp_project_dir.glob(".staging_*"))
    assert len(staging_dirs) == 0
    
    # Check outputs were published to OMSI runtime path
    sound_dir = temp_project_dir / "GX7767Electronics" / "GX7767_GPSHoilun" / "Sound"
    assert sound_dir.exists()


def test_run_generation_multi_output_paths_point_to_published(
    temp_project_dir,
    temp_audio_dir,
    temp_asset_dir,
    sample_stops,
    sample_fare_dataset,
    workbook_metadata,
):
    """Test multi-route output paths point to published locations, not staging."""
    route_view = RouteView(
        selection=RouteSelection(route="101", bound="O", route_type="1"),
        stops=sample_stops[:1],
        sequences=(
            SequenceRecord(
                route="101",
                bound="O",
                route_type="1",
                sequence=1,
                stop_id="S001",
                record_kind="stop",
            ),
        ),
        termini=(),
    )
    
    options = GenerationOptions(
        display_system="Hanover",
        families=frozenset({"audio"}),
        audio_root=temp_audio_dir,
        asset_root=temp_asset_dir,
        project_root=temp_project_dir,
        reviewed_hof_values={},
    )
    
    report = run_generation_multi(
        route_views=(route_view,),
        fare_dataset=sample_fare_dataset,
        options=options,
        workbook_metadata=workbook_metadata,
    )
    
    # Check all output paths exist and don't contain staging
    for item in report.items:
        for output_path in item.output_paths:
            assert output_path.exists(), f"Output path {output_path} does not exist"
            assert ".staging_" not in str(output_path), f"Output path {output_path} contains staging directory"
            assert output_path.is_relative_to(temp_project_dir)


def test_manifest_includes_explicit_fare_source(
    temp_project_dir,
    temp_audio_dir,
    temp_asset_dir,
    sample_stops,
    workbook_metadata,
):
    """Test that manifest includes explicit fare source URL and SHA256."""
    fare_dataset = FareDataset(
        routes=(),
        source_url="https://data.etabus.gov.hk/v1/transport/kmb/fare-all",
        source_sha256="test_sha256_hash",
        cache_status="fresh"
    )
    
    route_view = RouteView(
        selection=RouteSelection(route="101", bound="O", route_type="1"),
        stops=sample_stops[:1],
        sequences=(),
        termini=(),
    )
    
    options = GenerationOptions(
        display_system="Hanover",
        families=frozenset({"audio"}),
        audio_root=temp_audio_dir,
        asset_root=temp_asset_dir,
        project_root=temp_project_dir,
        reviewed_hof_values={},
    )
    
    report = run_generation(
        route_view,
        fare_dataset,
        options,
        workbook_metadata,
    )
    
    # Read manifest and check fare source fields
    manifest_data = json.loads(report.manifest_path.read_text())
    assert "fare_source_url" in manifest_data
    assert manifest_data["fare_source_url"] == "https://data.etabus.gov.hk/v1/transport/kmb/fare-all"
    assert "fare_source_sha256" in manifest_data
    assert manifest_data["fare_source_sha256"] == "test_sha256_hash"
    assert "fare_cache_status" in manifest_data
    assert manifest_data["fare_cache_status"] == "fresh"


def test_control_rows_reach_audio_family_but_not_display_families(tmp_path, monkeypatch):
    from app.kmb_hof import generation
    from app.kmb_hof.route_data import RouteDataService
    from app.kmb_hof.models import Dataset

    stops = (
        StopRecord("S001", name_tc="一", name_en="One"),
        StopRecord("BLANK00001"),
    )
    sequences = (
        SequenceRecord("101", "O", "1", 1, "S001"),
        SequenceRecord("101", "O", "1", 999, "BLANK00001"),
    )
    route_view = RouteDataService(Dataset(stops=stops, sequences=sequences)).select(
        RouteSelection("101", "O", "1")
    )

    audio_calls = []

    def fake_assemble(**kwargs):
        audio_calls.append(kwargs["target_path"].stem)
        return SimpleNamespace(status="complete", output_path=kwargs["target_path"], warnings=())

    display_calls = []

    def spy(*args, **kwargs):
        display_calls.append(kwargs["stop_name"])
        return [generation.DPIPItemResult(output_path=kwargs["target_path"], status="complete")]

    monkeypatch.setattr(generation, "assemble_audio", fake_assemble)
    monkeypatch.setattr(generation, "generate_dpip_8word_item", spy)

    generation._run_audio_family(route_view, tmp_path, tmp_path)
    generation._run_dpip_8word_family(route_view, object(), object(), tmp_path)

    assert any("BLANK00001" in stem for stem in audio_calls)
    assert all("BLANK00001" not in name for name in display_calls)
    assert any("One" in name for name in display_calls)


def _pair_view(route, bound, route_type, stop_id):
    return RouteView(
        selection=RouteSelection(route=route, bound=bound, route_type=route_type),
        stops=(StopRecord(stop_id=stop_id, name_en=stop_id, autoskip=True),),
        sequences=(SequenceRecord(route, bound, route_type, 1, stop_id, record_kind="stop"),),
    )


@pytest.mark.parametrize(
    "views,expected",
    [
        ((("101", "O", "1", "A"), ("101", "I", "1", "B")), [("O", "I")]),
        ((("101", "O", "1", "A"),), [("O", None)]),
        ((("101", "O", "1", "A"), ("101", "I", "2", "B")), [("O", None), ("I", None)]),
        (
            (("101", "O", "1", "A"), ("101", "I", "1", "B"), ("101", "Z", "1", "C")),
            [("O", None), ("I", None), ("Z", None)],
        ),
        (
            (("101", "O", "1", "A"), ("101", "O", "1", "B"), ("101", "I", "1", "C")),
            [("O", None), ("O", None), ("I", None)],
        ),
    ],
)
def test_hof_pairs_only_unique_opposite_bound_views(
    tmp_path, monkeypatch, workbook_metadata, views, expected
):
    from app.kmb_hof import generation

    calls = []

    class Hof:
        def export_hof(self, path): Path(path).write_text("")
        def export_hof_v2(self, path): Path(path).write_text("")
        def save_to_db(self, path): Path(path).write_text("")

    def fake_build(route_view, **kwargs):
        opposite = kwargs.get("opposite_view")
        calls.append((route_view.selection.bound, opposite.selection.bound if opposite else None))
        return SimpleNamespace(hof=Hof(), unresolved=(), warnings=())

    monkeypatch.setattr(generation, "build_hof_from_route", fake_build)
    options = GenerationOptions(
        display_system="Hanover",
        families=frozenset({"hof"}),
        audio_root=tmp_path / "audio",
        asset_root=tmp_path / "assets",
        project_root=tmp_path / "project",
    )
    fare_dataset = FareDataset(routes=(), source_url="u", source_sha256="s", cache_status="fresh")

    run_generation_multi(
        route_views=tuple(_pair_view(*spec) for spec in views),
        fare_dataset=fare_dataset,
        options=options,
        workbook_metadata=workbook_metadata,
    )

    assert calls == expected


def test_ambiguous_views_sharing_a_stop_do_not_fail_real_hof_build(
    temp_project_dir, temp_audio_dir, temp_asset_dir, workbook_metadata
):
    views = tuple(_pair_view("101", bound, "1", "S001") for bound in ("O", "I", "Z"))
    options = GenerationOptions(
        display_system="Hanover",
        families=frozenset({"hof"}),
        audio_root=temp_audio_dir,
        asset_root=temp_asset_dir,
        project_root=temp_project_dir,
    )
    fare_dataset = FareDataset(routes=(), source_url="u", source_sha256="s", cache_status="fresh")

    report = run_generation_multi(
        route_views=views,
        fare_dataset=fare_dataset,
        options=options,
        workbook_metadata=workbook_metadata,
    )

    hof_items = [item for item in report.items if item.family == "hof"]
    assert [item.status for item in hof_items] == ["partial"]
    assert not any("Duplicate" in warning for warning in hof_items[0].warnings)


def _two_route_views(sample_stops):
    return tuple(
        RouteView(
            selection=RouteSelection(route=route, bound="O", route_type="1"),
            stops=sample_stops[:1],
            sequences=(
                SequenceRecord(route=route, bound="O", route_type="1", sequence=1, stop_id="S001", record_kind="stop"),
            ),
            termini=(),
        )
        for route in ("101", "102")
    )


def _multi_hof_warnings(views, reviewed, dirs):
    temp_project_dir, temp_audio_dir, temp_asset_dir, workbook_metadata = dirs
    report = run_generation_multi(
        route_views=views,
        fare_dataset=FareDataset(routes=()),
        options=GenerationOptions(
            display_system="Hanover",
            families=frozenset({"hof"}),
            audio_root=temp_audio_dir,
            asset_root=temp_asset_dir,
            project_root=temp_project_dir,
            reviewed_hof_values=reviewed,
        ),
        workbook_metadata=workbook_metadata,
    )
    return [w for item in report.items if item.family == "hof" for w in item.warnings if "full_fare" in w]


def test_multi_route_reviewed_full_fare_applies_only_to_its_route_selection(
    temp_project_dir, temp_audio_dir, temp_asset_dir, sample_stops, workbook_metadata,
):
    dirs = (temp_project_dir, temp_audio_dir, temp_asset_dir, workbook_metadata)
    views = _two_route_views(sample_stops)

    unreviewed = _multi_hof_warnings(views, {}, dirs)
    assert len(unreviewed) == 2
    assert any("full_fare@101_1_O" in w and "route 101" in w for w in unreviewed)
    assert any("full_fare@102_1_O" in w and "route 102" in w for w in unreviewed)

    scoped = _multi_hof_warnings(views, {"full_fare@101_1_O": "9.5"}, dirs)
    assert len(scoped) == 1
    assert "route 102" in scoped[0]

    assert len(_multi_hof_warnings(views, {"full_fare": "9.5"}, dirs)) == 2


def test_single_and_multi_manifests_share_fare_summary(
    temp_project_dir, temp_audio_dir, temp_asset_dir, sample_route_view, sample_fare_dataset, workbook_metadata,
):
    def options(root):
        return GenerationOptions(
            display_system="Hanover",
            families=frozenset({"audio"}),
            audio_root=temp_audio_dir,
            asset_root=temp_asset_dir,
            project_root=root,
            reviewed_hof_values={},
        )

    single_root = temp_project_dir / "single"
    multi_root = temp_project_dir / "multi"
    single_root.mkdir()
    multi_root.mkdir()
    single = run_generation(sample_route_view, sample_fare_dataset, options(single_root), workbook_metadata)
    multi = run_generation_multi((sample_route_view,), sample_fare_dataset, options(multi_root), workbook_metadata)

    single_manifest = json.loads(single.manifest_path.read_text(encoding="utf-8"))
    route_info = json.loads(multi.manifest_path.read_text(encoding="utf-8"))["routes"][0]
    for key in ("full_fare", "resolved_section_fares", "unresolved_section_fares"):
        assert route_info[key] == single_manifest[key]


def test_fare_summary_resolves_section_marker_with_seq_998(sample_stops):
    from app.kmb_hof.generation import _fare_summary
    from app.kmb_hof.models import FareRecord

    view = RouteView(
        selection=RouteSelection(route="101", bound="O", route_type="1"),
        stops=sample_stops,
        sequences=(
            SequenceRecord(route="101", bound="O", route_type="1", sequence=1, stop_id="S001", record_kind="stop"),
            SequenceRecord(route="101", bound="O", route_type="1", sequence=998, stop_id="SECT1", record_kind="section"),
            SequenceRecord(route="101", bound="O", route_type="1", sequence=2, stop_id="S002", record_kind="stop"),
        ),
        termini=(TerminusRecord(code="T001", route="101", destination="Central"),),
    )
    dataset = FareDataset(
        routes=(
            RouteFareRecord(
                route_id="101-O", company_code="KMB", route_name_en="101", full_fare="10.0", route_seq=1,
                section_fares=(FareRecord("101-O", 1, 1, on_seq=1, off_seq=2, price="5.0"),),
            ),
        ),
        source_url="https://example.com/fares.json", source_sha256="abc", cache_status="fresh",
    )

    full_fare, resolved, unresolved = _fare_summary(view, dataset)
    assert full_fare == "10.0"
    assert len(resolved) == 1
    assert resolved[0]["on_seq"] == 1
    assert resolved[0]["off_seq"] == 2
    assert resolved[0]["price"] == "5.0"
    assert unresolved == []


def test_fare_summary_prefers_route_fare_list_as_primary(sample_stops):
    from app.kmb_hof.generation import _fare_summary
    from app.kmb_hof.models import RouteFareList, RouteFareListEntry

    view = RouteView(
        selection=RouteSelection(route="606", bound="小西灣藍灣半島", route_type="正常"),
        stops=sample_stops,
        sequences=(
            SequenceRecord(route="606", bound="小西灣藍灣半島", route_type="正常", sequence=1, stop_id="S001", record_kind="stop"),
            SequenceRecord(route="606", bound="小西灣藍灣半島", route_type="正常", sequence=998, stop_id="SECT1", record_kind="section"),
            SequenceRecord(route="606", bound="小西灣藍灣半島", route_type="正常", sequence=2, stop_id="S002", record_kind="stop"),
        ),
        termini=(TerminusRecord(code="606-ISR", route="606", destination="Island Resort"),),
    )
    # Gov dataset has wrong fare or empty
    gov_dataset = FareDataset(routes=(), source_url="https://gov.test/bus.json")

    # Crawler dataset has real boarding fares
    crawler_entry = RouteFareListEntry(
        route="606", bound="O", origin="Choi Wan", destination="Siu Sai Wan",
        operator="kmb", stop_ids=("K1", "K2"), fares=("12.9", "7.7"),
        origin_tc="彩雲", destination_tc="小西灣(藍灣半島)",
    )
    crawler_dataset = RouteFareList((crawler_entry,), "https://github.test/routeFareList.json")

    full_fare, resolved, unresolved = _fare_summary(view, gov_dataset, crawler_dataset)
    assert full_fare == "12.9"
    assert len(resolved) == 1
    assert resolved[0]["on_seq"] == 1
    assert resolved[0]["off_seq"] == 2
    assert resolved[0]["price"] == "7.7"
    assert unresolved == []


def test_fare_summary_resolves_section_fare_with_origin_seq0(sample_stops):
    from app.kmb_hof.generation import _fare_summary
    from app.kmb_hof.models import RouteFareList, RouteFareListEntry

    view = RouteView(
        selection=RouteSelection(route="101", bound="堅尼地城", route_type="正常"),
        stops=sample_stops,
        sequences=(
            SequenceRecord(route="101", bound="堅尼地城", route_type="正常", sequence=0, stop_id="KW16W", record_kind="announcement"),
            SequenceRecord(route="101", bound="堅尼地城", route_type="正常", sequence=1, stop_id="S001", record_kind="stop"),
            SequenceRecord(route="101", bound="堅尼地城", route_type="正常", sequence=998, stop_id="SECT1", record_kind="section"),
            SequenceRecord(route="101", bound="堅尼地城", route_type="正常", sequence=16, stop_id="WA07W05000", record_kind="stop"),
            SequenceRecord(route="101", bound="堅尼地城", route_type="正常", sequence=34, stop_id="S002", record_kind="stop"),
        ),
        termini=(TerminusRecord(code="101-KET", route="101", destination="Kennedy Town"),),
    )
    gov_dataset = FareDataset(routes=(), source_url="https://gov.test/bus.json")

    crawler_entry = RouteFareListEntry(
        route="101", bound="O", origin="Kwun Tong", destination="Kennedy Town",
        operator="kmb", stop_ids=("K0", "K1", "K2", "K3"), fares=("12.9", "12.2", "7.7"),
        origin_tc="觀塘", destination_tc="堅尼地城",
    )
    crawler_dataset = RouteFareList((crawler_entry,), "https://github.test/routeFareList.json")

    full_fare, resolved, unresolved = _fare_summary(view, gov_dataset, crawler_dataset)
    assert full_fare == "12.9"
    assert len(resolved) == 1
    assert resolved[0]["on_seq"] == 1
    assert resolved[0]["off_seq"] == 16
    assert resolved[0]["price"] == "7.7"
    assert unresolved == []


def _audio_options(project, audio, assets):
    return GenerationOptions(
        display_system="Hanover",
        families=frozenset({"audio"}),
        audio_root=audio,
        asset_root=assets,
        project_root=project,
        reviewed_hof_values={},
    )


def test_multi_route_report_identifies_each_route_outcome(
    temp_project_dir, temp_audio_dir, temp_asset_dir, sample_stops, sample_fare_dataset, workbook_metadata, monkeypatch
):
    from dataclasses import replace

    from app.kmb_hof import generation

    real_audio = generation._run_audio_family

    def audio_fails_on_102(route_view, *args, **kw):
        results = real_audio(route_view, *args, **kw)
        if route_view.selection.route != "102":
            return results
        return [replace(r, status="failed", output_paths=(), warnings=("route 102 audio failed",)) for r in results]

    monkeypatch.setattr(generation, "_run_audio_family", audio_fails_on_102)

    def view(route):
        return RouteView(
            selection=RouteSelection(route=route, bound="O", route_type="1"),
            stops=sample_stops[:1],
            sequences=(SequenceRecord(route=route, bound="O", route_type="1", sequence=1, stop_id="S001", record_kind="stop"),),
        )

    views = (view("101"), view("102"))
    report = run_generation_multi(
        route_views=views,
        fare_dataset=sample_fare_dataset,
        options=_audio_options(temp_project_dir, temp_audio_dir, temp_asset_dir),
        workbook_metadata=workbook_metadata,
    )

    assert report.selections == (views[0].selection, views[1].selection)
    assert {item.selection for item in report.items} == {views[0].selection, views[1].selection}
    failed = [i for i in report.items if i.status == "failed"]
    assert failed and all(i.selection == views[1].selection for i in failed)
    assert all(i.selection == views[0].selection for i in report.items if i.status != "failed")
    with pytest.raises(ValueError):
        report.selection

    manifest = json.loads(report.manifest_path.read_text(encoding="utf-8"))
    rows = manifest["output_items"]
    assert {r["route"] for r in rows if r["status"] == "failed"} == {"102"}
    assert {r["route"] for r in rows if r["status"] != "failed"} == {"101"}
    assert all((r["bound"], r["route_type"]) == ("O", "1") for r in rows)


def test_single_route_report_keeps_selection(
    temp_project_dir, temp_audio_dir, temp_asset_dir, sample_route_view, sample_fare_dataset, workbook_metadata
):
    report = run_generation_multi(
        route_views=(sample_route_view,),
        fare_dataset=sample_fare_dataset,
        options=_audio_options(temp_project_dir, temp_audio_dir, temp_asset_dir),
        workbook_metadata=workbook_metadata,
    )
    assert report.selection == sample_route_view.selection


def test_atten_and_note_reach_led_and_dpip8_display_families(tmp_path, monkeypatch):
    """ATTEN and NOTE control records reach led8, led6, and dpip_8word, while BLANK does not."""
    from app.kmb_hof import generation
    from app.kmb_hof.models import Dataset
    from app.kmb_hof.route_data import RouteDataService

    stops = (
        StopRecord("S001", name_tc="起點", name_en="Origin"),
        StopRecord("ATTEN10010", name_tc="請緊握扶手", name_en="PLEASE HOLD THE|HANDRAIL"),
        StopRecord("NOTE035000", name_tc="特別班次", name_en="SPECIAL DEPARTURE"),
        StopRecord("BLANK00001"),
    )
    sequences = (
        SequenceRecord("101", "O", "1", 1, "S001"),
        SequenceRecord("101", "O", "1", 999, "ATTEN10010"),
        SequenceRecord("101", "O", "1", 999, "NOTE035000"),
        SequenceRecord("101", "O", "1", 999, "BLANK00001"),
    )
    route_view = RouteDataService(Dataset(stops=stops, sequences=sequences)).select(
        RouteSelection("101", "O", "1")
    )

    calls_led8, calls_led6, calls_dpip8 = [], [], []

    def spy_led8(**kw):
        calls_led8.append(kw["output_stem"])
        return []

    def spy_led6(**kw):
        calls_led6.append(kw["output_stem"])
        return []

    def spy_dpip8(**kw):
        calls_dpip8.append(kw["stop_name"])
        return []

    monkeypatch.setattr(generation, "generate_led8_item", spy_led8)
    monkeypatch.setattr(generation, "generate_led6_item", spy_led6)
    monkeypatch.setattr(generation, "generate_dpip_8word_item", spy_dpip8)

    generation._run_led8_family(route_view, object(), object(), tmp_path)
    generation._run_led6_family(route_view, object(), object(), tmp_path)
    generation._run_dpip_8word_family(route_view, object(), object(), tmp_path, include_welcome=False)

    for calls, family in [(calls_led8, "led8"), (calls_led6, "led6"), (calls_dpip8, "dpip8")]:
        assert any("PLEASE HOLD THE HANDRAIL" in c for c in calls), f"ATTEN missing from {family}"
        assert any("SPECIAL DEPARTURE" in c for c in calls), f"NOTE missing from {family}"
        assert not any("BLANK" in c for c in calls), f"BLANK should not be in {family}"



def test_failed_publication_is_not_reported_as_current_output(
    temp_project_dir, temp_audio_dir, temp_asset_dir, sample_route_view, sample_fare_dataset, workbook_metadata, monkeypatch
):
    options = _audio_options(temp_project_dir, temp_audio_dir, temp_asset_dir)
    kwargs = dict(route_view=sample_route_view, fare_dataset=sample_fare_dataset, options=options, workbook_metadata=workbook_metadata)
    run_generation(**kwargs)
    previous = temp_project_dir / "GX7767Electronics" / "GX7767_GPSHoilun" / "Sound" / "Central Ferry Pier.wav"
    assert previous.exists()
    previous_bytes = previous.read_bytes()

    real_copy = shutil.copy2

    def failing_copy(src, dst, *args, **kw):
        if "Central Ferry Pier" in str(dst):
            raise OSError("disk full")
        return real_copy(src, dst, *args, **kw)

    monkeypatch.setattr(shutil, "copy2", failing_copy)
    report = run_generation(**kwargs)

    failed = [i for i in report.items if i.item_key.startswith("S001:")]
    assert failed and all(i.status == "failed" and i.output_paths == () for i in failed)
    assert any("disk full" in w for i in failed for w in i.warnings)
    manifest = json.loads(report.manifest_path.read_text(encoding="utf-8"))
    claimed = [p for i in manifest["output_items"] for p in i["output_paths"] + list(i["output_hashes"])]
    assert not any("Central Ferry Pier" in p for p in claimed)
    assert any("Admiralty Station" in p for p in claimed)
    assert previous.read_bytes() == previous_bytes
    assert list(previous.parent.glob("*.tmp")) == []


def test_missing_staged_output_is_not_reported_as_published(
    temp_project_dir, temp_audio_dir, temp_asset_dir, sample_route_view, sample_fare_dataset, workbook_metadata, monkeypatch
):
    from app.kmb_hof import generation

    real_audio = generation._run_audio_family

    def audio_then_lose_staged(*args, **kw):
        results = real_audio(*args, **kw)
        for item in results:
            if item.item_key.startswith("S001:"):
                for p in item.output_paths:
                    p.unlink()
        return results

    monkeypatch.setattr(generation, "_run_audio_family", audio_then_lose_staged)
    report = run_generation(
        route_view=sample_route_view,
        fare_dataset=sample_fare_dataset,
        options=_audio_options(temp_project_dir, temp_audio_dir, temp_asset_dir),
        workbook_metadata=workbook_metadata,
    )

    lost = [i for i in report.items if i.item_key.startswith("S001:")]
    assert lost and all(i.status == "failed" and i.output_paths == () for i in lost)
    for item in report.items:
        for p in item.output_paths:
            assert p.exists() and ".staging_" not in str(p)


def test_single_route_manifest_items_have_no_route_keys(
    temp_project_dir, temp_audio_dir, temp_asset_dir, sample_route_view, sample_fare_dataset, workbook_metadata
):
    report = run_generation(
        route_view=sample_route_view,
        fare_dataset=sample_fare_dataset,
        options=_audio_options(temp_project_dir, temp_audio_dir, temp_asset_dir),
        workbook_metadata=workbook_metadata,
    )
    rows = json.loads(report.manifest_path.read_text(encoding="utf-8"))["output_items"]
    assert rows and all(set(r) == {"family", "item_key", "status", "output_paths", "output_hashes", "warnings"} for r in rows)


def test_partial_copy_failure_downgrades_item_and_flags_inconsistent_set(
    temp_project_dir, temp_audio_dir, temp_asset_dir, sample_route_view, sample_fare_dataset, workbook_metadata, monkeypatch
):
    from app.kmb_hof import generation
    from app.kmb_hof.models import GenerationItemResult

    def fake_hof(route_view, fare_dataset, options, staging_dir, route_fare_list=None):
        out = staging_dir / "hof"
        out.mkdir(parents=True)
        paths = tuple(out / n for n in ("r_v1.hof", "r_v2.hof", "r.db"))
        for p in paths:
            p.write_bytes(b"x")
        return [GenerationItemResult("hof", "101", "complete", paths, ())]

    real_copy = shutil.copy2

    def failing_copy(src, dst, *args, **kw):
        if ".db." in Path(dst).name:
            raise OSError("db locked")
        return real_copy(src, dst, *args, **kw)

    monkeypatch.setattr(generation, "_run_hof_family", fake_hof)
    monkeypatch.setattr(shutil, "copy2", failing_copy)
    options = GenerationOptions(
        display_system="Hanover",
        families=frozenset({"hof"}),
        audio_root=temp_audio_dir,
        asset_root=temp_asset_dir,
        project_root=temp_project_dir,
        reviewed_hof_values={},
    )
    report = run_generation(
        route_view=sample_route_view, fare_dataset=sample_fare_dataset, options=options, workbook_metadata=workbook_metadata
    )

    (item,) = report.items
    assert item.status == "partial"
    assert [p.name for p in item.output_paths] == ["r_v1.hof", "r_v2.hof"]
    assert any("db locked" in w for w in item.warnings)
    assert any("inconsistent" in w for w in item.warnings)
    manifest = json.loads(report.manifest_path.read_text(encoding="utf-8"))
    assert [i["status"] for i in manifest["output_items"]] == ["partial"]


def test_run_generation_one_view_missing_direction_unresolved(
    temp_project_dir, temp_audio_dir, temp_asset_dir, workbook_metadata
):
    """Assert one-view run_generation() completes with missing-direction diagnostics."""
    stops = (
        StopRecord("S001", name_tc="第一", name_en="First", audio_tc="canton.mp3", audio_en="english.mp3", autoskip=True),
        StopRecord("S002", name_tc="第二", name_en="Second", audio_tc="canton.mp3", audio_en="english.mp3", autoskip=True),
        StopRecord("S003", name_tc="第三", name_en="Third", audio_tc="canton.mp3", audio_en="english.mp3", autoskip=True),
    )
    sequences = (
        SequenceRecord("202", "Y", "bus", 1, "S001", record_kind="stop"),
        SequenceRecord("202", "Y", "bus", 2, "S002", record_kind="stop"),
        SequenceRecord("202", "Y", "bus", 3, "S003", record_kind="stop"),
    )
    section_boundaries = (
        SectionBoundary("SECT1", 998, 2, "$5.0", "202"),
        SectionBoundary("SECT2", 999, 3, "$7.0", "202"),
    )
    route_view = RouteView(
        selection=RouteSelection("202", "Y", "bus"),
        stops=stops,
        sequences=sequences,
        section_boundaries=section_boundaries,
        termini=(TerminusRecord("202-Y", "202", "Third Terminal"),),
    )
    options = GenerationOptions(
        display_system="Hanover",
        families=frozenset({"hof"}),
        audio_root=temp_audio_dir,
        asset_root=temp_asset_dir,
        project_root=temp_project_dir,
        reviewed_hof_values={},
    )
    report = run_generation(
        route_view=route_view,
        fare_dataset=FareDataset(routes=()),
        options=options,
        workbook_metadata=workbook_metadata,
    )
    hof_items = [item for item in report.items if item.family == "hof"]
    assert len(hof_items) == 1
    assert any("opposite_direction" in str(w) for w in hof_items[0].warnings)


def _paired_fare_scenario(outbound_price):
    def stop(stop_id, name):
        return StopRecord(stop_id, name_tc=name, name_en=name, audio_tc="canton.mp3", audio_en="english.mp3", audio_pth="mandarin.mp3", autoskip=True)

    view_o = RouteView(
        selection=RouteSelection("101", "O", "1"),
        stops=(stop("S001", "Alpha"), stop("S002", "Bravo"), stop("S003", "Gamma")),
        sequences=tuple(SequenceRecord("101", "O", "1", n, f"S00{n}", record_kind="stop") for n in (1, 2, 3)),
        termini=(TerminusRecord("101-O", "101", "Gamma"),),
    )
    view_i = RouteView(
        selection=RouteSelection("101", "I", "1"),
        stops=(stop("S010", "Delta"), stop("S011", "Epsilon")),
        sequences=tuple(SequenceRecord("101", "I", "1", n, f"S01{n - 1}", record_kind="stop") for n in (1, 2)),
        termini=(TerminusRecord("101-I", "101", "Epsilon"),),
    )
    fares = FareDataset(
        routes=(
            RouteFareRecord(
                route_id="101-O", company_code="KMB", route_name_en="101", full_fare="12.0", route_seq=1,
                section_fares=(
                    FareRecord("101-O", 1, 1, 1, 3, outbound_price),
                    FareRecord("101-O", 1, 1, 2, 3, "5.4"),
                ),
            ),
        ),
        source_url="https://example.com/fares.json",
        source_sha256="abc123",
        cache_status="fresh",
    )
    return view_o, view_i, fares


def test_paired_route_end_to_end_directional_fares_ids_and_manifest(
    temp_project_dir, temp_audio_dir, temp_asset_dir, tmp_path, monkeypatch
):
    import hashlib
    from HOF import HOF_Hanover

    monkeypatch.chdir(tmp_path)
    view_o, view_i, fares = _paired_fare_scenario("8.2")
    options = GenerationOptions(
        display_system="Hanover",
        families=frozenset({"hof", "audio"}),
        audio_root=temp_audio_dir,
        asset_root=temp_asset_dir,
        project_root=temp_project_dir,
        reviewed_hof_values={},
    )
    metadata = {"source_id": "wb", "sha256": "def", "cache_status": "fresh"}

    def run(views, fare_dataset):
        return run_generation_multi(
            route_views=views, fare_dataset=fare_dataset, options=options, workbook_metadata=metadata
        )

    report = run((view_o, view_i), fares)
    hof_dir = temp_project_dir / "hof"

    db = HOF_Hanover()
    db.load_from_db(str(hof_dir / "project_hof.db"))
    for suffix in ("v1", "v2"):
        reloaded = HOF_Hanover()
        reloaded.load_from_hof(str(hof_dir / f"project_hof_{suffix}.hof"))
        assert {s.name for s in reloaded.stopreporter} == {s.name for s in db.stopreporter}
        assert [d.RTNO for d in reloaded.ddu] == ["101"]
        raw = {s.name: (s._raw_Outbound_sectionfare, s._raw_Inbound_sectionfare) for s in reloaded.stopreporter}
        assert raw["Alpha"] == (8.2, -1.0), suffix
        assert raw["_Alpha"] == (-1.0, -1.0), suffix
        assert raw["Bravo"] == (5.4, -1.0), suffix
        assert raw["_Bravo"] == (-1.0, -1.0), suffix
        assert raw["Gamma"] == (-1.0, -1.0), suffix

    ids = [s.busstopID for s in db.stopreporter]
    assert len(ids) == len(set(ids))
    info = db.infosystem[0]
    by_id = {s.busstopID: s.name for s in db.stopreporter}
    for lst in (info.busstop_list1_class, info.busstop_list2_class):
        assert len(lst._busstops) == len(lst.bustops_withid)
        assert [by_id[i] for i in lst.bustops_withid] == list(lst._busstops)

    sound = temp_project_dir / "GX7767Electronics" / "GX7767_GPSHoilun" / "Sound"
    stems = {p.stem for p in sound.iterdir()}
    assert stems == {f"{p}{n}" for p in ("", "_") for n in ("Alpha", "Bravo", "Gamma", "Delta", "Epsilon")}

