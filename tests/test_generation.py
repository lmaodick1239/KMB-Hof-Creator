"""Tests for generation orchestration and manifest publishing."""

import hashlib
import json
import os
import shutil
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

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


@pytest.mark.parametrize("multi", [False, True], ids=["single", "multi"])
def test_generation_passes_route_fare_list_to_hof_builder(
    temp_project_dir, temp_audio_dir, temp_asset_dir, sample_route_view,
    sample_fare_dataset, workbook_metadata, monkeypatch, multi,
):
    from app.kmb_hof import generation

    route_fare_list = RouteFareList(entries=(), source_url="test")
    received = []

    class Hof:
        def export_hof(self, path): Path(path).write_text("")
        def export_hof_v2(self, path): Path(path).write_text("")
        def save_to_db(self, path): Path(path).write_text("")

    hof_result = SimpleNamespace(hof=Hof(), unresolved=(), warnings=())
    monkeypatch.setattr(generation, "build_hof_from_route", lambda **kwargs: (
        received.append(kwargs.get("route_fare_list")) or hof_result
    ))
    options = GenerationOptions(
        display_system="Hanover", families=frozenset({"hof"}),
        audio_root=temp_audio_dir, asset_root=temp_asset_dir, project_root=temp_project_dir,
    )
    runner = generation.run_generation_multi if multi else generation.run_generation
    runner(
        (sample_route_view,) if multi else sample_route_view,
        sample_fare_dataset, options, workbook_metadata, route_fare_list=route_fare_list,
    )
    assert received == [route_fare_list]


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
    assert [c["chi_text"] for c in calls] == ["Zhonghuan Matou"] * 3
    # The longer name_pth has no paging marker; stems follow that preferred name.
    assert [c["output_stem"] for c in calls[1:]] == ["_Central Ferry Pier", "Central Ferry Pier"]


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

    options = _audio_options(temp_project_dir, temp_audio_dir, temp_asset_dir)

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
    assert (sound_dir / "_Central Ferry Pier.wav").exists()
    assert (sound_dir / "_Admiralty Station.wav").exists()

    # Check manifest records partial status
    with open(report.manifest_path, encoding="utf-8") as f:
        manifest = json.load(f)

    audio_items = [item for item in manifest["output_items"] if item["family"] == "audio"]
    assert all(item["status"] == "partial" for item in audio_items)


@pytest.mark.parametrize("multi", [False, True], ids=["single", "multi"])
def test_audio_publication_manifest_metadata_and_cleanup(
    temp_project_dir, temp_audio_dir, temp_asset_dir, sample_route_view,
    sample_fare_dataset, workbook_metadata, multi,
):
    options = GenerationOptions(
        display_system="Hanover", families=frozenset({"audio"}),
        audio_root=temp_audio_dir, asset_root=temp_asset_dir, project_root=temp_project_dir,
        reviewed_hof_values={"test_key": "test_value"},
    )
    runner = run_generation_multi if multi else run_generation
    report = runner(
        (sample_route_view,) if multi else sample_route_view,
        sample_fare_dataset, options, workbook_metadata,
    )
    assert report.run_id
    assert report.selection == sample_route_view.selection
    assert [item.family for item in report.items] == ["audio", "audio"]
    manifest = json.loads(report.manifest_path.read_text(encoding="utf-8"))
    expected = {
        "run_id": report.run_id,
        "workbook_id": "test_workbook", "workbook_sha256": "def456", "workbook_cache_status": "fresh",
        "fare_source_url": "https://example.com/fares.json", "fare_source_sha256": "abc123", "fare_cache_status": "fresh",
        "enabled_families": ["audio"], "display_system": "Hanover",
        "audio_root": str(temp_audio_dir), "asset_root": str(temp_asset_dir), "project_root": str(temp_project_dir),
        "reviewed_hof_values": {"test_key": "test_value"},
    }
    assert {key: manifest[key] for key in expected} == expected
    assert isinstance(manifest["input_asset_hashes"], dict)
    assert isinstance(manifest["warnings"], list)
    route_info = manifest["routes"][0] if multi else manifest
    assert (route_info["route"], route_info["bound"], route_info["route_type"]) == ("101", "O", "1")
    assert route_info["full_fare"] == "4.90"
    assert route_info["resolved_section_fares"] == route_info["unresolved_section_fares"] == []
    rows = manifest["output_items"]
    assert len(rows) == 2
    keys = [(row["family"], row["item_key"]) for row in rows]
    assert keys == sorted(keys)
    if not multi:
        assert all(set(row) == {"family", "item_key", "status", "output_paths", "output_hashes", "warnings"} for row in rows)
    sound = temp_project_dir / "GX7767Electronics" / "GX7767_GPSHoilun" / "Sound"
    paths = [path for item in report.items for path in item.output_paths]
    assert set(paths) == {sound / "_Central Ferry Pier.wav", sound / "_Admiralty Station.wav"}
    for path in paths:
        assert path.exists() and path.is_relative_to(temp_project_dir)
        assert ".staging_" not in str(path)
    for row in rows:
        assert set(row["output_hashes"]) == set(row["output_paths"])
        for rel, digest in row["output_hashes"].items():
            assert hashlib.sha256((temp_project_dir / rel).read_bytes()).hexdigest() == digest
    assert not list(temp_project_dir.glob(".staging_*"))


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
    assert len(audio_items) == 2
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

    options = _audio_options(temp_project_dir, temp_audio_dir, temp_asset_dir)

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


