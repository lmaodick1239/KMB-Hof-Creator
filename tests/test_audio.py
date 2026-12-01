"""Tests for audio assembly."""

import shutil
from pathlib import Path
from unittest.mock import patch

import pytest
from pydub import AudioSegment

from app.kmb_hof.audio import (
    AudioValidationError,
    _check_ffmpeg_available,
    _load_audio_segment,
    _resolve_audio_filename,
    assemble_audio,
)


FIXTURES_DIR = Path(__file__).parent / "fixtures"
AUDIO_CANTON = "audio_canton.mp3"
AUDIO_ENGLISH = "audio_english.mp3"
AUDIO_MANDARIN = "audio_mandarin.mp3"
AUDIO_CORRUPT = "audio_corrupt.mp3"


@pytest.fixture(autouse=True)
def isolated_audio_cache(tmp_path, monkeypatch):
    cache = tmp_path / "cache"
    monkeypatch.setenv("KMB_HOF_AUDIO_CACHE", str(cache))
    return cache


def test_ffmpeg_availability_guards_assembly(tmp_path, monkeypatch):
    result = _check_ffmpeg_available()
    assert isinstance(result, bool)
    if result:
        assert shutil.which("ffmpeg") is not None

    monkeypatch.setattr("shutil.which", lambda x: None)
    assert _check_ffmpeg_available() is False
    with pytest.raises(AudioValidationError, match="FFmpeg not found"):
        assemble_audio(
            "canton.mp3", "english.mp3", "mandarin.mp3", tmp_path,
            target_path=tmp_path / "output" / "Test Stop.wav",
        )


def test_resolve_local_audio_names():
    audio_root = Path("/tmp/audio")
    assert _resolve_audio_filename("", audio_root) is None
    assert _resolve_audio_filename("   ", audio_root) is None
    result = _resolve_audio_filename("stops/central.mp3", audio_root)
    assert result is not None
    assert result == audio_root / "stops" / "central.mp3"


def test_unsafe_local_names_are_rejected_before_loading(tmp_path):
    for filename, message in (
        ("/etc/passwd", "Absolute path not allowed"),
        ("../../../etc/passwd", "Path escapes audio root"),
    ):
        with pytest.raises(AudioValidationError, match=message):
            _resolve_audio_filename(filename, Path("/tmp/audio"))

    for filename, message, output_name in (
        ("/tmp/canton.mp3", "Absolute path not allowed", "Absolute Path.wav"),
        ("../../../etc/passwd", "Path escapes audio root", "Traversal Test.wav"),
    ):
        with pytest.raises(AudioValidationError, match=message):
            assemble_audio(
                filename, AUDIO_ENGLISH, AUDIO_MANDARIN, tmp_path,
                target_path=tmp_path / "output" / output_name,
            )


def test_http_and_https_download_into_isolated_cache(isolated_audio_cache):
    def download(url, path):
        Path(path).touch()

    with patch("app.kmb_hof.audio.urllib.request.urlretrieve", side_effect=download) as retrieve:
        for url in ("http://example.com/audio.mp3", "https://example.com/audio.mp3"):
            retrieve.reset_mock()
            result = _resolve_audio_filename(url, Path("/tmp/audio"))
            assert result is not None
            assert result.exists()
            assert retrieve.called
            assert result.parent == isolated_audio_cache / "downloads"
            assert result.suffix == ".mp3"
            result.unlink(missing_ok=True)


def test_load_audio_segment_distinguishes_valid_and_unavailable_clips():
    for path in (None, Path("/tmp/nonexistent_audio_file.mp3"), FIXTURES_DIR / AUDIO_CORRUPT):
        segment, duration = _load_audio_segment(path)
        assert segment is None
        assert duration == 0.0

    segment, duration = _load_audio_segment(FIXTURES_DIR / AUDIO_CANTON)
    assert segment is not None
    assert isinstance(segment, AudioSegment)
    assert duration > 0.0
    assert 1.4 < duration < 1.6  # Fixture is 1500ms.


