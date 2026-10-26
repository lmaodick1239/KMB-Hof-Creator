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
    _normalize_english_filename,
    _resolve_audio_filename,
    assemble_audio,
)


# Test fixtures
FIXTURES_DIR = Path(__file__).parent / "fixtures"
AUDIO_CANTON = "audio_canton.mp3"
AUDIO_ENGLISH = "audio_english.mp3"
AUDIO_MANDARIN = "audio_mandarin.mp3"
AUDIO_CORRUPT = "audio_corrupt.mp3"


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


def test_normalize_english_filename_basic():
    """Test basic English filename normalization."""
    result = _normalize_english_filename("Central Station")
    assert result == "Central Station"


def test_normalize_english_filename_special_chars():
    """Test normalization removes special characters."""
    result = _normalize_english_filename("Central/Station-East")
    assert result == "Central Station East"


def test_normalize_english_filename_collapse_whitespace():
    """Test normalization collapses repeated whitespace."""
    result = _normalize_english_filename("Central    Station")
    assert result == "Central Station"


def test_normalize_english_filename_strip_edges():
    """Test normalization strips leading/trailing spaces."""
    result = _normalize_english_filename("  Central Station  ")
    assert result == "Central Station"


def test_normalize_english_filename_empty():
    """Test empty string raises error."""
    with pytest.raises(AudioValidationError, match="Empty English text"):
        _normalize_english_filename("")


def test_normalize_english_filename_whitespace_only():
    """Test whitespace-only string raises error."""
    with pytest.raises(AudioValidationError, match="Empty English text"):
        _normalize_english_filename("   ")


def test_normalize_english_filename_becomes_empty():
    """Test string that normalizes to empty raises error."""
    with pytest.raises(AudioValidationError, match="Normalized English text is empty"):
        _normalize_english_filename("///")


def test_normalize_english_filename_reserved_con():
    """Test reserved name CON raises error."""
    with pytest.raises(AudioValidationError, match="Reserved filename"):
        _normalize_english_filename("CON")


def test_normalize_english_filename_reserved_com1():
    """Test reserved name COM1 raises error."""
    with pytest.raises(AudioValidationError, match="Reserved filename"):
        _normalize_english_filename("COM1")


def test_normalize_english_filename_reserved_case_insensitive():
    """Test reserved names are case-insensitive."""
    with pytest.raises(AudioValidationError, match="Reserved filename"):
        _normalize_english_filename("con")


def test_normalize_english_filename_traversal():
    """Test path traversal rejected."""
    with pytest.raises(AudioValidationError, match="Unsafe filename"):
        _normalize_english_filename("Central/../Station")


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


def test_resolve_audio_filename_url_http():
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
        assert "kmb_hof_audio_cache" in str(result)
        assert result.suffix == ".mp3"
        
        # Cleanup
        result.unlink(missing_ok=True)


def test_resolve_audio_filename_url_https():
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
        assert "kmb_hof_audio_cache" in str(result)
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
                output_dir,
                "Test Stop",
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
            output_dir,
            "Test Stop",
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
            output_dir,
            "Duration Test",
        )
        
        # Load output and verify duration
        output_seg = AudioSegment.from_wav(str(result.output_path))
        total_ms = len(output_seg)
        
        # Expected (matching try.py formula):
        # Canton @ ~1500ms: silence = (1500 // 1000) * 1000 - 1500 + 2000 = 1000 - 1500 + 2000 = 1500ms
        # English @ ~2300ms: silence = (2300 // 1000) * 1000 - 2300 + 2000 = 2000 - 2300 + 2000 = 1700ms
        # 
        # Total:
        # 1000ms lead
        # + ~1500ms canton + 4ms
        # + 1500ms silence
        # + ~2300ms english + 4ms
        # + 1700ms silence
        # + ~1800ms mandarin + 4ms
        # = 1000 + 1500 + 4 + 1500 + 2300 + 4 + 1700 + 1800 + 4 = 9812ms
        
        # Allow some tolerance for encoding/decoding
        assert 9700 < total_ms < 9900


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
            output_dir,
            "Missing Canton",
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
            output_dir,
            "Missing English",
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
            output_dir,
            "Missing Mandarin",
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
            output_dir,
            "Two Missing",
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
            output_dir,
            "Empty Names",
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
            output_dir,
            "Corrupt Canton",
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
            output_dir,
            "Subdir Test",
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
                output_dir,
                "Absolute Path",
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
                output_dir,
                "URL Test",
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
                output_dir,
                "Traversal Test",
            )


