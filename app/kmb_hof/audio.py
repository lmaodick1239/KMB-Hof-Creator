"""Audio assembly for OMSI HOF generation.

Resolves workbook audio filenames against audio root, validates FFmpeg availability,
assembles three-language WAV files with precise timing matching legacy try.py behavior.
"""

import os
import re
import shutil
import tempfile
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pydub import AudioSegment


class AudioError(Exception):
    """Base exception for audio operations."""


class AudioValidationError(AudioError):
    """Raised when audio validation fails."""


class AudioAssemblyError(AudioError):
    """Raised when audio assembly fails."""


@dataclass(frozen=True)
class AudioAssemblyResult:
    """Result of audio assembly operation."""
    
    output_path: Path
    status: Literal["complete", "partial"]
    cantonese_duration_sec: float
    english_duration_sec: float
    mandarin_duration_sec: float
    missing_files: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()


def _check_ffmpeg_available() -> bool:
    """Check if FFmpeg is available on PATH."""
    return shutil.which("ffmpeg") is not None


def _normalize_english_filename(text: str) -> str:
    """Normalize English text into safe filename stem.
    
    Converts non-alphanumeric to spaces, collapses whitespace, strips edges.
    Rejects empty, unsafe, or reserved names.
    
    Args:
        text: English stop name
        
    Returns:
        Normalized filename stem
        
    Raises:
        AudioValidationError: If result is empty, unsafe, or reserved
    """
    if not text or not text.strip():
        raise AudioValidationError("Empty English text cannot be normalized")
    
    # Check for path traversal BEFORE normalization
    if ".." in text:
        raise AudioValidationError(f"Unsafe filename: '{text}'")
    
    # Convert non-alphanumeric (except spaces) to spaces
    normalized = re.sub(r'[^a-zA-Z0-9\s]', ' ', text)
    
    # Collapse multiple spaces to single space
    normalized = re.sub(r'\s+', ' ', normalized)
    
    # Strip leading/trailing whitespace
    normalized = normalized.strip()
    
    if not normalized:
        raise AudioValidationError(f"Normalized English text is empty: '{text}'")
    
    # Check for reserved names (Windows)
    reserved_names = {
        "CON", "PRN", "AUX", "NUL",
        "COM1", "COM2", "COM3", "COM4", "COM5", "COM6", "COM7", "COM8", "COM9",
        "LPT1", "LPT2", "LPT3", "LPT4", "LPT5", "LPT6", "LPT7", "LPT8", "LPT9"
    }
    
    if normalized.upper() in reserved_names:
        raise AudioValidationError(f"Reserved filename: '{normalized}'")
    
    return normalized


