"""Tests for audio assembly."""

import shutil
import tempfile
from pathlib import Path

import pytest
from pydub import AudioSegment

from app.kmb_hof.audio import (
    AudioAssemblyError,
    AudioValidationError,
    _check_ffmpeg_available,
    _load_audio_segment,
    _resolve_audio_filename,
    assemble_audio,
)


# Test fixtures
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


def test_check_ffmpeg_available():
    """Test FFmpeg availability check."""
    # FFmpeg should be available in CI and dev environments
    result = _check_ffmpeg_available()
    
    # This should pass if FFmpeg is on PATH
    assert isinstance(result, bool)
    
    # If FFmpeg is available, verify it's the real FFmpeg
    if result:
        assert shutil.which("ffmpeg") is not None


def test_check_ffmpeg_unavailable(monkeypatch):
    """Test FFmpeg unavailable error path."""
    # Mock shutil.which to return None
    monkeypatch.setattr("shutil.which", lambda x: None)
    
    result = _check_ffmpeg_available()
    assert result is False


def test_resolve_audio_filename_empty():
    """Test empty filename returns None."""
    audio_root = Path("/tmp/audio")
    result = _resolve_audio_filename("", audio_root)
    assert result is None


def test_resolve_audio_filename_whitespace():
    """Test whitespace-only filename returns None."""
    audio_root = Path("/tmp/audio")
    result = _resolve_audio_filename("   ", audio_root)
    assert result is None


def test_resolve_audio_filename_relative():
    """Test relative filename resolved beneath root."""
    audio_root = Path("/tmp/audio")
    result = _resolve_audio_filename("stops/central.mp3", audio_root)
    
    assert result is not None
    assert result == audio_root / "stops" / "central.mp3"


def test_resolve_audio_filename_absolute():
    """Test absolute path rejected."""
    audio_root = Path("/tmp/audio")
    
    with pytest.raises(AudioValidationError, match="Absolute path not allowed"):
        _resolve_audio_filename("/etc/passwd", audio_root)


def test_resolve_audio_filename_url_http(isolated_audio_cache):
    """Test HTTP URL downloads to temp cache (mocked)."""
    import unittest.mock
    audio_root = Path("/tmp/audio")
    
    # Mock the URL retrieval to avoid actual network call
    with unittest.mock.patch('app.kmb_hof.audio.urllib.request.urlretrieve') as mock_retrieve:
        url = "http://example.com/audio.mp3"
        
        # Mock the retrieval to create an empty file
        def mock_retrieve_fn(url_param, path):
            Path(path).touch()
        mock_retrieve.side_effect = mock_retrieve_fn
        
        result = _resolve_audio_filename(url, audio_root)
        
        # Verify the result is a path and the mock was called
        assert result is not None
        assert result.exists()
        assert mock_retrieve.called
        assert result.parent == isolated_audio_cache / "downloads"
        assert result.suffix == ".mp3"
        
        # Cleanup
        result.unlink(missing_ok=True)


def test_resolve_audio_filename_url_https(isolated_audio_cache):
    """Test HTTPS URL downloads to temp cache (mocked)."""
    import unittest.mock
    audio_root = Path("/tmp/audio")
    
    # Mock the URL retrieval to avoid actual network call
    with unittest.mock.patch('app.kmb_hof.audio.urllib.request.urlretrieve') as mock_retrieve:
        url = "https://example.com/audio.mp3"
        
        # Mock the retrieval to create an empty file
        def mock_retrieve_fn(url_param, path):
            Path(path).touch()
        mock_retrieve.side_effect = mock_retrieve_fn
        
        result = _resolve_audio_filename(url, audio_root)
        
        # Verify the result is a path and the mock was called
        assert result is not None
        assert result.exists()
        assert mock_retrieve.called
        assert result.parent == isolated_audio_cache / "downloads"
        assert result.suffix == ".mp3"
        
        # Cleanup
        result.unlink(missing_ok=True)


def test_resolve_audio_filename_escapes_root():
    """Test path escaping root rejected."""
    audio_root = Path("/tmp/audio")
    
    with pytest.raises(AudioValidationError, match="Path escapes audio root"):
        _resolve_audio_filename("../../../etc/passwd", audio_root)


def test_load_audio_segment_none():
    """Test None path returns None segment and zero duration."""
    segment, duration = _load_audio_segment(None)
    
    assert segment is None
    assert duration == 0.0


def test_load_audio_segment_nonexistent():
    """Test nonexistent file returns None segment."""
    path = Path("/tmp/nonexistent_audio_file.mp3")
    segment, duration = _load_audio_segment(path)
    
    assert segment is None
    assert duration == 0.0


