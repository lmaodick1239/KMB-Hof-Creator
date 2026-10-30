"""Spec I2: every identity in every enabled family has a file, or generation fails loudly."""

from pathlib import Path
from types import SimpleNamespace

import pytest

from app.kmb_hof import generation
from app.kmb_hof.generation import check_asset_completeness, run_generation
from app.kmb_hof.models import (
    FareDataset,
    GenerationOptions,
    RouteSelection,
    RouteView,
    SequenceRecord,
    StopRecord,
)

ALL_FAMILIES = frozenset({
    "audio", "led8", "led6", "dpip_8word", "dpip_3stop", "dpip_5stop",
    "dpip_long_route", "dpip_long_color", "dpip_long_dot", "dpip_long_stop_list",
})
GPS = Path("GX7767Electronics/GX7767_GPSHoilun")
DPIP = GPS / "DPIP_data_Microsoft_JhengHei"

# Hand-written from the spec for the fixture route below, not derived from the code under test.
# S001 is autoskip (identities "_Origin" and "Origin"); S002 spans two pages (pagecode "!").
EXPECTED = {
    "Sound": [GPS / "Sound" / n for n in ("_Origin.wav", "Origin.wav", "!Mid Gate.wav", "Tai Po Centre.wav")],
    "mon": [GPS / "mon" / n for n in ("_Origin.bmp", "Origin.bmp", "!Mid Gate.bmp", "!Mid Gate_2.bmp", "Tai Po Centre.bmp")],
    "6mon": [GPS / "6mon" / n for n in ("_Origin.bmp", "Origin.bmp", "!Mid Gate.bmp", "!Mid Gate_2.bmp", "Tai Po Centre.bmp")],
    "8_words_chi": [
        DPIP / "8_words_chi" / n
        for n in ("_Origin.png", "Origin.png", "!Mid Gate.png", "!Mid Gate_2.png", "Tai Po Centre.png", "~101_TPC.png")
    ],
    "3_stop_mon": [DPIP / "3_stop_mon" / "101_TPC" / f"{n:02d}.png" for n in (2, 3, 4)],
    "LONG_5_stop": [DPIP / "LONG_5_stop" / "101_TPC" / f"{n:02d}.png" for n in (2, 3, 4)],
    "LONG_route": [DPIP / "LONG_route" / "101_TPC.png"],
    "LONG_base_color": [DPIP / "LONG_base_color" / "101_TPC.png"],
    "LONG_dot": [DPIP / "LONG_dot" / "101_TPC.png"],
    "LONG_stop_list": [DPIP / "LONG_stop_list" / "101_TPC.png"],
}


def _route_view():
    stops = (
        StopRecord("S001", name_tc="起", name_en="Origin", autoskip=True),
        StopRecord("S002", name_tc="甲>乙", name_en="Mid|Gate"),
        StopRecord("S003", name_tc="終", name_en="Tai Po Centre"),
    )
    return RouteView(
        selection=RouteSelection("101", "O", "1"),
        stops=stops,
        sequences=(
            SequenceRecord("101", "O", "1", 0, "S001101W", record_kind="announcement"),
            SequenceRecord("101", "O", "1", 1, "S001", record_kind="stop"),
            SequenceRecord("101", "O", "1", 2, "S002", record_kind="stop"),
            SequenceRecord("101", "O", "1", 3, "S003", record_kind="stop"),
            SequenceRecord("101", "O", "1", 4, "S003101G", record_kind="announcement"),
        ),
        termini=(),
    )


@pytest.fixture
def staged(tmp_path):
    """Staging dir holding every expected file; project_root is where they will be published."""
    staging, project = tmp_path / "stage", tmp_path / "project"
    for paths in EXPECTED.values():
        for rel in paths:
            (staging / rel).parent.mkdir(parents=True, exist_ok=True)
            (staging / rel).write_bytes(b"x")
    return staging, project


def _check(staged, families=ALL_FAMILIES, **kw):
    staging, project = staged
    return check_asset_completeness(_route_view(), families, staging, project, **kw)


def test_passes_when_every_file_exists(staged):
    assert _check(staged) == []


