"""Project jobs preserve runtime variants while rendering shared inputs once."""

import json
import threading
import wave
from dataclasses import replace
from pathlib import Path

import pytest

from app.kmb_hof import generation
from app.kmb_hof.audio import assemble_audio
from app.kmb_hof.hof_builder import build_hof_from_route
from app.kmb_hof.models import (
    FareDataset, FareRecord, GenerationOptions, RouteFareRecord,
    RouteSelection, RouteView, SequenceRecord, StopRecord,
)


def view(route="101", stops=None):
    stops = stops or (StopRecord("S1", name_tc="中環", name_en="CENTRAL", autoskip=True),)
    return RouteView(
        RouteSelection(route, "O", "1"), stops,
        tuple(SequenceRecord(route, "O", "1", i, stop.stop_id) for i, stop in enumerate(stops, 1)),
    )


def options(root, families):
    return GenerationOptions("Hanover", frozenset(families), root / "audio", root / "assets", root)


def clip(root, name, milliseconds):
    root.mkdir(parents=True, exist_ok=True)
    with wave.open(str(root / name), "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(8000)
        audio.writeframes(b"\0\0" * (milliseconds * 8))



def texture_assets(root):
    import shutil
    from PIL import ImageFont

    try:
        font = Path(ImageFont.truetype("DejaVuSans.ttf", 10).path)
    except OSError:
        pytest.skip("No loadable TrueType font")
    assets = root / "assets"
    (assets / "fonts").mkdir(parents=True)
    shutil.copytree(Path(__file__).parent / "fixtures/test_assets/templates", assets / "templates")
    for name in ("MicrosoftJhengHei-Bold.ttf", "NewKailun_MingLiU.ttf"):
        shutil.copyfile(font, assets / "fonts" / name)
    return assets

def test_shared_stop_audio_is_rendered_and_published_once_for_all_consumers(tmp_path, monkeypatch):
    clip(tmp_path / "audio", "shared.wav", 300)
    stop = StopRecord("S1", name_tc="中環", name_en="CENTRAL", audio_tc="shared.wav", autoskip=True)
    rendered, published = [], []
    import os
    move = os.replace

    def render(**kwargs):
        rendered.append(kwargs["target_path"])
        return assemble_audio(**kwargs)

    def publish(src, dst, *args, **kwargs):
        if ".staging_" not in str(dst) and Path(dst).suffix == ".wav":
            published.append(src)
        return move(src, dst, *args, **kwargs)

    monkeypatch.setattr(generation, "assemble_audio", render)
    monkeypatch.setattr(os, "replace", publish)
    report = generation.run_generation_multi(
        (view(stops=(stop,)), view("102", (stop,))), FareDataset(), options(tmp_path, {"audio"}), {},
    )
    assert len(rendered) == 1
    assert len(published) == 1
    assert {item.selection.route for item in report.items if item.family == "audio"} == {"101", "102"}
    assert all(item.status == "complete" for item in report.items if item.family == "audio")
    assert (tmp_path / "GX7767Electronics" / "GX7767_GPSHoilun" / "Sound" / "_CENTRAL.wav").is_file()


@pytest.mark.parametrize("field,new_value", [("name_tc", "上環"), ("name_en", "CENTRAL ")])
def test_hof_does_not_merge_different_render_inputs(field, new_value):
    stop = StopRecord("S1", name_tc="中環", name_en="CENTRAL", autoskip=True)
    first = build_hof_from_route(view(stops=(stop,))).hof
    changed = replace(stop, **{field: new_value})
    result = build_hof_from_route(view("102", (changed,)), hof=first)
    assert len(result.hof.stopreporter) == 4
    assert result.hof.infosystem[-1].busstop_list1_class.db_export == ["_CENTRAL2", "CENTRAL2"]


def test_equal_length_audio_sources_share_hof_name_and_one_export(tmp_path):
    clip(tmp_path / "audio", "first.wav", 250)
    clip(tmp_path / "audio", "second.wav", 250)
    first = StopRecord("S1", name_tc="中環", name_en="CENTRAL", audio_tc="first.wav", autoskip=True)
    second = replace(first, stop_id="S2", audio_tc="second.wav")
    report = generation.run_generation_multi(
        (view(stops=(first,)), view("102", (second,))), FareDataset(), options(tmp_path, {"audio", "hof"}), {},
    )
    assert not [item for item in report.items if item.status == "failed"]
    directory = tmp_path / "GX7767Electronics" / "GX7767_GPSHoilun" / "Sound"
    assert sorted(path.name for path in directory.glob("*.wav")) == ["_CENTRAL.wav"]
    assert {item.selection.route for item in report.items if item.family == "audio"} == {"101", "102"}
    text = (tmp_path / "hof" / "project_hof_v2.hof").read_text(encoding="utf-8")
    assert "_CENTRAL2" not in text


def test_blank_annotation_wav_skips_cantonese_and_english_leads(tmp_path):
    for name, duration in (("tc.wav", 1500), ("en.wav", 2300), ("pth.wav", 1800)):
        clip(tmp_path / "audio", name, duration)
    stop = StopRecord("S1", name_en="CENTRAL", audio_tc="tc.wav", audio_en="en.wav",
                      audio_pth="pth.wav", autoskip=True)
    blank = replace(stop, stop_id="BLANK00001", name_en="CONTROL")
    route = view(stops=(stop,))
    route = replace(route, control_stops=(blank,), sequences=route.sequences + (
        SequenceRecord("101", "O", "1", 999, blank.stop_id, record_kind="annotation"),
    ))
    report = generation.run_generation(route, FareDataset(), options(tmp_path, {"audio", "hof"}), {})
    outputs = {item.item_key: item.output_paths[0] for item in report.items
               if item.family == "audio" and item.status == "complete"}
    for key, duration in (("S1:_CENTRAL", 10.8), ("BLANK00001:_CONTROL", 8.8)):
        with wave.open(str(outputs[key]), "rb") as audio:
            assert audio.getnframes() / audio.getframerate() == pytest.approx(duration, abs=0.001)


def test_runtime_audio_length_variants_get_matching_files(tmp_path):
    clip(tmp_path / "audio", "short.wav", 250)
    clip(tmp_path / "audio", "long.wav", 2250)
    short = StopRecord("S1", name_tc="中環", name_en="CENTRAL", audio_tc="short.wav", autoskip=True)
    long = replace(short, audio_tc="long.wav")
    report = generation.run_generation_multi(
        (view(stops=(short,)), view("102", (long,))), FareDataset(), options(tmp_path, {"audio", "hof"}), {},
    )
    files = sorted((tmp_path / "GX7767Electronics" / "GX7767_GPSHoilun" / "Sound").glob("*.wav"))
    assert [path.name for path in files] == ["_CENTRAL.wav", "_CENTRAL2.wav"]
    durations = []
    for path in files:
        with wave.open(str(path), "rb") as audio:
            durations.append(audio.getnframes() / audio.getframerate())
    assert durations == pytest.approx([4.0, 6.0], abs=0.001)
    assert not [item for item in report.items if item.family == "asset_completeness"]
    text = (tmp_path / "hof" / "project_hof_v2.hof").read_text(encoding="utf-8")
    assert "_CENTRAL2" in text


def test_conflicting_unsuffixed_audio_paths_are_blocked_before_rendering(tmp_path, monkeypatch):
    clip(tmp_path / "audio", "short.wav", 250)
    clip(tmp_path / "audio", "long.wav", 2250)
    stop = StopRecord("S1", name_en="CENTRAL", audio_tc="short.wav", autoskip=True)
    calls = []

    def render(**kwargs):
        calls.append(kwargs)
        return assemble_audio(**kwargs)

    monkeypatch.setattr(generation, "assemble_audio", render)
    report = generation.run_generation_multi(
        (view(stops=(stop,)), view("102", (replace(stop, audio_tc="long.wav"),))),
        FareDataset(), options(tmp_path, {"audio"}), {},
    )
    assert calls == []
    failed = [item for item in report.items if item.family == "audio" and item.status == "failed"]
    assert {item.selection.route for item in failed} == {"101", "102"}
    assert all("conflict" in " ".join(item.warnings).lower() for item in failed)
    assert not (tmp_path / "GX7767Electronics" / "GX7767_GPSHoilun" / "Sound" / "_CENTRAL.wav").exists()


def test_assets_execute_with_bounded_concurrency(tmp_path, monkeypatch):
    for i in range(6):
        clip(tmp_path / "audio", f"clip{i}.wav", 100 + i)
    lock = threading.Lock()
    first_pair = threading.Barrier(2, timeout=5)
    active = maximum = started = 0

    def render(**kwargs):
        nonlocal active, maximum, started
        with lock:
            active += 1
            started += 1
            number = started
            maximum = max(maximum, active)
        try:
            if number <= 2:
                first_pair.wait()
            return assemble_audio(**kwargs)
        finally:
            with lock:
                active -= 1

    monkeypatch.setattr(generation, "assemble_audio", render)
    stops = tuple(StopRecord(f"S{i}", name_en=f"STOP {i}", audio_tc=f"clip{i}.wav", autoskip=True) for i in range(6))
    report = generation.run_generation(view(stops=stops), FareDataset(), options(tmp_path, {"audio"}), {})
    assert maximum == 2
    assert not [item for item in report.items if item.status == "failed"]
    assert len(list((tmp_path / "GX7767Electronics" / "GX7767_GPSHoilun" / "Sound").glob("*.wav"))) == 6


@pytest.mark.parametrize("field,changed", [("name_tc", "上環"), ("name_en", "CENTRAL ")])
def test_display_variants_have_files_for_final_hof_names(tmp_path, field, changed):
    asset_root = texture_assets(tmp_path)
    settings = replace(options(tmp_path, {"dpip_8word", "hof"}), asset_root=asset_root)
    stop = StopRecord("S1", name_tc="中環", name_en="CENTRAL")
    report = generation.run_generation_multi(
        (view(stops=(stop,)), view("102", (replace(stop, **{field: changed}),))),
        FareDataset(), settings, {},
    )
    directory = tmp_path / "GX7767Electronics" / "GX7767_GPSHoilun" / "DPIP_data_Microsoft_JhengHei" / "8_words_chi"
    assert sorted(path.name for path in directory.glob("*.png")) == ["CENTRAL.png", "CENTRAL2.png"]
    assert not [item for item in report.items if item.status == "failed"]


def test_section_fare_variants_keep_separate_hof_records_and_assets(tmp_path):
    asset_root = texture_assets(tmp_path)
    settings = replace(options(tmp_path, {"dpip_8word", "hof"}), asset_root=asset_root)
    stops = (StopRecord("S1", name_tc="起點", name_en="START"),
             StopRecord("S2", name_tc="中環", name_en="CENTRAL"),
             StopRecord("S3", name_tc="終點", name_en="END"))
    fares = FareDataset(routes=(
        RouteFareRecord("101", route_name_en="101", full_fare="10", route_seq=1,
                        section_fares=(FareRecord("101", 1, 1, 2, 3, "5"),)),
        RouteFareRecord("102", route_name_en="102", full_fare="10", route_seq=1),
    ))
    report = generation.run_generation_multi((view(stops=stops), view("102", stops)), fares, settings, {})
    import sqlite3
    with sqlite3.connect(tmp_path / "hof" / "project_hof.db") as database:
        rows = database.execute("SELECT name, Outbound_sectionfare FROM stopreporter WHERE name LIKE 'CENTRAL%' ORDER BY name").fetchall()
    assert rows == [("CENTRAL", 5.0), ("CENTRAL2", "CENTRAL2")]  # HOF encodes no section fare as the runtime name.
    directory = tmp_path / "GX7767Electronics" / "GX7767_GPSHoilun" / "DPIP_data_Microsoft_JhengHei" / "8_words_chi"
    assert (directory / "CENTRAL.png").is_file()
    assert (directory / "CENTRAL2.png").is_file()
    assert not [item for item in report.items if item.family == "asset_completeness"]


def test_multipage_path_collision_blocks_both_jobs_before_render(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(generation, "check_font_assets", lambda root: object())
    monkeypatch.setattr(generation, "check_template_assets", lambda root: object())
    monkeypatch.setattr(generation, "generate_dpip_8word_item", lambda **kw: calls.append(kw))
    stops = (StopRecord("S1", name_tc="甲|乙", name_en="STOP"),
             StopRecord("S2", name_tc="丙|丁", name_en="STOP_2"))
    report = generation.run_generation(view(stops=stops), FareDataset(), options(tmp_path, {"dpip_8word"}), {})
    assert calls == []
    failed = [item for item in report.items if item.family == "dpip_8word" and item.status == "failed"]
    assert len(failed) == 2


def test_single_route_hof_renames_repeated_stops_before_asset_collection(tmp_path):
    clip(tmp_path / "audio", "short.wav", 250)
    clip(tmp_path / "audio", "long.wav", 2250)
    stops = (StopRecord("S1", name_en="CENTRAL", audio_tc="short.wav", autoskip=True),
             StopRecord("S2", name_en="CENTRAL", audio_tc="long.wav", autoskip=True))
    report = generation.run_generation(view(stops=stops), FareDataset(), options(tmp_path, {"audio", "hof"}), {})
    directory = tmp_path / "GX7767Electronics" / "GX7767_GPSHoilun" / "Sound"
    assert sorted(path.name for path in directory.glob("*.wav")) == ["_CENTRAL.wav", "_CENTRAL2.wav"]
    assert not [item for item in report.items if item.family == "asset_completeness"]



def test_paired_directions_preserve_distinct_source_audio(tmp_path):
    clip(tmp_path / "audio", "out.wav", 250)
    clip(tmp_path / "audio", "in.wav", 2250)
    out_stop = StopRecord("S1", name_tc="中環", name_en="CENTRAL", audio_tc="out.wav", autoskip=True)
    inbound = replace(view(stops=(replace(out_stop, audio_tc="in.wav"),)), selection=RouteSelection("101", "I", "1"),
                      sequences=(SequenceRecord("101", "I", "1", 1, "S1"),))
    report = generation.run_generation_multi(
        (view(stops=(out_stop,)), inbound), FareDataset(), options(tmp_path, {"audio", "hof"}), {},
    )
    directory = tmp_path / "GX7767Electronics" / "GX7767_GPSHoilun" / "Sound"
    assert sorted(path.name for path in directory.glob("*.wav")) == ["_CENTRAL.wav", "_CENTRAL2.wav"]
    durations = []
    for name in ("_CENTRAL.wav", "_CENTRAL2.wav"):
        with wave.open(str(directory / name), "rb") as audio:
            durations.append(audio.getnframes() / audio.getframerate())
    assert durations == pytest.approx([4, 6], abs=0.001)
    assert not [item for item in report.items if item.family == "asset_completeness"]


def test_identical_trip_jobs_are_shared_across_views(tmp_path, monkeypatch):
    assets = texture_assets(tmp_path)
    settings = replace(options(tmp_path, {"dpip_3stop"}), asset_root=assets)
    first = view()
    second = replace(first, selection=replace(first.selection, route_type="2"),
                     sequences=tuple(replace(seq, route_type="2") for seq in first.sequences))
    calls = []
    renderer = generation.generate_dpip_3stop_item

    def render(**kwargs):
        calls.append(kwargs)
        return renderer(**kwargs)

    monkeypatch.setattr(generation, "generate_dpip_3stop_item", render)
    report = generation.run_generation_multi((first, second), FareDataset(), settings, {})
    assert len(calls) == 1
    assert not [item for item in report.items if item.status == "failed"]
    assert {item.selection.route_type for item in report.items} == {"1", "2"}



def test_welcome_texture_follows_audio_suffixed_runtime_name(tmp_path):
    from app.kmb_hof.models import TerminusRecord

    assets = texture_assets(tmp_path)
    clip(tmp_path / "audio", "first.wav", 100)
    clip(tmp_path / "audio", "second.wav", 2100)
    welcome = StopRecord("101W", name_tc="歡迎", name_en="WELCOME", audio_tc="first.wav")
    terminal = StopRecord("S1", name_tc="中環", name_en="CENTRAL")
    first = replace(view(stops=(welcome, terminal)),
                    sequences=(SequenceRecord("101", "O", "1", 0, "101W", record_kind="announcement"),
                               SequenceRecord("101", "O", "1", 1, "S1")),
                    termini=(TerminusRecord("101-C", "101", "CENTRAL", welcome_display="WELCOME", bound="O"),))
    # Separate selections can share a welcome trip identity but have different source clips.
    second = replace(first, selection=RouteSelection("101", "X", "1"),
                     stops=(replace(welcome, audio_tc="second.wav"), terminal),
                     termini=tuple(replace(term, bound="X") for term in first.termini))
    # A third bound leaves each selection unpaired, preserving individual announcements.
    third = replace(first, selection=RouteSelection("101", "Y", "1"), termini=tuple(replace(term, bound="Y") for term in first.termini))
    report = generation.run_generation_multi((first, second, third), FareDataset(),
        replace(options(tmp_path, {"audio", "dpip_8word", "hof"}), asset_root=assets), {})
    import sqlite3
    with sqlite3.connect(tmp_path / "hof/project_hof.db") as database:
        names = [row[0] for row in database.execute("SELECT name FROM stopreporter WHERE comment = 'Welcome'")]
    directory = tmp_path / "GX7767Electronics/GX7767_GPSHoilun/DPIP_data_Microsoft_JhengHei/8_words_chi"
    assert len(names) == 2
    assert all((directory / f"{name}.png").is_file() for name in names)



def test_concurrent_jobs_share_audio_download_without_reading_partial_file(tmp_path, monkeypatch):
    import time
    from app.kmb_hof import audio

    clip(tmp_path / "source", "clip.wav", 300)
    payload = (tmp_path / "source/clip.wav").read_bytes()
    import uuid
    url = f"https://audio.example.test/{uuid.uuid4().hex}.wav"
    monkeypatch.setenv("KMB_HOF_AUDIO_CACHE", str(tmp_path / "cache"))
    calls = []

    def download(address, target):
        calls.append(address)
        target = Path(target)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(payload[:10])
        time.sleep(0.05)
        target.write_bytes(payload)
        return str(target), None

    monkeypatch.setattr(audio.urllib.request, "urlretrieve", download)
    stops = (StopRecord("S1", name_en="FIRST", audio_tc=url, autoskip=True),
             StopRecord("S2", name_en="SECOND", audio_tc=url, audio_en="missing.wav", autoskip=True))
    report = generation.run_generation(view(stops=stops), FareDataset(), options(tmp_path, {"audio"}), {})
    assert calls == [url]
    directory = tmp_path / "GX7767Electronics/GX7767_GPSHoilun/Sound"
    for path in directory.glob("*.wav"):
        with wave.open(str(path), "rb") as result:
            assert result.getnframes() / result.getframerate() == pytest.approx(4, abs=0.001)
    assert not [item for item in report.items if item.status == "failed"]



def test_paired_welcomes_with_different_audio_keep_direction_references(tmp_path):
    from app.kmb_hof.models import TerminusRecord

    clip(tmp_path / "audio", "out.wav", 100)
    clip(tmp_path / "audio", "in.wav", 2100)
    terminal = StopRecord("S1", name_en="CENTRAL")
    welcome = StopRecord("101W", name_tc="歡迎", name_en="WELCOME", audio_tc="out.wav")
    first = replace(view(stops=(welcome, terminal)),
                    sequences=(SequenceRecord("101", "O", "1", 0, "101W", record_kind="announcement"),
                               SequenceRecord("101", "O", "1", 1, "S1")),
                    termini=(TerminusRecord("101-C", "101", "CENTRAL", welcome_display="WELCOME", bound="O"),))
    second = replace(first, selection=RouteSelection("101", "I", "1"),
                     stops=(replace(welcome, audio_tc="in.wav"), terminal),
                     termini=tuple(replace(term, bound="I") for term in first.termini))
    result = build_hof_from_route(first, opposite_view=second, termini=first.termini + second.termini,
                                  audio_root=tmp_path / "audio")
    records = [record for record in result.hof.stopreporter if record.comment == "Welcome"]
    assert len(records) == 2
    assert result.hof.infosystem[0].busstop_list1_class.db_export[0] == "~101_C"
    assert result.hof.infosystem[0].busstop_list2_class.db_export[0] == "~101_C2"
    assert records[0].ChiSeconds != records[1].ChiSeconds



def test_shared_led_failure_reports_each_consumer_stop(tmp_path, monkeypatch):
    monkeypatch.setattr(generation, "check_font_assets", lambda root: object())
    monkeypatch.setattr(generation, "check_template_assets", lambda root: object())

    def fail(**kwargs):
        raise RuntimeError("render failed")

    monkeypatch.setattr(generation, "generate_led8_item", fail)
    first = view(stops=(StopRecord("S1", name_tc="中環", name_en="CENTRAL"),))
    second = view("102", (StopRecord("S2", name_tc="中環", name_en="CENTRAL"),))
    report = generation.run_generation_multi((first, second), FareDataset(), options(tmp_path, {"led8"}), {})
    rows = [(item.selection.route, item.item_key) for item in report.items if item.family == "led8"]
    assert rows == [("101", "S1"), ("102", "S2")]