@pytest.mark.parametrize("case", ["exact", "no-match", "conflict", "missing-route"])
def test_section_fare_resolution_in_manifest(
    temp_project_dir, temp_audio_dir, temp_asset_dir, sample_stops,
    sample_fare_dataset, workbook_metadata, case,
):
    route, bound = ("999", "I") if case == "missing-route" else ("101", "O")
    view = RouteView(
        selection=RouteSelection(route, bound, "1"), stops=sample_stops,
        sequences=tuple(
            SequenceRecord(route, bound, "1", seq, stop_id, record_kind=kind)
            for seq, stop_id, kind in ((1, "S001", "stop"), (50, "SECT_A", "section"), (100, "S002", "stop"))
        ),
    )
    records = (FareRecord("101-O", 1, 1, 1, 100, "2.50", "2024-01-01"),) if case in ("exact", "conflict") else ()
    if case == "conflict":
        records += (FareRecord("101-O", 1, 2, 1, 100, "3.00", "2024-01-01"),)
    dataset = replace(sample_fare_dataset, routes=(replace(sample_fare_dataset.routes[0], section_fares=records),))
    report = run_generation(
        view, dataset, _audio_options(temp_project_dir, temp_audio_dir, temp_asset_dir), workbook_metadata,
    )
    manifest = json.loads(report.manifest_path.read_text(encoding="utf-8"))
    identity = {"route_id": f"{route}-{bound}", "section_seq": 50, "on_seq": 1, "off_seq": 100}
    if case != "missing-route":
        identity["route_seq"] = 1
    if case == "exact":
        assert manifest["resolved_section_fares"] == [dict(identity, day_code=1, price="2.50", last_update_date="2024-01-01")]
        assert manifest["unresolved_section_fares"] == []
    else:
        assert manifest["resolved_section_fares"] == []
        (unresolved,) = manifest["unresolved_section_fares"]
        assert {key: unresolved[key] for key in identity} == identity
        reason = {
            "no-match": "No matching fare record found",
            "conflict": "Conflicting fares: 2 records",
            "missing-route": "Route 999-I not found in FareDataset",
        }[case]
        assert reason in unresolved["reason"]
        if case == "conflict":
            assert len(unresolved["conflicting_fares"]) == 2


