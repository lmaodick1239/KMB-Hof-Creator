"""Bounded audio preparation shares timing results without retaining PCM buffers."""

import shutil
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event, Lock
from urllib.error import HTTPError

import pytest

from app.kmb_hof import audio, hof_builder
from app.kmb_hof.models import RouteSelection, RouteView, SequenceRecord, StopRecord


FIXTURE = Path(__file__).parent / "fixtures" / "audio_canton.mp3"


@pytest.fixture(autouse=True)
def isolated_cache(tmp_path, monkeypatch):
    monkeypatch.setenv("KMB_HOF_AUDIO_CACHE", str(tmp_path / "cache"))


def test_prefetch_bounds_parallel_downloads_and_reuses_unique_clips(tmp_path, monkeypatch):
    ready, release = Event(), Event()
    lock = Lock()
    active, peak, calls = 0, 0, []

    def download(url, target):
        nonlocal active, peak
        with lock:
            calls.append(url)
            active += 1
            peak = max(peak, active)
            if active == 4:
                ready.set()
        try:
            assert release.wait(timeout=10), "prefetch workers did not release"
            shutil.copyfile(FIXTURE, target)
        finally:
            with lock:
                active -= 1

    monkeypatch.setattr(audio.urllib.request, "urlretrieve", download)
    urls = [f"https://example.com/{i}.mp3" for i in range(9)]
    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(audio.prefetch_audio, urls + [urls[0], " " + urls[0] + " ", ""], tmp_path)
        try:
            assert ready.wait(timeout=5), "independent clips were not prepared concurrently"
            with lock:
                assert len(calls) == 4
        finally:
            release.set()
        timings = pending.result(timeout=15)
    assert peak == 4
    assert sorted(calls) == sorted(urls)
    assert set(timings) == set(urls)
    assert all(available and duration == pytest.approx(1.5, abs=0.05)
               for available, duration in timings.values())

    def no_download(*args):
        raise AssertionError("prefetch should reuse persisted sounds")

    monkeypatch.setattr(audio.urllib.request, "urlretrieve", no_download)
    assert audio.prefetch_audio(urls, tmp_path) == timings


def test_prefetched_failure_keeps_hof_warning_without_retry(tmp_path, monkeypatch):
    calls = []
    url = "https://example.com/missing.MP3"

    def fail(url, target):
        calls.append(url)
        raise HTTPError(url, 404, "Not Found", {}, None)

    monkeypatch.setattr(audio.urllib.request, "urlretrieve", fail)
    timings = audio.prefetch_audio([url, url, "https://[invalid/a.mp3", "absent.mp3"], tmp_path)
    assert isinstance(timings[url], audio.AudioValidationError)
    assert isinstance(timings["https://[invalid/a.mp3"], audio.AudioValidationError)
    assert timings["absent.mp3"] == (False, 0.0)
    unresolved = []
    stop = StopRecord("S1", name_en="Missing", audio_tc=url)
    assert hof_builder._audio_seconds(stop, tmp_path, unresolved, timings) == (0, 0, 0)
    assert calls == [url]
    assert len(unresolved) == 1
    assert unresolved[0].field_name == "ChiSeconds"
    assert "Not Found" in unresolved[0].reason


def test_paired_hof_build_prepares_both_views_and_preserves_timings(tmp_path, monkeypatch):
    calls = []
    urls = ("https://example.com/out.mp3", "https://example.com/in.mp3")

    def download(url, target):
        calls.append(url)
        shutil.copyfile(FIXTURE, target)

    monkeypatch.setattr(audio.urllib.request, "urlretrieve", download)
    views = tuple(RouteView(
        RouteSelection("30", bound, "1"),
        (StopRecord(f"S{i}", name_tc="測試", name_en=name, audio_tc=url),),
        (SequenceRecord("30", bound, "1", 1, f"S{i}"),),
    ) for i, (bound, name, url) in enumerate(zip(("O", "I"), ("Out", "In"), urls)))
    # Without preparation, the first HOF timing lookup still downloads a source.
    original = hof_builder._audio_seconds

    def already_prepared(stop, root, unresolved, timings=None):
        assert sorted(calls) == sorted(urls)
        assert timings is not None and len(timings) == 2
        return original(stop, root, unresolved, timings)

    monkeypatch.setattr(hof_builder, "_audio_seconds", already_prepared)
    result = hof_builder.build_hof_from_route(views[0], views[1], audio_root=tmp_path)
    records = {stop.name: stop for stop in result.hof.stopreporter}
    assert records["Out"].ChiSeconds == 5
    assert records["In"].ChiSeconds == 5
    assert sorted(calls) == sorted(urls)
    assert not [field for field in result.unresolved if field.field_name.endswith("Seconds")]