def test_load_audio_segment_valid():
    """Test valid audio file loads successfully."""
    path = FIXTURES_DIR / AUDIO_CANTON
    segment, duration = _load_audio_segment(path)
    
    assert segment is not None
    assert isinstance(segment, AudioSegment)
    assert duration > 0.0
    # Fixture is 1500ms
    assert 1.4 < duration < 1.6


def test_load_audio_segment_corrupt():
    """Test corrupt audio file returns None."""
    path = FIXTURES_DIR / AUDIO_CORRUPT
    segment, duration = _load_audio_segment(path)
    
    assert segment is None
    assert duration == 0.0


def test_assemble_audio_no_ffmpeg(monkeypatch):
    """Test assemble_audio raises error when FFmpeg unavailable."""
    monkeypatch.setattr("shutil.which", lambda x: None)
    
    with tempfile.TemporaryDirectory() as tmpdir:
        audio_root = Path(tmpdir)
        output_dir = Path(tmpdir) / "output"
        
        with pytest.raises(AudioValidationError, match="FFmpeg not found"):
            assemble_audio(
                "canton.mp3",
                "english.mp3",
                "mandarin.mp3",
                audio_root,
                target_path=output_dir / "Test Stop.wav",
            )


def test_assemble_audio_complete():
    """Test complete audio assembly with all files present."""
    with tempfile.TemporaryDirectory() as tmpdir:
        audio_root = FIXTURES_DIR
        output_dir = Path(tmpdir) / "output"
        
        result = assemble_audio(
            AUDIO_CANTON,
            AUDIO_ENGLISH,
            AUDIO_MANDARIN,
            audio_root,
            target_path=output_dir / "Test Stop.wav",
        )
        
        assert result.status == "complete"
        assert result.output_path == output_dir / "Test Stop.wav"
        assert result.output_path.exists()
        
        # Check durations match fixtures (approximately)
        assert 1.4 < result.cantonese_duration_sec < 1.6  # 1500ms
        assert 2.2 < result.english_duration_sec < 2.4    # 2300ms
        assert 1.7 < result.mandarin_duration_sec < 1.9   # 1800ms
        
        assert result.missing_files == ()
        
        # Verify output is valid WAV
        output_seg = AudioSegment.from_wav(str(result.output_path))
        assert output_seg is not None
        assert len(output_seg) > 0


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


def test_assemble_audio_duration_calculation():
    """Test assembled audio has correct total duration."""
    with tempfile.TemporaryDirectory() as tmpdir:
        audio_root = FIXTURES_DIR
        output_dir = Path(tmpdir) / "output"
        
        result = assemble_audio(
            AUDIO_CANTON,
            AUDIO_ENGLISH,
            AUDIO_MANDARIN,
            audio_root,
            target_path=output_dir / "Duration Test.wav",
        )
        
        # Load output and verify duration
        output_seg = AudioSegment.from_wav(str(result.output_path))
        total_ms = len(output_seg)
        
        # 1000ms lead + 3000ms CHI + 1000ms ENG lead + 4000ms ENG
        # + 1000ms PTH lead + 1800ms PTH.
        # CHI/ENG include fractional-second rounding and one extra second.

        # Allow some tolerance for encoding/decoding
        assert 11700 < total_ms < 11900


def test_assemble_audio_missing_cantonese():
    """Test assembly with missing Cantonese file inserts silence."""
    with tempfile.TemporaryDirectory() as tmpdir:
        audio_root = FIXTURES_DIR
        output_dir = Path(tmpdir) / "output"
        
        result = assemble_audio(
            "nonexistent_canton.mp3",  # Missing
            AUDIO_ENGLISH,
            AUDIO_MANDARIN,
            audio_root,
            target_path=output_dir / "Missing Canton.wav",
        )
        
        assert result.status == "partial"
        assert result.cantonese_duration_sec == 0.0
        assert "nonexistent_canton.mp3" in result.missing_files
        assert result.output_path.exists()


def test_assemble_audio_missing_english():
    """Test assembly with missing English file inserts silence."""
    with tempfile.TemporaryDirectory() as tmpdir:
        audio_root = FIXTURES_DIR
        output_dir = Path(tmpdir) / "output"
        
        result = assemble_audio(
            AUDIO_CANTON,
            "nonexistent_english.mp3",  # Missing
            AUDIO_MANDARIN,
            audio_root,
            target_path=output_dir / "Missing English.wav",
        )
        
        assert result.status == "partial"
        assert result.english_duration_sec == 0.0
        assert "nonexistent_english.mp3" in result.missing_files


def test_assemble_audio_missing_mandarin():
    """Test assembly with missing Mandarin file inserts silence."""
    with tempfile.TemporaryDirectory() as tmpdir:
        audio_root = FIXTURES_DIR
        output_dir = Path(tmpdir) / "output"
        
        result = assemble_audio(
            AUDIO_CANTON,
            AUDIO_ENGLISH,
            "nonexistent_mandarin.mp3",  # Missing
            audio_root,
            target_path=output_dir / "Missing Mandarin.wav",
        )
        
        assert result.status == "partial"
        assert result.mandarin_duration_sec == 0.0
        assert "nonexistent_mandarin.mp3" in result.missing_files