def test_complete_assembly_creates_output_and_preserves_source_timing(tmp_path):
    output_dir = tmp_path / "nested" / "output" / "dir"
    result = assemble_audio(
        AUDIO_CANTON, AUDIO_ENGLISH, AUDIO_MANDARIN, FIXTURES_DIR,
        target_path=output_dir / "Test Stop.wav",
    )
    assert result.status == "complete"
    assert result.output_path == output_dir / "Test Stop.wav"
    assert output_dir.exists()
    assert result.output_path.exists()
    assert 1.4 < result.cantonese_duration_sec < 1.6
    assert 2.2 < result.english_duration_sec < 2.4
    assert 1.7 < result.mandarin_duration_sec < 1.9
    assert result.cantonese_duration_sec == pytest.approx(1.5, abs=0.05)
    assert result.english_duration_sec == pytest.approx(2.3, abs=0.05)
    assert result.mandarin_duration_sec == pytest.approx(1.8, abs=0.05)
    assert result.missing_files == ()

    output_seg = AudioSegment.from_wav(str(result.output_path))
    assert output_seg is not None
    assert len(output_seg) > 0
    # 1000ms lead + 3000ms CHI + 1000ms ENG lead + 4000ms ENG
    # + 1000ms PTH lead + 1800ms PTH; CHI/ENG include rounding and a gap.
    assert 11700 < len(output_seg) < 11900


@pytest.mark.parametrize(
    ("canton_ms", "canton_slot_ms"),
    [(0, 1000), (400, 2000), (1500, 3000), (1999, 3000),
     (2000, 3000), (2001, 4000)],
)
def test_language_padding_preserves_rounding_and_one_second_gap(
    tmp_path, canton_ms, canton_slot_ms
):
    from pydub.generators import Sine

    for language, duration in (("tc", canton_ms), ("en", 2300), ("pth", 1800)):
        Sine(440).to_audio_segment(duration=duration).export(
            str(tmp_path / f"{language}.wav"), format="wav"
        )
    result = assemble_audio(
        "tc.wav", "en.wav", "pth.wav", tmp_path,
        target_path=tmp_path / "combined.wav",
    )
    audio = AudioSegment.from_wav(str(result.output_path))
    english_start = 2000 + canton_slot_ms
    mandarin_start = english_start + 5000

    assert len(audio) == mandarin_start + 1800
    # Allow one millisecond for sample-rate conversion at segment joins.
    assert audio[:999].rms == 0
    if canton_ms:
        assert audio[1000:1000 + min(canton_ms, 100)].rms > 0
    assert audio[1001 + canton_ms:english_start - 1].rms == 0
    assert english_start - (1000 + canton_ms) >= 1000
    assert audio[english_start:english_start + 100].rms > 0
    assert audio[english_start + 2301:mandarin_start - 1].rms == 0
    assert audio[mandarin_start:mandarin_start + 100].rms > 0
    assert audio[-100:].rms > 0


@pytest.mark.parametrize(
    ("english_file", "expected_ms", "status", "missing_files"),
    [
        ("empty.wav", 8800, "complete", ()),
        ("", 7800, "complete", ()),
        ("missing.wav", 7800, "partial", ("missing.wav",)),
        ("corrupt.wav", 7800, "partial", ("corrupt.wav",)),
    ],
)
def test_english_head_padding_depends_on_clip_availability(
    tmp_path, english_file, expected_ms, status, missing_files
):
    from pydub.generators import Sine

    for language, duration in (("tc", 1500), ("empty", 0), ("pth", 1800)):
        Sine(440).to_audio_segment(duration=duration).export(
            str(tmp_path / f"{language}.wav"), format="wav"
        )
    (tmp_path / "corrupt.wav").write_bytes(b"invalid audio")
    result = assemble_audio(
        "tc.wav", english_file, "pth.wav", tmp_path,
        target_path=tmp_path / "combined.wav",
    )
    audio = AudioSegment.from_wav(str(result.output_path))

    assert len(audio) == expected_ms
    assert audio[2501:expected_ms - 1801].rms == 0
    assert audio[expected_ms - 1800:expected_ms - 1700].rms > 0
    assert result.english_duration_sec == 0.0
    assert result.status == status
    assert result.missing_files == missing_files