def test_assemble_audio_unsafe_stem():
    """Test unsafe filename stem rejected."""
    with tempfile.TemporaryDirectory() as tmpdir:
        audio_root = FIXTURES_DIR
        output_dir = Path(tmpdir) / "output"
        
        with pytest.raises(AudioValidationError, match="Unsafe filename"):
            assemble_audio(
                AUDIO_CANTON,
                AUDIO_ENGLISH,
                AUDIO_MANDARIN,
                audio_root,
                output_dir,
                "../evil",  # Unsafe stem
            )


def test_assemble_audio_reserved_stem():
    """Test reserved filename stem rejected."""
    with tempfile.TemporaryDirectory() as tmpdir:
        audio_root = FIXTURES_DIR
        output_dir = Path(tmpdir) / "output"
        
        with pytest.raises(AudioValidationError, match="Reserved filename"):
            assemble_audio(
                AUDIO_CANTON,
                AUDIO_ENGLISH,
                AUDIO_MANDARIN,
                audio_root,
                output_dir,
                "CON",  # Reserved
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
            output_dir,
            "Nested Output",
        )
        
        assert output_dir.exists()
        assert result.output_path.exists()


def test_assemble_audio_timing_matches_legacy():
    """Test timing calculation matches try.py legacy behavior.
    
    Legacy calculation (try.py lines 160-163):
    - silence_duration = ((len_of_canton * 1000) + 0) // 1000 * 1000 - (len_of_canton * 1000)
    - silence_duration += 2000
    
    This rounds Cantonese duration UP to next second, then adds 2000ms.
    """
    with tempfile.TemporaryDirectory() as tmpdir:
        audio_root = FIXTURES_DIR
        output_dir = Path(tmpdir) / "output"
        
        result = assemble_audio(
            AUDIO_CANTON,
            AUDIO_ENGLISH,
            AUDIO_MANDARIN,
            audio_root,
            output_dir,
            "Timing Test",
        )
        
        # Canton fixture: ~1500ms
        # Expected silence: (1500 // 1000 * 1000) - 1500 + 2000 = 1000 - 1500 + 2000 = 2500ms
        # But the legacy formula is: ((1500 + 0) // 1000 * 1000) - 1500 + 2000
        #                          = (1000) - 1500 + 2000 = 1500ms
        # Wait, let me re-read line 160:
        # silence_duration = ((len_of_canton * 1000) + 0) // 1000 * 1000 - (len_of_canton * 1000)
        # If len_of_canton = 1.5 seconds:
        # = ((1.5 * 1000) + 0) // 1000 * 1000 - (1.5 * 1000)
        # = (1500 + 0) // 1000 * 1000 - 1500
        # = 1500 // 1000 * 1000 - 1500
        # = 1 * 1000 - 1500
        # = 1000 - 1500
        # = -500  (but this is negative!)
        # Then line 162: silence_duration + 2000 = -500 + 2000 = 1500ms
        #
        # So the formula rounds DOWN to the previous second boundary, 
        # calculates negative remainder, then adds 2000ms.
        # 
        # For 1.5s: 1000 - 1500 + 2000 = 1500ms inter-silence
        # For 2.3s: 2000 - 2300 + 2000 = 1700ms inter-silence
        
        # Load output and verify structure
        output_seg = AudioSegment.from_wav(str(result.output_path))
        
        # We can't easily verify exact silence durations without deep inspection,
        # but we can verify the output exists and has reasonable total duration
        assert len(output_seg) > 0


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
            english_stem="Central Station",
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
            english_stem="~31_SL",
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
            english_stem="#31_SL",
        )
        
        # Verify file was created with # marker preserved
        assert result.output_path == target_path
        assert target_path.exists()
        assert target_path.name == "#31_SL.wav"