def test_assemble_audio_multiple_missing():
    """Test assembly with multiple missing files."""
    with tempfile.TemporaryDirectory() as tmpdir:
        audio_root = FIXTURES_DIR
        output_dir = Path(tmpdir) / "output"
        
        result = assemble_audio(
            "missing_canton.mp3",
            "missing_english.mp3",
            AUDIO_MANDARIN,
            audio_root,
            target_path=output_dir / "Two Missing.wav",
        )
        
        assert result.status == "partial"
        assert result.cantonese_duration_sec == 0.0
        assert result.english_duration_sec == 0.0
        assert len(result.missing_files) == 2
        assert "missing_canton.mp3" in result.missing_files
        assert "missing_english.mp3" in result.missing_files


def test_assemble_audio_empty_filenames():
    """Test assembly with empty filenames treated as missing."""
    with tempfile.TemporaryDirectory() as tmpdir:
        audio_root = FIXTURES_DIR
        output_dir = Path(tmpdir) / "output"
        
        result = assemble_audio(
            "",  # Empty
            AUDIO_ENGLISH,
            "  ",  # Whitespace
            audio_root,
            target_path=output_dir / "Empty Names.wav",
        )
        
        # Empty filenames are not errors, just treated as missing
        assert result.status == "complete"  # No files in missing_files
        assert result.cantonese_duration_sec == 0.0
        assert result.mandarin_duration_sec == 0.0
        assert result.missing_files == ()  # Empty names don't go in missing


def test_assemble_audio_corrupt_file():
    """Test assembly with corrupt file treated as missing."""
    with tempfile.TemporaryDirectory() as tmpdir:
        audio_root = FIXTURES_DIR
        output_dir = Path(tmpdir) / "output"
        
        result = assemble_audio(
            AUDIO_CORRUPT,  # Corrupt
            AUDIO_ENGLISH,
            AUDIO_MANDARIN,
            audio_root,
            target_path=output_dir / "Corrupt Canton.wav",
        )
        
        assert result.status == "partial"
        assert result.cantonese_duration_sec == 0.0
        assert AUDIO_CORRUPT in result.missing_files


def test_assemble_audio_subdirectory():
    """Test assembly with files in subdirectory."""
    with tempfile.TemporaryDirectory() as tmpdir:
        audio_root = Path(tmpdir)
        subdir = audio_root / "stops"
        subdir.mkdir()
        
        # Copy fixtures to subdirectory
        import shutil as sh
        sh.copy(FIXTURES_DIR / AUDIO_CANTON, subdir / "canton.mp3")
        sh.copy(FIXTURES_DIR / AUDIO_ENGLISH, subdir / "english.mp3")
        sh.copy(FIXTURES_DIR / AUDIO_MANDARIN, subdir / "mandarin.mp3")
        
        output_dir = Path(tmpdir) / "output"
        
        result = assemble_audio(
            "stops/canton.mp3",
            "stops/english.mp3",
            "stops/mandarin.mp3",
            audio_root,
            target_path=output_dir / "Subdir Test.wav",
        )
        
        assert result.status == "complete"
        assert result.output_path.exists()


def test_assemble_audio_absolute_path_rejected():
    """Test absolute path in workbook filename rejected."""
    with tempfile.TemporaryDirectory() as tmpdir:
        audio_root = Path(tmpdir)
        output_dir = Path(tmpdir) / "output"
        
        with pytest.raises(AudioValidationError, match="Absolute path not allowed"):
            assemble_audio(
                "/tmp/canton.mp3",  # Absolute
                AUDIO_ENGLISH,
                AUDIO_MANDARIN,
                audio_root,
                target_path=output_dir / "Absolute Path.wav",
            )


def test_assemble_audio_url_accepted():
    """Test URL in workbook filename is downloaded (mocked)."""
    import unittest.mock
    with tempfile.TemporaryDirectory() as tmpdir:
        audio_root = FIXTURES_DIR  # Use existing fixtures
        output_dir = Path(tmpdir) / "output"
        
        # Mock URL retrieval to return a valid audio file
        with unittest.mock.patch('app.kmb_hof.audio.urllib.request.urlretrieve') as mock_retrieve:
            import tempfile as tmp
            temp_cache_dir = Path(tmp.gettempdir()) / "kmb_hof_audio_cache"
            temp_cache_dir.mkdir(parents=True, exist_ok=True)
            
            url = "http://example.com/canton.mp3"
            url_hash = str(abs(hash(url)))
            mock_audio_path = temp_cache_dir / f"audio_{url_hash}.mp3"
            
            def mock_retrieve_fn(url_param, path):
                # Copy a valid audio fixture
                shutil.copy(audio_root / AUDIO_CANTON, path)
            mock_retrieve.side_effect = mock_retrieve_fn
            
            result = assemble_audio(
                url,  # URL
                AUDIO_ENGLISH,
                AUDIO_MANDARIN,
                audio_root,
                target_path=output_dir / "URL Test.wav",
            )
            
            assert result.status == "complete"
            assert result.output_path.exists()
            
            # Cleanup
            mock_audio_path.unlink(missing_ok=True)


