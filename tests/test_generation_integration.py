"""End-to-end generation, asset publication, and manifest persistence.

Validates multi-route generation with asymmetric paired views and one-view behavior.
"""

from pathlib import Path

import pytest

from app.kmb_hof.generation import run_generation, run_generation_multi
from app.kmb_hof.hof_builder import build_hof_from_route
from app.kmb_hof.models import (
    FareDataset,
    FareRecord,
    GenerationOptions,
    RouteFareRecord,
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

    return asset_dir


@pytest.mark.parametrize("priced", [False, True], ids=["unpriced-sections", "full-fare-only"])
def test_run_generation_multi_asymmetric_paired_and_independent_views(
    temp_project_dir, temp_audio_dir, temp_asset_dir, priced,
):
    from HOF import HOF_Hanover

    views = []
    for route, bound, route_type, names, section_prices in (
        ("101", "O", "1", ("Origin", "Midpoint", "Terminal"), ("5.0",)),
        ("101", "I", "1", ("Return Alpha", "Return Beta", "Return Gamma", "Return Delta", "Return Epsilon"), ("4.0", "6.0", "8.0")),
        ("202", "Y", "bus", ("Independent",), ("7.0",)),
    ):
        stops = tuple(
            StopRecord(f"{route}{bound}{n}", name_en=name, audio_tc="canton.mp3", audio_en="english.mp3", audio_pth="mandarin.mp3", autoskip=True)
            for n, name in enumerate(names, 1)
        )
        views.append(RouteView(
            selection=RouteSelection(route, bound, route_type), stops=stops,
            sequences=tuple(SequenceRecord(route, bound, route_type, n, stop.stop_id, record_kind="stop") for n, stop in enumerate(stops, 1)),
            section_boundaries=tuple(SectionBoundary(f"SECT{route}{bound}{n}", 997 + n, n + 1, f"${price}", route) for n, price in enumerate(section_prices, 1)),
            termini=(TerminusRecord(f"{route}-{bound}", route, names[-1]),),
        ))
    fares = FareDataset(
        routes=tuple(RouteFareRecord(f"101-{bound}", "KMB", "101", "10.0", route_seq=1) for bound in ("O", "I")) if priced else (),
        source_url="https://example.com/fares.json", source_sha256="abc123", cache_status="fresh",
    )
    report = run_generation_multi(
        route_views=tuple(views), fare_dataset=fares,
        options=GenerationOptions(
            display_system="Hanover", families=frozenset({"hof"}),
            audio_root=temp_audio_dir, asset_root=temp_asset_dir, project_root=temp_project_dir,
        ),
        workbook_metadata={"source_id": "test", "sha256": "def", "cache_status": "fresh"},
    )
    (item,) = report.items
    assert (item.family, item.item_key) == ("hof", "project")
    assert item.status in ("complete", "partial"), item.warnings
    hof = HOF_Hanover()
    hof.load_from_db(str(temp_project_dir / "hof" / "project_hof.db"))
    assert len(hof.infosystem) == 2
    assert len(hof.ddu) == 2
    by_name = {stop.name: stop.busstopID for stop in hof.stopreporter}
    paired, independent = hof.infosystem
    for stop_list, names in (
        (paired.busstop_list1_class, ("Origin", "Midpoint", "Terminal")),
        (paired.busstop_list2_class, ("Return Alpha", "Return Beta", "Return Gamma", "Return Delta", "Return Epsilon")),
        (independent.busstop_list1_class, ("Independent",)),
    ):
        regular = [name for name in stop_list._busstops if not name.startswith(("~", "#")) and "PleaseHoldTheHandrail" not in name]
        assert regular == [variant for name in names for variant in (f"_{name}", name)]
        assert list(stop_list.bustops_withid) == [by_name[name] for name in stop_list._busstops]
    assert not any(independent.busstop_list2_class._busstops)
    ddu = {record.RTNO: record for record in hof.ddu}
    assert (ddu["101"].Outbound_dir, ddu["101"].Inbound_dir) == ("Terminal", "Return Epsilon")
    assert (ddu["101"].sectiontimes_Y, ddu["101"].sectiontimes_Z) == (1, 1 if priced else 3)
    assert (ddu["202"].Outbound_dir, ddu["202"].Inbound_dir) == ("Independent", "(unresolved)")
    assert (ddu["202"].sectiontimes_Y, ddu["202"].sectiontimes_Z) == (1, -1)


def test_run_generation_one_view_missing_direction_unresolved(
    temp_project_dir, temp_audio_dir, temp_asset_dir,
):
    from HOF import HOF_Hanover

    view = RouteView(
        selection=RouteSelection("202", "Y", "bus"),
        stops=tuple(
            StopRecord(f"S00{n}", name_en=name, audio_tc="canton.mp3", audio_en="english.mp3", audio_pth="mandarin.mp3", autoskip=True)
            for n, name in enumerate(("First", "Second", "Third"), 1)
        ),
        sequences=tuple(SequenceRecord("202", "Y", "bus", n, f"S00{n}", record_kind="stop") for n in (1, 2, 3)),
        section_boundaries=(SectionBoundary("SECT1", 998, 2, "$5.0", "202"), SectionBoundary("SECT2", 999, 3, "$7.0", "202")),
        termini=(TerminusRecord("202-Y", "202", "Third Terminal"), TerminusRecord("202-Z", "202", "First Terminal")),
    )
    report = run_generation(
        route_view=view,
        fare_dataset=FareDataset(routes=(RouteFareRecord("202-Y", "KMB", "202", "8.0", route_seq=1),)),
        options=GenerationOptions(
            display_system="Hanover", families=frozenset({"hof"}),
            audio_root=temp_audio_dir, asset_root=temp_asset_dir, project_root=temp_project_dir,
        ),
        workbook_metadata={"source_id": "test", "sha256": "def", "cache_status": "fresh"},
    )
    (item,) = report.items
    assert item.family == "hof" and item.status in ("complete", "partial")
    assert any("opposite_direction" in warning for warning in item.warnings)
    hof = HOF_Hanover()
    hof.load_from_db(str(temp_project_dir / "hof" / "202_Y_bus_hof.db"))
    (info,) = hof.infosystem
    regular = [name for name in info.busstop_list1_class._busstops if not name.startswith(("~", "#")) and "PleaseHoldTheHandrail" not in name]
    assert regular == ["_First", "First", "_Second", "Second", "_Third", "Third"]
    assert not any(info.busstop_list2_class._busstops)
    (ddu,) = hof.ddu
    assert (ddu.Outbound_dir, ddu.Inbound_dir) == ("Third", "(unresolved)")
    assert (ddu.sectiontimes_Y, ddu.sectiontimes_Z) == (1, -1)


@pytest.mark.parametrize("autoskip", [False, True], ids=["default-unmarked", "autoskip"])
def test_run_generation_multi_assets_are_unique_with_seed_and_end_pages(
    temp_project_dir, temp_audio_dir, temp_asset_dir, monkeypatch, autoskip
):
    from types import SimpleNamespace

    from PIL import Image

    from app.kmb_hof import generation
    from app.kmb_hof.textures.common import check_template_assets
    from app.kmb_hof.textures.dpip_basic import dpip_8word_pages
    from app.kmb_hof.textures.led import led_pages

    fixtures = Path(__file__).parent / "fixtures" / "test_assets"
    templates = check_template_assets(fixtures)
    monkeypatch.setattr(generation, "check_font_assets", lambda _: SimpleNamespace())
    monkeypatch.setattr(generation, "check_template_assets", lambda _: templates)

    def write(path, size=(2598, 1088)):
        path.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", size, "white").save(path)
        return path

    def item(path):
        return generation.DPIPItemResult(output_path=write(path), status="complete")

    def pages(base, count):
        return [base if n == 1 else base.with_name(f"{base.stem}_{n}{base.suffix}") for n in range(1, count + 1)]

    monkeypatch.setattr(
        generation, "generate_dpip_8word_item",
        lambda **kw: [item(p) for p in pages(kw["target_path"], len(dpip_8word_pages(kw["stop_name"], kw["chi_text"])))],
    )
    monkeypatch.setattr(
        generation, "generate_dpip_3stop_item",
        lambda **kw: item(kw["target_dir"] / f"{kw['page_index']:02d}.png"),
    )
    monkeypatch.setattr(generation, "generate_dpip_5stop_item", lambda **kw: item(kw["target_path"]))
    monkeypatch.setattr(
        generation, "generate_dpip_long_route",
        lambda **kw: generation.DPIPLongItemResult(output_path=write(kw["target_path"]), status="complete"),
    )
    for name in ("color", "dot", "stop_list"):
        monkeypatch.setattr(
            generation, f"generate_dpip_long_{name}",
            lambda output_dir, output_stem, **kw: [
                generation.DPIPLongItemResult(output_path=write(output_dir / f"{output_stem}.png"), status="complete")
            ],
        )
    def fake_audio(**kw):
        kw["target_path"].parent.mkdir(parents=True, exist_ok=True)
        kw["target_path"].write_bytes(b"wav")
        return SimpleNamespace(status="complete", output_path=kw["target_path"], warnings=())

    monkeypatch.setattr(generation, "assemble_audio", fake_audio)
    for name in ("led8", "led6"):
        monkeypatch.setattr(
            generation, f"generate_{name}_item",
            lambda target_path, stop_name, chi_text, name=name, **kw: [
                SimpleNamespace(output_path=write(p, (8, 8)), status="complete", warnings=())
                for p, text in zip(pages(target_path, 3), led_pages(stop_name, chi_text, name == "led6"))
                if text.strip() or p == target_path
            ],
        )

    def view():
        return RouteView(
            selection=RouteSelection("101", "O", "1"),
            stops=(
                StopRecord("S001", name_tc="甲>乙", name_en="Origin|Gate", audio_tc="canton.mp3", audio_en="english.mp3", audio_pth="mandarin.mp3", autoskip=autoskip),
                StopRecord("S002", name_tc="終", name_en="Tai Po Centre", audio_tc="canton.mp3", audio_en="english.mp3", audio_pth="mandarin.mp3", autoskip=autoskip),
            ),
            sequences=(
                SequenceRecord("101", "O", "1", 0, "S001101W", record_kind="announcement"),
                SequenceRecord("101", "O", "1", 1, "S001", record_kind="stop"),
                SequenceRecord("101", "O", "1", 2, "S002", record_kind="stop"),
                SequenceRecord("101", "O", "1", 3, "S002101G", record_kind="announcement"),
            ),
            termini=(),
        )

    trip_key = "101_TPC"
    options = GenerationOptions(
        display_system="Hanover",
        families=frozenset({
            "audio", "led8", "led6", "dpip_8word", "dpip_3stop", "dpip_5stop",
            "dpip_long_route", "dpip_long_color", "dpip_long_dot", "dpip_long_stop_list",
        }),
        audio_root=temp_audio_dir,
        asset_root=temp_asset_dir,
        project_root=temp_project_dir,
        reviewed_hof_values={},
    )
    fare_dataset = FareDataset(routes=(), source_url="https://example.com", source_sha256="abc", cache_status="fresh")
    report = run_generation_multi(
        route_views=(view(),),
        fare_dataset=fare_dataset,
        options=options,
        workbook_metadata={"source_id": "test", "sha256": "def", "cache_status": "fresh"},
    )

    paths = [p for item_ in report.items for p in item_.output_paths]
    assert len(paths) == len(set(paths))
    assert all(p.exists() for p in paths)
    assert not any(item_.status == "failed" for item_ in report.items), [
        (i.family, i.warnings) for i in report.items if i.status == "failed"
    ]

    dpip = temp_project_dir / "GX7767Electronics" / "GX7767_GPSHoilun" / "DPIP_data_Microsoft_JhengHei"
    names3 = sorted(p.name for p in (dpip / "3_stop_mon" / trip_key).iterdir())
    assert names3 == ["00.png", "01.png", "02.png", "03.png", "04.png", "05.png"]
    names5 = sorted(p.name for p in (dpip / "LONG_5_stop" / trip_key).iterdir())
    assert names5 == ["00.png", "02.png", "03.png", "04.png", "05.png", "06.png", "07.png"]
    for family in ("LONG_route", "LONG_base_color", "LONG_dot", "LONG_stop_list"):
        assert (dpip / family / f"{trip_key}.png").exists()
    sound = temp_project_dir / "GX7767Electronics" / "GX7767_GPSHoilun" / "Sound"
    stems = {p.stem for p in sound.iterdir()} if sound.exists() else set()
    # Audio is exported only for autoskip identities, preserving the page code.
    assert stems == ({"_!Origin Gate", "_Tai Po Centre"} if autoskip else set())
    hof_names = {s.name for s in build_hof_from_route(view()).hof.stopreporter}
    assert stems <= hof_names


def test_run_generation_multi_reports_shared_trip_key(
    temp_project_dir, temp_audio_dir, temp_asset_dir, monkeypatch
):
    from types import SimpleNamespace

    from app.kmb_hof import generation

    monkeypatch.setattr(generation, "check_font_assets", lambda _: SimpleNamespace())
    monkeypatch.setattr(generation, "check_template_assets", lambda _: SimpleNamespace())
    monkeypatch.setattr(
        generation, "generate_dpip_long_route",
        lambda **kw: generation.DPIPLongItemResult(output_path=kw["target_path"], status="complete"),
    )

    def view(route_type):
        return RouteView(
            selection=RouteSelection("101", "O", route_type),
            stops=(StopRecord("S001", name_en="A"),),
            sequences=(SequenceRecord("101", "O", route_type, 1, "S001", record_kind="stop"),),
            termini=(TerminusRecord("101-O", "101", "A"),),
        )

    options = GenerationOptions(
        display_system="Hanover",
        families=frozenset({"dpip_long_route"}),
        audio_root=temp_audio_dir,
        asset_root=temp_asset_dir,
        project_root=temp_project_dir,
        reviewed_hof_values={},
    )
    report = run_generation_multi(
        route_views=(view("1"), view("2")),
        fare_dataset=FareDataset(routes=(), source_url="https://example.com", source_sha256="abc", cache_status="fresh"),
        options=options,
        workbook_metadata={"source_id": "test", "sha256": "def", "cache_status": "fresh"},
    )
    conflicts = [i for i in report.items if i.family == "dpip_trip_key"]
    assert [(i.status, i.item_key) for i in conflicts] == [("failed", "101_O_2")]
    assert [i.item_key for i in report.items if i.family == "dpip_long_route"] == ["101"]


def _paired_fare_scenario(outbound_price):
    """Paired 101: outbound has priced sections, inbound has no fare records."""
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
            RouteFareRecord(route_id="101-X", company_code="KMB", route_name_en="X", full_fare="3.0", route_seq=1),
        ),
        source_url="https://example.com/fares.json",
        source_sha256="abc123",
        cache_status="fresh",
    )
    return view_o, view_i, fares