@pytest.mark.parametrize(
    "family, rel, subject",
    [
        ("Sound", EXPECTED["Sound"][0], "S001 (_Origin)"),  # autoskip twin
        ("Sound", EXPECTED["Sound"][1], "S001 (Origin)"),  # ordinary identity
        ("mon", EXPECTED["mon"][3], "S002 (!Mid Gate)"),  # LED8 page 2
        ("6mon", EXPECTED["6mon"][3], "S002 (!Mid Gate)"),  # LED6 page 2
        ("8_words_chi", EXPECTED["8_words_chi"][3], "S002 (!Mid Gate)"),  # 8w page 2
        ("8_words_chi", EXPECTED["8_words_chi"][0], "S001 (_Origin)"),
        ("8_words_chi", EXPECTED["8_words_chi"][5], "welcome ~101_TPC"),
        ("3_stop_mon", EXPECTED["3_stop_mon"][1], "S002 (!Mid Gate)"),  # numeric page 03
        ("LONG_5_stop", EXPECTED["LONG_5_stop"][2], "S003 (Tai Po Centre)"),  # numeric page 04
        ("LONG_route", EXPECTED["LONG_route"][0], "trip 101_TPC"),
        ("LONG_base_color", EXPECTED["LONG_base_color"][0], "trip 101_TPC"),
        ("LONG_dot", EXPECTED["LONG_dot"][0], "trip 101_TPC"),
        ("LONG_stop_list", EXPECTED["LONG_stop_list"][0], "trip 101_TPC"),
    ],
)
def test_missing_file_fails_naming_subject_family_and_published_path(staged, family, rel, subject):
    staging, project = staged
    (staging / rel).unlink()
    results = _check(staged)
    assert len(results) == 1
    result = results[0]
    assert (result.family, result.status, result.output_paths) == ("asset_completeness", "failed", ())
    assert result.selection == _route_view().selection
    message = result.warnings[0]
    assert f"Missing {family} file for" in message
    assert subject in message
    assert str(project / rel) in message  # reported where the runtime will read it, not in staging
    assert str(staging) not in message


def test_all_missing_files_are_reported_individually(staged):
    staging, _ = staged
    for rel in (EXPECTED["Sound"][0], EXPECTED["mon"][3]):
        (staging / rel).unlink()
    assert len(_check(staged)) == 2


def test_disabled_families_are_not_checked(staged):
    staging, _ = staged
    (staging / EXPECTED["mon"][0]).unlink()
    assert _check(staged, families=frozenset({"audio", "led6"})) == []


def test_failed_preflight_and_blocked_trip_are_not_double_reported(staged):
    staging, _ = staged
    (staging / EXPECTED["mon"][0]).unlink()
    (staging / EXPECTED["3_stop_mon"][0]).unlink()
    assert _check(staged, assets_ok=False) == []
    assert [r.warnings[0].split(" file")[0] for r in _check(staged, trip_ok=False)] == ["Missing mon"]


def test_blank_chinese_name_is_a_missing_led_file_not_a_silent_skip(tmp_path):
    view = _route_view()
    blank = RouteView(
        selection=view.selection,
        stops=(StopRecord("S001", name_tc="", name_en="Origin"),),
        sequences=(SequenceRecord("101", "O", "1", 1, "S001", record_kind="stop"),),
        termini=(),
    )
    results = check_asset_completeness(blank, frozenset({"led8"}), tmp_path / "s", tmp_path / "p")
    assert len(results) == 1 and "S001 (Origin)" in results[0].warnings[0]


def test_long_families_expect_a_second_page_past_41_stops(tmp_path):
    stops = tuple(StopRecord(f"S{i:03d}", name_tc="站", name_en=f"Stop {i}") for i in range(1, 43))
    view = RouteView(
        selection=RouteSelection("101", "O", "1"),
        stops=stops,
        sequences=tuple(SequenceRecord("101", "O", "1", i, s.stop_id, record_kind="stop") for i, s in enumerate(stops, 1)),
        termini=(),
    )
    results = check_asset_completeness(view, frozenset({"dpip_long_dot"}), tmp_path / "s", tmp_path / "p")
    assert [Path(r.warnings[0]).name for r in results] == ["101_ST4.png", "101_ST4_2.png"]