def test_assemble_audio_traversal_rejected():
    """Test path traversal rejected."""
    with tempfile.TemporaryDirectory() as tmpdir:
        audio_root = Path(tmpdir)
        output_dir = Path(tmpdir) / "output"
        
        with pytest.raises(AudioValidationError, match="Path escapes audio root"):
            assemble_audio(
                "../../../etc/passwd",  # Traversal
                AUDIO_ENGLISH,
                AUDIO_MANDARIN,
                audio_root,
                target_path=output_dir / "Traversal Test.wav",
            )


def test_assemble_audio_creates_output_dir():
    """Test output directory created if missing."""
    with tempfile.TemporaryDirectory() as tmpdir:
        audio_root = FIXTURES_DIR
        output_dir = Path(tmpdir) / "nested" / "output" / "dir"
        
        result = assemble_audio(
            AUDIO_CANTON,
            AUDIO_ENGLISH,
            AUDIO_MANDARIN,
            audio_root,
            target_path=output_dir / "Nested Output.wav",
        )
        
        assert output_dir.exists()
        assert result.output_path.exists()


def test_assemble_audio_preserves_source_duration_metadata():
    """Padding does not change the reported source clip durations."""
    with tempfile.TemporaryDirectory() as tmpdir:
        audio_root = FIXTURES_DIR
        output_dir = Path(tmpdir) / "output"
        
        result = assemble_audio(
            AUDIO_CANTON,
            AUDIO_ENGLISH,
            AUDIO_MANDARIN,
            audio_root,
            target_path=output_dir / "Timing Test.wav",
        )
        
        assert result.cantonese_duration_sec == pytest.approx(1.5, abs=0.05)
        assert result.english_duration_sec == pytest.approx(2.3, abs=0.05)
        assert result.mandarin_duration_sec == pytest.approx(1.8, abs=0.05)


def test_assemble_audio_with_runtime_target_path():
    """Test audio assembly uses planner-provided target path."""
    with tempfile.TemporaryDirectory() as tmpdir:
        audio_root = FIXTURES_DIR
        project_root = Path(tmpdir)
        
        # Create runtime path structure
        target_path = (
            project_root / "GX7767Electronics" / "GX7767_GPSHoilun" / "Sound" / "Central Station.wav"
        )
        
        result = assemble_audio(
            AUDIO_CANTON,
            AUDIO_ENGLISH,
            AUDIO_MANDARIN,
            audio_root,
            target_path=target_path,
        )
        
        # Verify file was created at runtime path
        assert result.output_path == target_path
        assert target_path.exists()
        assert result.status == "complete"


def test_assemble_audio_with_runtime_target_path_tilde_marker():
    """Test audio assembly preserves ~ marker in runtime path."""
    with tempfile.TemporaryDirectory() as tmpdir:
        audio_root = FIXTURES_DIR
        project_root = Path(tmpdir)
        
        # Welcome message with ~ marker
        target_path = (
            project_root / "GX7767Electronics" / "GX7767_GPSHoilun" / "Sound" / "~31_SL.wav"
        )
        
        result = assemble_audio(
            AUDIO_CANTON,
            AUDIO_ENGLISH,
            AUDIO_MANDARIN,
            audio_root,
            target_path=target_path,
        )
        
        # Verify file was created with ~ marker preserved
        assert result.output_path == target_path
        assert target_path.exists()
        assert target_path.name == "~31_SL.wav"


def test_assemble_audio_with_runtime_target_path_hash_marker():
    """Test audio assembly preserves # marker in runtime path."""
    with tempfile.TemporaryDirectory() as tmpdir:
        audio_root = FIXTURES_DIR
        project_root = Path(tmpdir)
        
        # Thank-you message with # marker
        target_path = (
            project_root / "GX7767Electronics" / "GX7767_GPSHoilun" / "Sound" / "#31_SL.wav"
        )
        
        result = assemble_audio(
            AUDIO_CANTON,
            AUDIO_ENGLISH,
            AUDIO_MANDARIN,
            audio_root,
            target_path=target_path,
        )
        
        # Verify file was created with # marker preserved
        assert result.output_path == target_path
        assert target_path.exists()
        assert target_path.name == "#31_SL.wav"