def _resolve_audio_filename(
    filename: str,
    audio_root: Path,
) -> Path | None:
    """Resolve non-empty relative filename beneath audio root or download from URL.
    
    Args:
        filename: Relative audio filename from workbook or URL
        audio_root: Audio root directory
        
    Returns:
        Resolved absolute path, or None if filename empty/whitespace
        
    Raises:
        AudioValidationError: If filename is absolute local path or escapes root
    """
    if not filename or not filename.strip():
        return None
    
    filename = filename.strip()
    
    # Handle URLs - download to temp location
    if filename.startswith(("http://", "https://")):
        # Create temp file for downloaded audio
        # temp_dir = Path(tempfile.gettempdir()) / "kmb_hof_audio_cache"
        project_root = Path(__file__).resolve().parent.parent
        temp_dir = project_root / ".temp" / "kmb_hof_audio_cache"
        temp_dir.mkdir(parents=True, exist_ok=True)
        
        # Generate safe filename from URL
        url_hash = str(abs(hash(filename)))
        # Extract extension from URL if present
        url_path = filename.split('?')[0]  # Remove query params
        ext = Path(url_path).suffix if Path(url_path).suffix else '.mp3'
        temp_path = temp_dir / f"audio_{url_hash}{ext}"
        
        # Download if not cached
        if not temp_path.exists():
            # Try original URL first
            try:
                urllib.request.urlretrieve(filename, temp_path)
                return temp_path
            except urllib.error.HTTPError as http_err:
                # If 404, try with capitalized extension
                if http_err.code == 404 and ext:
                    # Try capitalized extension
                    ext_upper = ext.upper()
                    if ext_upper != ext:
                        fallback_url = filename[:-len(ext)] + ext_upper
                        try:
                            urllib.request.urlretrieve(fallback_url, temp_path)
                            return temp_path
                        except Exception:
                            # Fallback also failed, raise original error
                            pass
                # Re-raise original error
                raise AudioValidationError(f"Failed to download URL '{filename}': {http_err}") from http_err
            except Exception as exc:
                raise AudioValidationError(f"Failed to download URL '{filename}': {exc}") from exc
        
        return temp_path
    
    # Reject absolute paths
    if os.path.isabs(filename):
        raise AudioValidationError(f"Absolute path not allowed: '{filename}'")
    
    # Reject other URL schemes
    if filename.startswith(("ftp://", "file://")):
        raise AudioValidationError(f"URL scheme not supported: '{filename}'")
    
    # Resolve relative to audio root
    try:
        resolved = (audio_root / filename).resolve()
    except (ValueError, OSError) as exc:
        raise AudioValidationError(f"Invalid path: '{filename}': {exc}") from exc
    
    # Ensure resolved path is beneath audio root
    try:
        resolved.relative_to(audio_root.resolve())
    except ValueError:
        raise AudioValidationError(
            f"Path escapes audio root: '{filename}' resolves to '{resolved}'"
        )
    
    return resolved


def _load_audio_segment(path: Path | None) -> tuple[AudioSegment | None, float]:
    """Load audio file or return silence marker.
    
    If the exact path doesn't exist, tries alternative extensions (.MP3, .mp3, .wav, .WAV).
    
    Args:
        path: Resolved audio file path, or None for missing
        
    Returns:
        Tuple of (AudioSegment or None, duration_seconds)
        None segment means file missing/unreadable
    """
    if path is None:
        return None, 0.0
    
    # Check if the exact path exists
    if not path.exists():
        # Try alternative extensions as fallback
        # Get the current extension (preserve case)
        current_suffix = path.suffix
        
        # Try different case variations of common audio extensions
        fallback_extensions = ['.MP3', '.mp3', '.WAV', '.wav']
        
        for ext in fallback_extensions:
            if ext == current_suffix:
                # Skip the exact extension that's already been tried
                continue
            
            fallback_path = path.with_suffix(ext)
            if fallback_path.exists():
                path = fallback_path
                break
        else:
            # No fallback found
            return None, 0.0
    
    try:
        segment = AudioSegment.from_file(str(path))
        duration_sec = len(segment) / 1000.0
        return segment, duration_sec
    except Exception:
        # Corrupt or unreadable
        return None, 0.0