def test_paired_route_end_to_end_directional_fares_ids_and_manifest(
    temp_project_dir, temp_audio_dir, temp_asset_dir, tmp_path, monkeypatch
):
    """Reload directional fares and IDs, then verify published assets across a fare change.

    Covers DB/v1/v2 unknown-fare sentinels, Sound stems resolving to HOF names,
    and manifest output membership, hashes, and route attribution.
    """
    import hashlib
    import json

    from HOF import HOF_Hanover

    monkeypatch.chdir(tmp_path)  # HOF.load_from_hof writes *_log.txt into the cwd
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

    # Serialization/reload: DB, v1 and v2 all load with the same records.
    db = HOF_Hanover()
    db.load_from_db(str(hof_dir / "project_hof.db"))
    # Stop names are 5+ characters on purpose: the v1 loader (HOF.py:1304) drops
    # records with short names and non-numeric time tokens, which is out of scope here.
    for suffix in ("v1", "v2"):
        reloaded = HOF_Hanover()
        reloaded.load_from_hof(str(hof_dir / f"project_hof_{suffix}.hof"))
        assert {s.name for s in reloaded.stopreporter} == {s.name for s in db.stopreporter}
        assert [d.RTNO for d in reloaded.ddu] == ["101"]
        # The DB keeps only the display string for unknown fares, so the exact
        # (outbound, inbound) values, including the -1.0 sentinel, are checked on the text formats.
        raw = {s.name: (s._raw_Outbound_sectionfare, s._raw_Inbound_sectionfare) for s in reloaded.stopreporter}
        assert raw["Alpha"] == (8.2, -1.0), suffix
        assert raw["_Alpha"] == (-1.0, -1.0), suffix
        assert raw["Bravo"] == (5.4, -1.0), suffix
        assert raw["_Bravo"] == (-1.0, -1.0), suffix
        assert raw["Gamma"] == (-1.0, -1.0), suffix
        for name in ("Delta", "_Delta", "Epsilon", "_Epsilon"):
            assert raw[name] == (-1.0, -1.0), (suffix, name)
        # DDU price loaders clamp -1.0 to 0.0 (fallback 0.0), so only the known price is compared here.
        assert reloaded.ddu[0].Outbound_price == 12.0, suffix

    # IDs: unique, parallel to names, and resolvable per direction.
    ids = [s.busstopID for s in db.stopreporter]
    assert len(ids) == len(set(ids))
    (info,) = db.infosystem
    by_id = {s.busstopID: s.name for s in db.stopreporter}
    for lst in (info.busstop_list1_class, info.busstop_list2_class):
        assert [by_id[i] for i in lst.bustops_withid] == list(lst._busstops)
    for stop_list, expected in (
        (info.busstop_list1_class, ["_Alpha", "Alpha", "_Bravo", "Bravo", "_Gamma", "Gamma"]),
        (info.busstop_list2_class, ["_Delta", "Delta", "_Epsilon", "Epsilon"]),
    ):
        assert [name for name in stop_list._busstops if not name.startswith(("~", "#")) and "PleaseHoldTheHandrail" not in name] == expected

    # Fares: outbound priced from its own direction; inbound never borrows or reverses it.
    stops = {s.name: s for s in db.stopreporter}
    assert stops["Alpha"].Outbound_sectionfare == 8.2
    assert stops["Bravo"].Outbound_sectionfare == 5.4
    for name in ("Delta", "_Delta", "Epsilon"):
        assert not isinstance(stops[name].Inbound_sectionfare, float), name
        assert not isinstance(stops[name].Outbound_sectionfare, float), name
    assert not isinstance(stops["Alpha"].Inbound_sectionfare, float)
    ddu = db.ddu[0]
    assert (ddu.Outbound_price, ddu.Inbound_price) == (12.0, -1.0)
    assert (ddu.Outbound_dir, ddu.Inbound_dir) == ("Gamma", "Epsilon")
    assert (ddu.sectiontimes_Y, ddu.sectiontimes_Z) == (3, 0)
    hof_item = next(i for i in report.items if i.family == "hof")
    assert hof_item.status == "partial"
    assert any("full_fare" in w for w in hof_item.warnings)

    # Assets: every generated Sound stem is a HOF record name.
    sound = temp_project_dir / "GX7767Electronics" / "GX7767_GPSHoilun" / "Sound"
    stems = {p.stem for p in sound.iterdir()}
    assert stems == {f"_{n}" for n in ("Alpha", "Bravo", "Gamma", "Delta", "Epsilon")}
    assert stems <= set(stops)

    # Manifest: hashes match published bytes; asset rows carry their view's route/bound/type.
    manifest_path = temp_project_dir / "manifest.json"

    def rows():
        return json.loads(manifest_path.read_text(encoding="utf-8"))["output_items"]

    def hashes():
        return {rel: h for row in rows() for rel, h in row["output_hashes"].items()}

    first = hashes()
    sound_rel = {f"GX7767Electronics/GX7767_GPSHoilun/Sound/{p.name}" for p in sound.iterdir()}
    assert set(first) == sound_rel | {f"hof/project_hof{s}" for s in ("_v1.hof", "_v2.hof", ".db")}
    for rel, digest in first.items():
        assert hashlib.sha256((temp_project_dir / rel).read_bytes()).hexdigest() == digest
    audio_rows = [r for r in rows() if r["family"] == "audio"]
    assert {(r["item_key"].split(":")[1].lstrip("_"), r["bound"]) for r in audio_rows} == (
        {(n, "O") for n in ("Alpha", "Bravo", "Gamma")} | {(n, "I") for n in ("Delta", "Epsilon")}
    )
    assert {(r["route"], r["route_type"]) for r in audio_rows} == {("101", "1")}

    # Re-run with a changed fare: published files and manifest hashes both refresh.
    _, _, changed = _paired_fare_scenario("9.9")
    run((view_o, view_i), changed)
    second = hashes()
    for suffix in ("_v1.hof", "_v2.hof", ".db"):
        assert second[f"hof/project_hof{suffix}"] != first[f"hof/project_hof{suffix}"], suffix
    for rel, digest in second.items():
        assert hashlib.sha256((temp_project_dir / rel).read_bytes()).hexdigest() == digest
    fresh = HOF_Hanover()
    fresh.load_from_db(str(hof_dir / "project_hof.db"))
    assert {s.name: s for s in fresh.stopreporter}["Alpha"].Outbound_sectionfare == 9.9
