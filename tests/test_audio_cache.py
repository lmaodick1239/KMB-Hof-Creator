"""Sound caches avoid repeat network/FFmpeg work without changing PCM or timing."""

import os
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier

import pytest
from pydub import AudioSegment

from app.kmb_hof import audio


FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture(autouse=True)
def isolated_cache(tmp_path, monkeypatch):
    cache = tmp_path / "cache"
    monkeypatch.setenv("KMB_HOF_AUDIO_CACHE", str(cache))
    return cache


def test_download_cache_survives_different_python_hash_seeds(tmp_path):
    code = """
from pathlib import Path
from app.kmb_hof import audio

def download(url, target):
    Path(target).write_bytes(b'cached source')
    print('downloaded')

audio.urllib.request.urlretrieve = download
print(audio._resolve_audio_filename('https://example.com/persistent.mp3', Path('missing-audio-root')))
"""
    outputs = []
    for seed in ("1", "2"):
        result = subprocess.run(
            [sys.executable, "-c", code],
            env={**os.environ, "PYTHONHASHSEED": seed},
            capture_output=True, text=True, check=True,
        )
        outputs.append(result.stdout.splitlines())
    assert outputs[0][-1] == outputs[1][-1]
    assert outputs[0][0] == "downloaded"
    assert "downloaded" not in outputs[1]


def test_url_extension_fallback_preserves_query_and_fragment(tmp_path, monkeypatch):
    from urllib.error import HTTPError

    calls = []

    def download(url, target):
        calls.append(url)
        if len(calls) == 1:
            raise HTTPError(url, 404, "Not Found", {}, None)
        Path(target).write_bytes(b"downloaded audio")

    monkeypatch.setattr(audio.urllib.request, "urlretrieve", download)
    result = audio._resolve_audio_filename(
        "https://example.com/clip.mp3?token=example#part", tmp_path,
    )
    assert result.read_bytes() == b"downloaded audio"
    assert calls == [
        "https://example.com/clip.mp3?token=example#part",
        "https://example.com/clip.MP3?token=example#part",
    ]


@pytest.mark.parametrize("url", [
    "https://[invalid/clip.mp3",
    "https://example.com：443/clip.mp3",
])
def test_malformed_url_is_reported_as_audio_validation_error(tmp_path, url):
    with pytest.raises(audio.AudioValidationError, match="Invalid audio URL"):
        audio._resolve_audio_filename(url, tmp_path)


def test_malformed_url_records_unresolved_hof_timing(tmp_path):
    from app.kmb_hof.hof_builder import _audio_seconds
    from app.kmb_hof.models import StopRecord

    stop = StopRecord("S1", name_en="Test", audio_tc="https://[invalid/clip.mp3")
    unresolved = []
    assert _audio_seconds(stop, tmp_path, unresolved) == (0, 0, 0)
    assert len(unresolved) == 1
    assert unresolved[0].field_name == "ChiSeconds"
    assert "Invalid audio URL" in unresolved[0].reason


def test_unrelated_downloads_can_run_concurrently(tmp_path, monkeypatch):
    ready = Barrier(2)

    def download(url, target):
        ready.wait(timeout=5)
        Path(target).write_bytes(url.encode())

    monkeypatch.setattr(audio.urllib.request, "urlretrieve", download)
    urls = ("https://example.com/one.mp3", "https://example.com/two.mp3")
    with ThreadPoolExecutor(max_workers=2) as pool:
        paths = list(pool.map(lambda url: audio._resolve_audio_filename(url, tmp_path), urls))
    assert [p.read_bytes() for p in paths] == [url.encode() for url in urls]


def test_failed_download_is_not_reused(tmp_path, monkeypatch, isolated_cache):
    def interrupted(url, target):
        Path(target).write_bytes(b"incomplete")
        raise OSError("connection dropped")

    monkeypatch.setattr(audio.urllib.request, "urlretrieve", interrupted)
    with pytest.raises(audio.AudioValidationError, match="connection dropped"):
        audio._resolve_audio_filename("https://example.com/broken.mp3", tmp_path)
    assert not list(isolated_cache.rglob("*.*"))

    monkeypatch.setattr(
        audio.urllib.request, "urlretrieve",
        lambda url, target: Path(target).write_bytes(b"complete"),
    )
    result = audio._resolve_audio_filename("https://example.com/broken.mp3", tmp_path)
    assert result.read_bytes() == b"complete"


def test_decoded_clip_is_reused_without_ffmpeg(monkeypatch):
    source = FIXTURES / "audio_canton.mp3"
    first, duration = audio._load_audio_segment(source)
    assert first is not None

    def no_process(*args, **kwargs):
        raise AssertionError("cached clips must not launch FFmpeg or ffprobe")

    monkeypatch.setattr(subprocess, "Popen", no_process)
    second, cached_duration = audio._load_audio_segment(source)
    assert second is not None
    assert cached_duration == duration
    assert second.raw_data == first.raw_data
    assert (second.frame_rate, second.channels, second.sample_width) == (
        first.frame_rate, first.channels, first.sample_width,
    )