def assemble_audio(
    cantonese_file: str,
    english_file: str,
    mandarin_file: str,
    audio_root: Path,
    output_dir: Path | None = None,
    english_stem: str | None = None,
    *,
    target_path: Path | None = None,
) -> AudioAssemblyResult:
    """Assemble three-language audio file with legacy timing.
    
    Matches try.py timing behavior:
    - 1000ms leading silence
    - Cantonese clip + 4ms + inter-language silence (round Cantonese up to next second + 2000ms)
    - English clip + 4ms + inter-language silence (round English up to next second + 2000ms)
    - Mandarin clip + 4ms
    
    Inserts silence for missing language clips, marks result partial.
    
    Args:
        cantonese_file: Cantonese audio filename from workbook
        english_file: English audio filename from workbook
        mandarin_file: Mandarin audio filename from workbook
        audio_root: Audio root directory
        output_dir: Output directory for WAV (deprecated, use target_path)
        english_stem: Normalized English filename stem (deprecated, use target_path)
        target_path: Complete target path for output WAV file (from export planner)
        
    Returns:
        AudioAssemblyResult with output path and metadata
        
    Raises:
        AudioValidationError: If FFmpeg unavailable or validation fails
        AudioAssemblyError: If assembly fails
    """
    if not _check_ffmpeg_available():
        raise AudioValidationError("FFmpeg not found on PATH")
    
    # Determine output path
    if target_path is not None:
        # Runtime export mode: use planner-provided target path
        output_path = target_path
        output_path.parent.mkdir(parents=True, exist_ok=True)
    else:
        # Legacy mode: construct path from output_dir and english_stem
        if output_dir is None or english_stem is None:
            raise AudioValidationError(
                "Either target_path or both output_dir and english_stem must be provided"
            )
        # Validate and normalize stem
        normalized_stem = _normalize_english_filename(english_stem)
        output_dir.mkdir(parents=True, exist_ok=True)
        output_path = output_dir / f"{normalized_stem}.wav"
    
    # Resolve filenames
    canton_path = _resolve_audio_filename(cantonese_file, audio_root)
    english_path = _resolve_audio_filename(english_file, audio_root)
    mandarin_path = _resolve_audio_filename(mandarin_file, audio_root)
    
    # Load segments
    canton_seg, canton_dur = _load_audio_segment(canton_path)
    english_seg, english_dur = _load_audio_segment(english_path)
    mandarin_seg, mandarin_dur = _load_audio_segment(mandarin_path)
    
    # Track missing files
    missing_files = []
    if canton_path and canton_seg is None:
        missing_files.append(cantonese_file)
    if english_path and english_seg is None:
        missing_files.append(english_file)
    if mandarin_path and mandarin_seg is None:
        missing_files.append(mandarin_file)
    
    # Replace None segments with silence (preserve timing slots)
    if canton_seg is None:
        canton_seg = AudioSegment.silent(duration=0)
        canton_dur = 0.0
    if english_seg is None:
        english_seg = AudioSegment.silent(duration=0)
        english_dur = 0.0
    if mandarin_seg is None:
        mandarin_seg = AudioSegment.silent(duration=0)
        mandarin_dur = 0.0
    
    # Calculate inter-language silences (match try.py lines 160-163)
    # Formula: ((duration_ms) // 1000 * 1000) - duration_ms + 2000
    # This rounds DOWN to previous second boundary, adds remaining to next + 2000ms
    canton_silence_ms = ((canton_dur * 1000) // 1000) * 1000 - (canton_dur * 1000) + 2000
    english_silence_ms = ((english_dur * 1000) // 1000) * 1000 - (english_dur * 1000) + 2000
    
    # Create silence segments
    leading_silence = AudioSegment.silent(duration=1000)  # 1000ms lead
    canton_inter_silence = AudioSegment.silent(duration=int(canton_silence_ms))
    english_inter_silence = AudioSegment.silent(duration=int(english_silence_ms))
    
    # Assemble: leading + canton + 4ms + silence + english + 4ms + silence + mandarin + 4ms
    # Note: AudioSegment + int adds milliseconds
    try:
        combined = (
            leading_silence
            + canton_seg + 4
            + canton_inter_silence
            + english_seg + 4
            + english_inter_silence
            + mandarin_seg + 4
        )
    except Exception as exc:
        raise AudioAssemblyError(f"Failed to combine audio segments: {exc}") from exc
    
    # Export WAV (output_path determined above)
    try:
        combined.export(str(output_path), format="wav")
    except Exception as exc:
        raise AudioAssemblyError(f"Failed to export WAV: {exc}") from exc
    
    # Determine status
    status: Literal["complete", "partial"] = "complete"
    if missing_files:
        status = "partial"
    
    return AudioAssemblyResult(
        output_path=output_path,
        status=status,
        cantonese_duration_sec=canton_dur,
        english_duration_sec=english_dur,
        mandarin_duration_sec=mandarin_dur,
        missing_files=tuple(missing_files),
    )