def test_run_generation_reports_a_skipped_file_as_a_failure(tmp_path, monkeypatch):
    """A generator that reports success but writes nothing for one stop is caught (I2), not published silently."""
    def skipping_audio(**kw):
        if kw["target_path"].stem != "!Mid Gate":
            kw["target_path"].parent.mkdir(parents=True, exist_ok=True)
            kw["target_path"].write_bytes(b"wav")
        return SimpleNamespace(status="complete", output_path=kw["target_path"], warnings=())

    monkeypatch.setattr(generation, "assemble_audio", skipping_audio)
    project = tmp_path / "project"
    project.mkdir()
    report = run_generation(
        _route_view(),
        FareDataset(routes=(), source_url="u", source_sha256="s", cache_status="fresh"),
        GenerationOptions(
            display_system="Hanover",
            families=frozenset({"audio"}),
            audio_root=tmp_path,
            asset_root=tmp_path,
            project_root=project,
            reviewed_hof_values={},
        ),
        {"source_id": "t", "sha256": "d", "cache_status": "fresh"},
    )
    failed = [i for i in report.items if i.family == "asset_completeness"]
    assert len(failed) == 1 and failed[0].status == "failed"
    assert "S002 (!Mid Gate)" in failed[0].warnings[0]
    assert str(project / EXPECTED["Sound"][2]) in failed[0].warnings[0]


# --- review fixes -----------------------------------------------------------------------------

FIXTURE_ASSETS = Path(__file__).parent / "fixtures" / "test_assets"
FONT_CANDIDATES = (
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/opentype/noto/NotoSerifCJK-Bold.ttc",
    "/usr/share/fonts/opentype/ipafont-gothic/ipag.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "C:/Windows/Fonts/msjhbd.ttc",
)


def _loadable_font() -> Path | None:
    from PIL import ImageFont

    for candidate in FONT_CANDIDATES:
        try:
            ImageFont.truetype(candidate, size=10)
            return Path(candidate)
        except OSError:
            continue
    return None


def _meta():
    return {"source_id": "t", "sha256": "d", "cache_status": "fresh"}


def _fares():
    return FareDataset(routes=(), source_url="u", source_sha256="s", cache_status="fresh")


def _options(tmp_path, families, asset_root=None):
    project = tmp_path / "project"
    project.mkdir(exist_ok=True)
    return GenerationOptions(
        display_system="Hanover",
        families=frozenset(families),
        audio_root=tmp_path,
        asset_root=asset_root or tmp_path,
        project_root=project,
        reviewed_hof_values={},
    )


def test_real_generators_then_check_cover_led_8w_welcome_and_trip_families(tmp_path):
    """No fakes: the real generators write the files and the independent check finds every one."""
    font = _loadable_font()
    if font is None:
        pytest.skip("no loadable TrueType font (licensed MS JhengHei / NewKailun unavailable) for the real-generator run")
    import shutil

    assets = tmp_path / "assets"
    (assets / "fonts").mkdir(parents=True)
    shutil.copytree(FIXTURE_ASSETS / "templates", assets / "templates")
    for name in ("MicrosoftJhengHei-Bold.ttf", "NewKailun_MingLiU.ttf"):
        shutil.copyfile(font, assets / "fonts" / name)
    families = ALL_FAMILIES - {"audio"}  # audio needs ffmpeg and real recordings, covered by the fake-audio test above
    options = _options(tmp_path, families, assets)
    report = run_generation(_route_view(), _fares(), options, _meta())

    failed = [(i.family, i.item_key, i.warnings) for i in report.items if i.status == "failed"]
    assert failed == []
    project = options.project_root
    assert check_asset_completeness(_route_view(), families, project, project) == []
    for rel in EXPECTED["mon"] + EXPECTED["6mon"] + EXPECTED["8_words_chi"]:
        assert (project / rel).is_file(), rel

    # Not vacuous: removing a page of the two-page stop and the autoskip twin's file is detected.
    (project / EXPECTED["mon"][3]).unlink()
    (project / EXPECTED["8_words_chi"][0]).unlink()
    missing = check_asset_completeness(_route_view(), families, project, project)
    assert sorted(Path(r.warnings[0]).name for r in missing) == ["!Mid Gate_2.bmp", "_Origin.png"]


def test_failed_item_naming_a_file_is_not_reported_twice(staged):
    staging, project = staged
    gone = staging / EXPECTED["Sound"][0]
    gone.unlink()
    other = staging / EXPECTED["mon"][0]
    other.unlink()
    failed = SimpleNamespace(status="failed", output_paths=(gone,))
    results = _check(staged, reported=[failed])
    assert [Path(r.warnings[0]).name for r in results] == ["_Origin.bmp"]  # a different path is still reported


def test_item_claiming_complete_without_the_file_is_still_reported(staged):
    staging, _ = staged
    gone = staging / EXPECTED["Sound"][0]
    gone.unlink()
    liar = SimpleNamespace(status="complete", output_paths=(gone,))
    assert len(_check(staged, reported=[liar])) == 1


