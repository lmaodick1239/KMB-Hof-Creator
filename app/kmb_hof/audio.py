"""Audio assembly for OMSI HOF generation.

Resolves workbook audio filenames against audio root, validates FFmpeg availability,
assembles three-language WAV files with whole-second language timing.
"""

import hashlib
import os
import shutil
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import wave
from collections.abc import Iterable
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from dataclasses import dataclass
from pathlib import Path
from threading import Lock
from typing import Literal

from pydub import AudioSegment


# Bound lock bookkeeping while letting unrelated clips download/decode in parallel.
_AUDIO_CACHE_LOCKS = tuple(Lock() for _ in range(64))


def _audio_cache_dir() -> Path:
    override = os.environ.get("KMB_HOF_AUDIO_CACHE")
    if override:
        return Path(override).expanduser()
    base = os.environ.get("LOCALAPPDATA" if os.name == "nt" else "XDG_CACHE_HOME")
    return (Path(base) if base else Path.home() / ".cache") / "kmb-hof-creator" / "audio"


def _cache_lock(key: str):
    return _AUDIO_CACHE_LOCKS[int(key[:8], 16) % len(_AUDIO_CACHE_LOCKS)]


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
    
    if filename.startswith(("http://", "https://")):
        try:
            url = urllib.parse.urlsplit(filename)
        except ValueError as exc:
            raise AudioValidationError(f"Invalid audio URL '{filename}': {exc}") from exc
        url_filename = Path(url.path).name
        if url_filename and audio_root:
            cand = audio_root / url_filename
            if cand.is_file():
                return cand
            for alt_ext in [".MP3", ".mp3", ".wav", ".WAV"]:
                cand_alt = cand.with_suffix(alt_ext)
                if cand_alt.is_file():
                    return cand_alt

        # Unlike hash(), SHA-256 is stable across app restarts. Include the full
        # URL so different query strings cannot accidentally share a download.
        key = hashlib.sha256(filename.encode("utf-8")).hexdigest()
        ext = Path(url.path).suffix or ".mp3"
        cached = _audio_cache_dir() / "downloads" / f"{key}{ext}"
        with _cache_lock(key):
            temporary = None
            try:
                if cached.is_file() and cached.stat().st_size:
                    return cached
                cached.parent.mkdir(parents=True, exist_ok=True)
                with tempfile.NamedTemporaryFile(dir=cached.parent, suffix=ext, delete=False) as handle:
                    temporary = Path(handle.name)
                try:
                    urllib.request.urlretrieve(filename, temporary)
                except urllib.error.HTTPError as exc:
                    # Some source servers use uppercase extensions. Change only
                    # the URL path, preserving query parameters and fragments.
                    if exc.code != 404 or ext.upper() == ext or not url.path.endswith(ext):
                        raise
                    fallback = url._replace(path=url.path[:-len(ext)] + ext.upper()).geturl()
                    try:
                        urllib.request.urlretrieve(fallback, temporary)
                    except Exception:
                        raise exc
                # Other threads/processes must never see a partial download.
                os.replace(temporary, cached)
                return cached
            except Exception as exc:
                raise AudioValidationError(f"Failed to download URL '{filename}': {exc}") from exc
            finally:
                if temporary is not None:
                    temporary.unlink(missing_ok=True)
    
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
        segment = _load_cached_segment(path)
        return segment, len(segment) / 1000.0
    except Exception:
        # Corrupt or unreadable source (cache errors are handled separately).
        return None, 0.0


def _load_cached_segment(path: Path) -> AudioSegment:
    # WAV already has a fast native PCM read path; avoid duplicating it on disk.
    if path.suffix.lower() == ".wav":
        return AudioSegment.from_file(str(path))
    stat = path.stat()
    identity = ("pcm-v1", str(path.resolve()), stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)
    key = hashlib.sha256(repr(identity).encode("utf-8")).hexdigest()
    cached = _audio_cache_dir() / "decoded" / f"{key}.wav"
    with _cache_lock(key):
        try:
            with cached.open("rb") as handle:
                # Pydub accepts truncated WAVs as shorter clips. Validate the
                # frame count first so cache damage cannot change HOF timings.
                with wave.open(handle, "rb") as wav:
                    expected = wav.getnframes() * wav.getnchannels() * wav.getsampwidth()
                    if len(wav.readframes(wav.getnframes())) != expected:
                        raise ValueError("Truncated audio cache")
                handle.seek(0)
                return AudioSegment.from_file(handle, format="wav")
        except Exception:
            pass  # Missing/corrupt/unreadable cache: decode the source instead.

        segment = AudioSegment.from_file(str(path))
        temporary = None
        try:
            cached.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(dir=cached.parent, suffix=".wav", delete=False) as handle:
                temporary = Path(handle.name)
                segment.export(handle, format="wav")
            os.replace(temporary, cached)
        except OSError:
            pass  # A read-only/full cache must not turn valid audio into silence.
        finally:
            if temporary is not None:
                try:
                    temporary.unlink(missing_ok=True)
                except OSError:
                    pass
        return segment


