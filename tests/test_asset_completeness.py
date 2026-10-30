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