def test_missing_languages_produce_partial_output_with_zero_source_duration(tmp_path):
    names = (AUDIO_CANTON, AUDIO_ENGLISH, AUDIO_MANDARIN)
    for index, missing_name, duration_field, output_name in (
        (0, "nonexistent_canton.mp3", "cantonese_duration_sec", "Missing Canton.wav"),
        (1, "nonexistent_english.mp3", "english_duration_sec", "Missing English.wav"),
        (2, "nonexistent_mandarin.mp3", "mandarin_duration_sec", "Missing Mandarin.wav"),
    ):
        inputs = list(names)
        inputs[index] = missing_name
        result = assemble_audio(
            *inputs, FIXTURES_DIR, target_path=tmp_path / "output" / output_name,
        )
        assert result.status == "partial"
        assert getattr(result, duration_field) == 0.0
        assert missing_name in result.missing_files
        assert result.output_path.exists()


def test_unavailable_files_are_reported_but_omitted_names_are_not(tmp_path):
    result = assemble_audio(
        "missing_canton.mp3", "missing_english.mp3", AUDIO_MANDARIN, FIXTURES_DIR,
        target_path=tmp_path / "Two Missing.wav",
    )
    assert result.status == "partial"
    assert result.cantonese_duration_sec == 0.0
    assert result.english_duration_sec == 0.0
    assert len(result.missing_files) == 2
    assert "missing_canton.mp3" in result.missing_files
    assert "missing_english.mp3" in result.missing_files

    result = assemble_audio(
        "", AUDIO_ENGLISH, "  ", FIXTURES_DIR,
        target_path=tmp_path / "Empty Names.wav",
    )
    assert result.status == "complete"
    assert result.cantonese_duration_sec == 0.0
    assert result.mandarin_duration_sec == 0.0
    assert result.missing_files == ()

    result = assemble_audio(
        AUDIO_CORRUPT, AUDIO_ENGLISH, AUDIO_MANDARIN, FIXTURES_DIR,
        target_path=tmp_path / "Corrupt Canton.wav",
    )
    assert result.status == "partial"
    assert result.cantonese_duration_sec == 0.0
    assert AUDIO_CORRUPT in result.missing_files


def test_assemble_audio_subdirectory(tmp_path):
    subdir = tmp_path / "stops"
    subdir.mkdir()
    for source, name in (
        (AUDIO_CANTON, "canton.mp3"),
        (AUDIO_ENGLISH, "english.mp3"),
        (AUDIO_MANDARIN, "mandarin.mp3"),
    ):
        shutil.copy(FIXTURES_DIR / source, subdir / name)

    result = assemble_audio(
        "stops/canton.mp3", "stops/english.mp3", "stops/mandarin.mp3", tmp_path,
        target_path=tmp_path / "output" / "Subdir Test.wav",
    )
    assert result.status == "complete"
    assert result.output_path.exists()


def test_assemble_audio_downloaded_source(tmp_path):
    def download(url, path):
        shutil.copy(FIXTURES_DIR / AUDIO_CANTON, path)

    with patch("app.kmb_hof.audio.urllib.request.urlretrieve", side_effect=download):
        result = assemble_audio(
            "http://example.com/canton.mp3", AUDIO_ENGLISH, AUDIO_MANDARIN, FIXTURES_DIR,
            target_path=tmp_path / "output" / "URL Test.wav",
        )
    assert result.status == "complete"
    assert result.output_path.exists()


def test_runtime_target_paths_preserve_station_and_message_names(tmp_path):
    sound_dir = tmp_path / "GX7767Electronics" / "GX7767_GPSHoilun" / "Sound"
    for name in ("Central Station.wav", "~31_SL.wav", "#31_SL.wav"):
        target_path = sound_dir / name
        result = assemble_audio(
            AUDIO_CANTON, AUDIO_ENGLISH, AUDIO_MANDARIN, FIXTURES_DIR,
            target_path=target_path,
        )
        assert result.output_path == target_path
        assert target_path.exists()
        assert result.status == "complete"
        assert target_path.name == name
