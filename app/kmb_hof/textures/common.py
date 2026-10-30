"""Shared texture generation utilities.

Provides preflight checks for fonts/templates, safe English export-name normalization,
and output helpers for LED and DPIP texture generation.
"""

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from PIL import ImageFont

from app.kmb_hof.naming import asset_stem as naming_asset_stem
from app.kmb_hof.naming import clean_en as naming_clean_en
from app.kmb_hof.naming import clean_tc as naming_clean_tc
from app.kmb_hof.naming import stop_identity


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
    dpip_long_route_base: Path
    dpip_long_color_base: Path
    dpip_long_dot: Path
    dpip_long_stop_head: Path
    dpip_long_stop_stop: Path
    dpip_long_stop_pass: Path
    dpip_long_stop_end: Path
    dpip_long_stop_row: Path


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
    dpip_long_route_base = asset_root / "templates" / "longRoute_Base.png"
    dpip_long_color_base = asset_root / "templates" / "longColor_Base.png"
    dpip_long_dot = asset_root / "templates" / "longDot.png"
    dpip_long_stop_head = asset_root / "templates" / "longStop_Head.png"
    dpip_long_stop_stop = asset_root / "templates" / "longStop_Stop.png"
    dpip_long_stop_pass = asset_root / "templates" / "longStop_Pass.png"
    dpip_long_stop_end = asset_root / "templates" / "longStop_End.png"
    dpip_long_stop_row = asset_root / "templates" / "longStop_Row.png"
    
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
    if not dpip_long_route_base.exists():
        missing.append(str(dpip_long_route_base))
    if not dpip_long_color_base.exists():
        missing.append(str(dpip_long_color_base))
    if not dpip_long_dot.exists():
        missing.append(str(dpip_long_dot))
    if not dpip_long_stop_head.exists():
        missing.append(str(dpip_long_stop_head))
    if not dpip_long_stop_stop.exists():
        missing.append(str(dpip_long_stop_stop))
    if not dpip_long_stop_pass.exists():
        missing.append(str(dpip_long_stop_pass))
    if not dpip_long_stop_end.exists():
        missing.append(str(dpip_long_stop_end))
    if not dpip_long_stop_row.exists():
        missing.append(str(dpip_long_stop_row))
    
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
        dpip_long_route_base=dpip_long_route_base,
        dpip_long_color_base=dpip_long_color_base,
        dpip_long_dot=dpip_long_dot,
        dpip_long_stop_head=dpip_long_stop_head,
        dpip_long_stop_stop=dpip_long_stop_stop,
        dpip_long_stop_pass=dpip_long_stop_pass,
        dpip_long_stop_end=dpip_long_stop_end,
        dpip_long_stop_row=dpip_long_stop_row,
    )


def normalize_output_name(text: str) -> str:
    """Deprecated: use ``naming.asset_stem``.

    Thin wrapper that returns ``naming.asset_stem(text)`` and raises
    ``InvalidNameError`` when it yields no stem (empty or blank, contains
    ``..``, or a Windows reserved device name). ``text`` must already be a HOF
    identity (``naming.stop_identity(...).name``); it is not marker-folded.
    """
    stem = naming_asset_stem(text)
    if not stem:
        raise InvalidNameError(f"Invalid output name: '{text}'")
    return stem


def safe_normalize_output_name(text: str, fallback_id: str) -> str:
    """Deprecated: use ``naming.asset_stem``. Returns ``fallback_id`` for an invalid name."""
    return naming_asset_stem(text, fallback_id)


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
    """Build generator input from a stop's names.

    ``output_name_stem`` is ``naming.stop_identity(...).asset_stem``, the same
    stem generation writes for the stop's ordinary identity.
    """
    identity = stop_identity(name_en, name_tc, fallback_id=stop_id)
    return TextureGeneratorInput(
        base_name=identity.source_name,
        name_tc=name_tc,
        name_en=name_en,
        output_name_stem=identity.asset_stem,
    )