AudioTiming = tuple[bool, float] | AudioValidationError


def prefetch_audio(filenames: Iterable[str], audio_root: Path) -> dict[str, AudioTiming]:
    """Warm unique sounds with at most four active jobs, retaining only timings.

    Validation failures are returned so HOF construction can report them at each
    original occurrence without retrying downloads or keeping decoded PCM alive.
    """
    unique = dict.fromkeys(name.strip() for name in filenames if name and name.strip())
    if not unique:
        return {}

    def prepare(filename: str) -> AudioTiming:
        try:
            segment, duration = _load_audio_segment(_resolve_audio_filename(filename, audio_root))
            return segment is not None, duration
        except AudioValidationError as exc:
            return exc.with_traceback(None)

    remaining = iter(unique)
    timings = {}
    with ThreadPoolExecutor(max_workers=4, thread_name_prefix="hof-audio") as pool:
        pending = {}
        for _ in range(min(4, len(unique))):
            name = next(remaining)
            pending[pool.submit(prepare, name)] = name
        while pending:
            finished, _ = wait(pending, return_when=FIRST_COMPLETED)
            for future in finished:
                timings[pending.pop(future)] = future.result()
            for _ in range(4 - len(pending)):
                name = next(remaining, None)
                if name is not None:
                    pending[pool.submit(prepare, name)] = name
    return timings


def _padded_language_duration_ms(duration_sec: float) -> int:
    """Round a CHI/ENG clip up to whole seconds, then add one second."""
    return (round(duration_sec * 1000) + 999) // 1000 * 1000 + 1000


def assemble_audio(
    cantonese_file: str,
    english_file: str,
    mandarin_file: str,
    audio_root: Path,
    *,
    target_path: Path,
) -> AudioAssemblyResult:
    """Assemble three-language audio file with padded language slots.
    
    Timing shared with HOF language durations:
    - 1000ms leading silence
    - Cantonese and English slots: ceil(clip milliseconds / 1000) + 1 second each
    - Available English and Mandarin clips: 1000ms head padding
    - Mandarin clip has no trailing padding
    - Legacy +4 dB gain operations (these do not add milliseconds)
    
    Inserts silence for missing language clips, marks result partial.
    
    Args:
        cantonese_file: Cantonese audio filename from workbook
        english_file: English audio filename from workbook
        mandarin_file: Mandarin audio filename from workbook
        audio_root: Audio root directory
        target_path: Complete target path for output WAV file (from export planner)
        
    Returns:
        AudioAssemblyResult with output path and metadata
        
    Raises:
        AudioValidationError: If FFmpeg unavailable or validation fails
        AudioAssemblyError: If assembly fails
    """
    if not _check_ffmpeg_available():
        raise AudioValidationError("FFmpeg not found on PATH")
    
    output_path = target_path
    output_path.parent.mkdir(parents=True, exist_ok=True)
    
    # Resolve filenames
    canton_path = _resolve_audio_filename(cantonese_file, audio_root)
    english_path = _resolve_audio_filename(english_file, audio_root)
    mandarin_path = _resolve_audio_filename(mandarin_file, audio_root)
    
    # Load segments
    canton_seg, canton_dur = _load_audio_segment(canton_path)
    english_seg, english_dur = _load_audio_segment(english_path)
    mandarin_seg, mandarin_dur = _load_audio_segment(mandarin_path)
    english_head_ms = 1000 if english_seg is not None else 0
    mandarin_head_ms = 1000 if mandarin_seg is not None else 0
    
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
    
    canton_silence_ms = _padded_language_duration_ms(canton_dur) - round(canton_dur * 1000)
    english_silence_ms = _padded_language_duration_ms(english_dur) - round(english_dur * 1000)
    
    # Create silence segments
    leading_silence = AudioSegment.silent(duration=1000)  # 1000ms lead
    canton_inter_silence = AudioSegment.silent(duration=int(canton_silence_ms))
    english_leading_silence = AudioSegment.silent(duration=english_head_ms)
    english_inter_silence = AudioSegment.silent(duration=int(english_silence_ms))
    mandarin_leading_silence = AudioSegment.silent(duration=mandarin_head_ms)
    
    # Preserve legacy gain: AudioSegment + int applies dB, not milliseconds.
    try:
        combined = (
            leading_silence
            + canton_seg + 4
            + canton_inter_silence
            + english_leading_silence
            + english_seg + 4
            + english_inter_silence
            + mandarin_leading_silence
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