def test_decoded_cache_survives_app_restart():
    code = """
import hashlib
import os
import subprocess
from pathlib import Path
from app.kmb_hof import audio

if os.environ.get('BLOCK_FFMPEG'):
    def no_process(*args, **kwargs):
        raise AssertionError('cached clips must survive restart without FFmpeg')
    subprocess.Popen = no_process
segment, duration = audio._load_audio_segment(Path('tests/fixtures/audio_canton.mp3'))
assert segment is not None
print(duration, hashlib.sha256(segment.raw_data).hexdigest())
"""
    outputs = []
    for block_ffmpeg in ("", "1"):
        result = subprocess.run(
            [sys.executable, "-c", code],
            env={**os.environ, "BLOCK_FFMPEG": block_ffmpeg},
            cwd=Path(__file__).resolve().parents[1],
            capture_output=True, text=True, check=True,
        )
        outputs.append(result.stdout)
    assert outputs[0] == outputs[1]


def test_changed_source_invalidates_decoded_cache(tmp_path):
    source = tmp_path / "clip.mp3"
    shutil.copyfile(FIXTURES / "audio_canton.mp3", source)
    first, first_duration = audio._load_audio_segment(source)
    shutil.copyfile(FIXTURES / "audio_english.mp3", source)
    second, second_duration = audio._load_audio_segment(source)
    assert first is not None and second is not None
    assert first_duration == pytest.approx(1.5, abs=0.05)
    assert second_duration == pytest.approx(2.3, abs=0.05)
    assert first.raw_data != second.raw_data


def test_corrupt_decoded_cache_is_rebuilt(isolated_cache):
    source = FIXTURES / "audio_canton.mp3"
    first, duration = audio._load_audio_segment(source)
    cached = list(isolated_cache.rglob("*.wav"))
    assert len(cached) == 1
    cached[0].write_bytes(b"broken wav")
    second, cached_duration = audio._load_audio_segment(source)
    assert second is not None and first is not None
    assert cached_duration == duration
    assert second.raw_data == first.raw_data
    assert AudioSegment.from_wav(cached[0]).raw_data == first.raw_data


def test_truncated_decoded_cache_is_rebuilt(isolated_cache):
    source = FIXTURES / "audio_canton.mp3"
    first, duration = audio._load_audio_segment(source)
    cached, = isolated_cache.rglob("*.wav")
    payload = cached.read_bytes()
    cached.write_bytes(payload[:len(payload) // 2])
    second, cached_duration = audio._load_audio_segment(source)
    assert second is not None
    assert cached_duration == duration
    assert second.raw_data == first.raw_data


def test_unwritable_decode_cache_does_not_hide_valid_audio(tmp_path, monkeypatch):
    blocked = tmp_path / "not-a-directory"
    blocked.write_text("occupied")
    monkeypatch.setenv("KMB_HOF_AUDIO_CACHE", str(blocked))
    segment, duration = audio._load_audio_segment(FIXTURES / "audio_canton.mp3")
    assert segment is not None
    assert duration == pytest.approx(1.5, abs=0.05)


def test_concurrent_reads_only_decode_source_once(monkeypatch):
    original = AudioSegment.from_file
    decodes = []

    def recording_decode(file, *args, **kwargs):
        if str(file).endswith(".mp3"):
            decodes.append(str(file))
        return original(file, *args, **kwargs)

    monkeypatch.setattr(AudioSegment, "from_file", recording_decode)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(audio._load_audio_segment, [FIXTURES / "audio_canton.mp3"] * 2))
    assert all(segment is not None for segment, _ in results)
    assert results[0][0].raw_data == results[1][0].raw_data
    assert len(decodes) == 1


def test_assembly_reuses_timing_reads_and_preserves_output(tmp_path, monkeypatch):
    names = ("audio_canton.mp3", "audio_english.mp3", "audio_mandarin.mp3")
    with monkeypatch.context() as direct:
        direct.setattr(audio, "_load_cached_segment", lambda path: AudioSegment.from_file(str(path)))
        uncached = audio.assemble_audio(*names, FIXTURES, target_path=tmp_path / "uncached.wav")
    for name in names:
        assert audio._load_audio_segment(FIXTURES / name)[0] is not None

    def no_process(*args, **kwargs):
        raise AssertionError("generation should reuse the clips read for HOF timing")

    monkeypatch.setattr(subprocess, "Popen", no_process)
    result = audio.assemble_audio(*names, FIXTURES, target_path=tmp_path / "announcement.wav")
    assert result.status == "complete"
    assert result.cantonese_duration_sec == pytest.approx(1.5, abs=0.05)
    assert result.english_duration_sec == pytest.approx(2.3, abs=0.05)
    assert result.mandarin_duration_sec == pytest.approx(1.8, abs=0.05)
    combined = AudioSegment.from_wav(result.output_path)
    assert len(combined) == 11800
    assert result.output_path.read_bytes() == uncached.output_path.read_bytes()
