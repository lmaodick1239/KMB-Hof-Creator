"""Shared texture generation utilities.

Provides preflight checks for fonts/templates, safe English export-name normalization,
and output helpers for LED and DPIP texture generation.
"""

import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from PIL import ImageFont

from app.kmb_hof.naming import clean_en as naming_clean_en
from app.kmb_hof.naming import clean_tc as naming_clean_tc


class TextureError(Exception):
    """Base exception for texture generation operations."""


class AssetValidationError(TextureError):
    """Raised when required font or template assets are missing."""


class InvalidNameError(TextureError):
    """Raised when output name normalization fails."""


@dataclass(frozen=True)
class FontAssets:
    """Validated font asset paths."""
    
    ms_jhenghei_bold: Path
    new_kailun_mingliu: Path


@dataclass(frozen=True)
class TemplateAssets:
    """Validated template asset paths."""
    
    led_pixel: Path
    dpip_rail: Path
    dpip_3stop_blank: Path
    dpip_5stop_base: Path
    dpip_5stop_end: Path


@dataclass(frozen=True)
class TextureGeneratorInput:
    """Generator input for a single stop/item."""
    
    base_name: str
    name_tc: str
    name_en: str
    output_name_stem: str


def check_font_assets(asset_root: Path) -> FontAssets:
    """Check required font assets exist.
    
    Args:
        asset_root: Root directory containing font assets
        
    Returns:
        FontAssets with validated paths
        
    Raises:
        AssetValidationError: If any required font is missing
    """
    ms_jhenghei = asset_root / "fonts" / "MicrosoftJhengHei-Bold.ttf"
    new_kailun = asset_root / "fonts" / "NewKailun_MingLiU.ttf"
    
    missing = []
    if not ms_jhenghei.exists():
        missing.append(str(ms_jhenghei))
    if not new_kailun.exists():
        missing.append(str(new_kailun))
    
    if missing:
        raise AssetValidationError(
            f"Required font assets missing: {', '.join(missing)}"
        )
    
    # Verify fonts are readable by PIL
    try:
        ImageFont.truetype(str(ms_jhenghei), size=10)
        ImageFont.truetype(str(new_kailun), size=10)
    except Exception as exc:
        raise AssetValidationError(f"Font asset unreadable: {exc}") from exc
    
    return FontAssets(
        ms_jhenghei_bold=ms_jhenghei,
        new_kailun_mingliu=new_kailun,
    )


def check_template_assets(asset_root: Path) -> TemplateAssets:
    """Check required template assets exist.
    
    Args:
        asset_root: Root directory containing template assets
        
    Returns:
        TemplateAssets with validated paths
        
    Raises:
        AssetValidationError: If any required template is missing
    """
    led_pixel = asset_root / "templates" / "pixel.png"
    dpip_rail = asset_root / "templates" / "rail.png"
    dpip_3stop_blank = asset_root / "templates" / "blank_3stop.png"
    dpip_5stop_base = asset_root / "templates" / "base_5stop.png"
    dpip_5stop_end = asset_root / "templates" / "end_5stop.png"
    
    missing = []
    if not led_pixel.exists():
        missing.append(str(led_pixel))
    if not dpip_rail.exists():
        missing.append(str(dpip_rail))
    if not dpip_3stop_blank.exists():
        missing.append(str(dpip_3stop_blank))
    if not dpip_5stop_base.exists():
        missing.append(str(dpip_5stop_base))
    if not dpip_5stop_end.exists():
        missing.append(str(dpip_5stop_end))
    
    if missing:
        raise AssetValidationError(
            f"Required template assets missing: {', '.join(missing)}"
        )
    
    return TemplateAssets(
        led_pixel=led_pixel,
        dpip_rail=dpip_rail,
        dpip_3stop_blank=dpip_3stop_blank,
        dpip_5stop_base=dpip_5stop_base,
        dpip_5stop_end=dpip_5stop_end,
    )


def normalize_output_name(text: str) -> str:
    """Normalize English text into safe output filename stem.
    
    Converts marker separators (@, |, ~) and non-alphanumeric to spaces,
    collapses whitespace, strips edges. Rejects empty, unsafe, or reserved names.
    Shared by audio and texture generators.
    
    Args:
        text: English stop/route name
        
    Returns:
        Normalized filename stem
        
    Raises:
        InvalidNameError: If result is empty, unsafe, or reserved
    """
    if not text or not text.strip():
        raise InvalidNameError("Empty text cannot be normalized")
    
    # Check for path traversal BEFORE normalization
    if ".." in text:
        raise InvalidNameError(f"Unsafe filename: '{text}'")
    
    # Convert marker separators (@, |, ~) and non-alphanumeric to spaces
    normalized = re.sub(r'[@|~]', ' ', text)
    normalized = re.sub(r'[^a-zA-Z0-9\s]', ' ', normalized)
    
    # Collapse multiple spaces to single space
    normalized = re.sub(r'\s+', ' ', normalized)
    
    # Strip leading/trailing whitespace
    normalized = normalized.strip()
    
    if not normalized:
        raise InvalidNameError(f"Normalized text is empty: '{text}'")
    
    # Check for reserved names (Windows)
    reserved_names = {
        "CON", "PRN", "AUX", "NUL",
        "COM1", "COM2", "COM3", "COM4", "COM5", "COM6", "COM7", "COM8", "COM9",
        "LPT1", "LPT2", "LPT3", "LPT4", "LPT5", "LPT6", "LPT7", "LPT8", "LPT9"
    }
    
    if normalized.upper() in reserved_names:
        raise InvalidNameError(f"Reserved filename: '{normalized}'")
    
    return normalized


def safe_normalize_output_name(text: str, fallback_id: str) -> str:
    """Safely normalize text with fallback to stop_id for non-ASCII-only or invalid text.
    
    Handles cases where normalize_output_name() would fail or return empty:
    - Non-ASCII-only text (e.g., Chinese-only stop names)
    - Text that becomes empty after stripping non-alphanumeric characters
    - Unsafe or reserved names
    
    Args:
        text: English stop/route name to normalize
        fallback_id: Fallback identifier (typically stop_id) to use if normalization fails
        
    Returns:
        Normalized filename stem or fallback_id if normalization fails
    """
    try:
        result = normalize_output_name(text)
        return result
    except InvalidNameError:
        # Normalization failed - use fallback
        return fallback_id


def normalize_dpip_chinese(text: str) -> str:
    """Remove DPIP segment separators from Chinese display text.
    
    Delegates to shared naming.clean_tc for consistent handling.
    """
    return naming_clean_tc(text)


def normalize_dpip_english(text: str) -> str:
    """Convert DPIP segment separators to single spaces in English text.
    
    Delegates to shared naming.clean_en for consistent handling.
    """
    return naming_clean_en(text)


def build_generator_input(
    stop_id: str,
    name_tc: str,
    name_en: str,
) -> TextureGeneratorInput:
    """Build generator input from stop record.
    
    Args:
        stop_id: Stop identifier
        name_tc: Chinese stop name
        name_en: English stop name
        
    Returns:
        TextureGeneratorInput with normalized output name
        
    Raises:
        InvalidNameError: If English name normalization fails
    """
    # Use English name as base, fallback to stop_id
    base_name = name_en if name_en.strip() else stop_id
    output_stem = normalize_output_name(base_name)
    
    return TextureGeneratorInput(
        base_name=base_name,
        name_tc=name_tc,
        name_en=name_en,
        output_name_stem=output_stem,
    )