def test_multi_route_manifest_fares_and_published_output_layout(
    temp_project_dir, temp_audio_dir, temp_asset_dir, sample_stops, workbook_metadata,
):
    views = (
        RouteView(
            selection=RouteSelection("101", "O", "1"), stops=sample_stops[:1],
            sequences=(
                SequenceRecord("101", "O", "1", 1, "S001", record_kind="stop"),
                SequenceRecord("101", "O", "1", 50, "SECT_A", record_kind="section"),
                SequenceRecord("101", "O", "1", 100, "S002", record_kind="stop"),
            ),
        ),
        RouteView(
            selection=RouteSelection("102", "I", "1"), stops=sample_stops[1:],
            sequences=(SequenceRecord("102", "I", "1", 1, "S002", record_kind="stop"),),
        ),
    )
    fares = FareDataset(routes=(
        RouteFareRecord(
            "101-O", "KMB", "101", "4.90", route_seq=1,
            section_fares=(FareRecord("101-O", 1, 1, 1, 100, "2.50", "2024-01-01"),),
        ),
        RouteFareRecord("102-I", "KMB", "102", "5.50", route_seq=1),
    ))
    options = GenerationOptions(
        display_system="Hanover", families=frozenset({"audio", "hof", "dpip_long_color"}),
        audio_root=temp_audio_dir, asset_root=temp_asset_dir, project_root=temp_project_dir,
    )
    report = run_generation_multi(views, fares, options, workbook_metadata)
    manifest = json.loads(report.manifest_path.read_text(encoding="utf-8"))
    assert [(row["route"], row["bound"], row["full_fare"]) for row in manifest["routes"]] == [
        ("101", "O", "4.90"), ("102", "I", "5.50"),
    ]
    assert manifest["routes"][0]["resolved_section_fares"] == [{
        "route_id": "101-O", "route_seq": 1, "section_seq": 50, "on_seq": 1, "off_seq": 100,
        "day_code": 1, "price": "2.50", "last_update_date": "2024-01-01",
    }]
    assert manifest["routes"][1]["resolved_section_fares"] == []
    assert [(item.family, item.item_key) for item in report.items if item.family == "hof"] == [("hof", "project")]
    assert [item.item_key for item in report.items if item.family == "dpip_long_color"] == ["101", "102"]
    keys = [(row["family"], row["item_key"]) for row in manifest["output_items"]]
    assert keys == sorted(keys)
    paths = [path for item in report.items for path in item.output_paths]
    hof = temp_project_dir / "hof"
    assert {hof / name for name in ("project_hof_v1.hof", "project_hof_v2.hof", "project_hof.db")} <= set(paths)
    sound = temp_project_dir / "GX7767Electronics" / "GX7767_GPSHoilun" / "Sound"
    assert {path.name for path in sound.iterdir()} == {"_Central Ferry Pier.wav", "_Admiralty Station.wav"}
    assert all(path.exists() and path.is_relative_to(temp_project_dir) and ".staging_" not in str(path) for path in paths)
    assert not list(temp_project_dir.glob(".staging_*"))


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
    from app.kmb_hof import generation

    real_audio = generation.assemble_audio

    def audio_fails_on_102(**kwargs):
        if kwargs["cantonese_file"] == "route102.mp3":
            raise RuntimeError("route 102 audio failed")
        return real_audio(**kwargs)

    monkeypatch.setattr(generation, "assemble_audio", audio_fails_on_102)

    def view(route):
        return RouteView(
            selection=RouteSelection(route=route, bound="O", route_type="1"),
            stops=(replace(sample_stops[0], name_en="Route 102", audio_tc="route102.mp3"),) if route == "102" else sample_stops[:1],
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

    audio_calls = []

    def fake_audio(**kw):
        audio_calls.append(kw["target_path"].stem)
        return SimpleNamespace(status="complete", output_path=kw["target_path"], warnings=())

    monkeypatch.setattr(generation, "assemble_audio", fake_audio)
    generation._run_audio_family(route_view, tmp_path, tmp_path)
    assert any("BLANK00001" in stem for stem in audio_calls)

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
        assert any("Origin" in c for c in calls), family
        assert any("PLEASE HOLD THE HANDRAIL" in c for c in calls), f"ATTEN missing from {family}"
        assert any("SPECIAL DEPARTURE" in c for c in calls), f"NOTE missing from {family}"
        assert not any("BLANK" in c for c in calls), f"BLANK should not be in {family}"


def test_failed_publication_is_not_reported_as_current_output(
    temp_project_dir, temp_audio_dir, temp_asset_dir, sample_route_view, sample_fare_dataset, workbook_metadata, monkeypatch
):
    options = _audio_options(temp_project_dir, temp_audio_dir, temp_asset_dir)
    kwargs = dict(route_view=sample_route_view, fare_dataset=sample_fare_dataset, options=options, workbook_metadata=workbook_metadata)
    run_generation(**kwargs)
    previous = temp_project_dir / "GX7767Electronics" / "GX7767_GPSHoilun" / "Sound" / "_Central Ferry Pier.wav"
    assert previous.exists()
    previous_bytes = previous.read_bytes()

    real_replace = os.replace

    def failing_replace(src, dst, *args, **kw):
        if "Central Ferry Pier" in str(dst):
            raise OSError("disk full")
        return real_replace(src, dst, *args, **kw)

    monkeypatch.setattr(os, "replace", failing_replace)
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

    real_audio = generation.assemble_audio

    def audio_then_lose_staged(**kwargs):
        result = real_audio(**kwargs)
        if "Central Ferry Pier" in result.output_path.name:
            result.output_path.unlink()
        return result

    monkeypatch.setattr(generation, "assemble_audio", audio_then_lose_staged)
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


def test_partial_publication_failure_downgrades_item_and_flags_inconsistent_set(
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

    real_replace = os.replace

    def failing_replace(src, dst, *args, **kw):
        if Path(dst).suffix == ".db":
            raise OSError("db locked")
        return real_replace(src, dst, *args, **kw)

    monkeypatch.setattr(generation, "_run_hof_family", fake_hof)
    monkeypatch.setattr(os, "replace", failing_replace)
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