@pytest.mark.parametrize("name_tc", ["", "~"], ids=["empty", "tilde-only"])
def test_blank_led_page_one_yields_one_failure_per_identity_not_two(tmp_path, monkeypatch, name_tc):
    monkeypatch.setattr(generation, "check_font_assets", lambda _: SimpleNamespace())
    monkeypatch.setattr(generation, "check_template_assets", lambda _: SimpleNamespace())
    view = RouteView(
        selection=RouteSelection("101", "O", "1"),
        stops=(StopRecord("S001", name_tc=name_tc, name_en="Origin", autoskip=True),),
        sequences=(SequenceRecord("101", "O", "1", 1, "S001", record_kind="stop"),),
        termini=(),
    )
    report = run_generation(view, _fares(), _options(tmp_path, {"led8", "led6"}), _meta())
    failed = [(i.family, i.item_key) for i in report.items if i.status == "failed"]
    assert sorted(failed) == [
        ("led6", "S001"), ("led6", "S001"), ("led8", "S001"), ("led8", "S001"),
    ]  # generator failures only: one per identity and family, no asset_completeness duplicates
    assert all("No page 1 text" in w for i in report.items for w in i.warnings)


@pytest.mark.parametrize(
    "served, pages", [(0, 1), (1, 1), (41, 1), (42, 2), (82, 2), (83, 3), (100, 3), (101, 1)]
)
def test_long_page_count_rule(served, pages):
    from app.kmb_hof.textures.dpip_long import long_page_count

    assert long_page_count(served) == pages


def test_over_100_stops_expects_only_the_page_the_generator_fails_on(tmp_path):
    """The generator returns one failed page-1 item above 100 stops; the check must not invent pages 2-3."""
    stops = tuple(StopRecord(f"S{i:03d}", name_tc="站", name_en=f"Stop {i}") for i in range(1, 102))
    view = RouteView(
        selection=RouteSelection("101", "O", "1"),
        stops=stops,
        sequences=tuple(SequenceRecord("101", "O", "1", i, s.stop_id, record_kind="stop") for i, s in enumerate(stops, 1)),
        termini=(),
    )
    stage = tmp_path / "stage"
    family = frozenset({"dpip_long_dot"})
    reported = generation._run_dpip_long_dot_family(view, object(), object(), stage)
    assert [(r.status, len(r.output_paths)) for r in reported] == [("failed", 1)]
    assert check_asset_completeness(view, family, stage, stage, reported=reported) == []
    unreported = check_asset_completeness(view, family, stage, stage)
    assert [Path(r.warnings[0]).name for r in unreported] == ["101_ST1.png"]


def test_multi_call_site_passes_trip_ok_false_for_the_view_that_lost_the_trip_key(tmp_path, monkeypatch):
    """Two views share trip key 101_A: only the first runs the trip families and is checked against them."""
    monkeypatch.setattr(generation, "check_font_assets", lambda _: SimpleNamespace())
    monkeypatch.setattr(generation, "check_template_assets", lambda _: SimpleNamespace())
    monkeypatch.setattr(generation, "generate_dpip_3stop_item", lambda **kw: (_ for _ in ()).throw(RuntimeError("no render")))
    monkeypatch.setattr(generation, "seed_dpip_trip_pages", lambda *a, **k: [])
    calls = []
    real = generation.check_asset_completeness

    def spy(view, families, staging, project, **kw):
        calls.append((view.selection.route_type, kw["trip_ok"], kw["assets_ok"]))
        return real(view, families, staging, project, **kw)

    monkeypatch.setattr(generation, "check_asset_completeness", spy)

    def view(route_type):
        return RouteView(
            selection=RouteSelection("101", "O", route_type),
            stops=(StopRecord("S001", name_tc="甲", name_en="A"),),
            sequences=(SequenceRecord("101", "O", route_type, 1, "S001", record_kind="stop"),),
            termini=(),
        )

    report = generation.run_generation_multi(
        (view("1"), view("2")), _fares(), _options(tmp_path, {"dpip_3stop"}), _meta()
    )
    assert calls == [("1", True, True), ("2", False, True)]
    complete = [i for i in report.items if i.family == "asset_completeness"]
    # The generator's own failure for 02.png is not duplicated; the blocked view reports nothing.
    assert complete == []
    assert [i.family for i in report.items if i.status == "failed"].count("dpip_3stop") == 1
    assert [i.family for i in report.items].count("dpip_trip_key") == 1
