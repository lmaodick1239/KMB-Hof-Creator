"""LED texture generation for 8-word and 6-word displays.

Generates BMP files with LED pixel simulation matching reference marker rules.
"""

from contextlib import ExitStack, closing
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from PIL import Image, ImageDraw, ImageFont

from .common import FontAssets, TemplateAssets, TextureError


class LEDGenerationError(TextureError):
    """Raised when LED generation fails."""


@dataclass(frozen=True)
class LEDPageConfig:
    """Configuration for a single LED page."""
    
    text: str
    text_size: tuple[int, int]
    canvas_size: tuple[int, int]
    text_anchor_x: int


@dataclass(frozen=True)
class LEDItemResult:
    """Result of LED texture generation for one item."""
    
    output_path: Path
    status: Literal["complete", "failed"]
    warnings: tuple[str, ...] = ()


def _parse_marker_encoding(
    stop_name: str,
    chi_text: str,
) -> tuple[int, bool]:
    """Parse marker prefix to determine page count and 8w/6w difference flag.
    
    Reference marker rules:
    - "" (no prefix): 1 page, same for 8w/6w
    - "_": 1 page with autoskip, same for 8w/6w
    - "!": 2 pages, same for 8w/6w
    - "_!": 2 pages with autoskip, same for 8w/6w
    - "!!": 3 pages, same for 8w/6w
    - "_!!": 3 pages with autoskip, same for 8w/6w
    - "~": 2 pages, different 8w/6w layout
    - "_~": 2 pages with autoskip, different 8w/6w layout
    - "!~": 3 pages, different 8w/6w layout
    - "_!~": 3 pages with autoskip, different 8w/6w layout
    
    Args:
        stop_name: Stop name with marker prefix
        chi_text: Chinese text (may contain @ page separators)
        
    Returns:
        Tuple of (page_count, w8w6_different)
    """
    # Strip autoskip marker first
    name = stop_name
    if name.startswith("_"):
        name = name[1:]
    
    # Check for 8w/6w difference marker
    w8w6_different = False
    if name.startswith("!~"):
        page_count = 3
        w8w6_different = True
    elif name.startswith("~"):
        page_count = 2
        w8w6_different = True
    elif name.startswith("!!"):
        page_count = 3
    elif name.startswith("!"):
        page_count = 2
    else:
        page_count = 1
    
    return page_count, w8w6_different


def _split_chi_segments(chi: str) -> list[str]:
    """Split Chinese text by @ separator."""
    if chi == "":
        return [""]
    return chi.split("@")


def _normalize_pages(segments: list[str], count: int) -> list[str]:
    """Normalize page list to expected count."""
    pages = segments[:count]
    while len(pages) < count:
        pages.append("")
    return pages


def _build_8w_pages(chi: str, page_count: int, w8w6_different: bool) -> list[str]:
    """Build 8-word pages from Chinese text and marker rules.
    
    Args:
        chi: Chinese text with @ separators
        page_count: Number of pages from marker
        w8w6_different: Whether 8w/6w have different layouts
        
    Returns:
        List of page text strings
    """
    segments = _split_chi_segments(chi)
    
    if not w8w6_different:
        return _normalize_pages(segments, page_count)
    
    # Different 8w/6w layout: collapse pages for 8w
    if page_count == 2:
        return ["".join(segments)]
    if page_count == 3:
        pages = _normalize_pages(segments, 3)
        return [pages[0] + pages[1], pages[2]]
    return ["".join(segments)]


def _build_6w_pages(chi: str, page_count: int, w8w6_different: bool) -> list[str]:
    """Build 6-word pages from Chinese text and marker rules.
    
    Args:
        chi: Chinese text with @ separators
        page_count: Number of pages from marker
        w8w6_different: Whether 8w/6w have different layouts
        
    Returns:
        List of page text strings
    """
    segments = _split_chi_segments(chi)
    
    if w8w6_different:
        # Keep pages separate for 6w
        if page_count == 2:
            return _normalize_pages(segments, 2)
        if page_count == 3:
            return _normalize_pages(segments, 3)
    
    return _normalize_pages(segments, page_count)


def led_pages(stop_name: str, chi_text: str, six_word: bool) -> list[str]:
    """Page texts the LED generators render for one stop (index 0 is page 1)."""
    page_count, w8w6_different = _parse_marker_encoding(stop_name, chi_text)
    build = _build_6w_pages if six_word else _build_8w_pages
    return build(chi_text, page_count, w8w6_different)


def led_written_pages(stop_name: str, chi_text: str, six_word: bool) -> list[int]:
    """1-based page numbers the LED generators write: page 1 always, later pages only when not blank.

    Page 1 is what the runtime looks up by identity, so a blank page 1 is an error
    (``generate_led*_item`` raises), never a silent skip.
    """
    pages = led_pages(stop_name, chi_text, six_word)
    return [1] + [n for n, text in enumerate(pages, 1) if n > 1 and text.strip()]


def _led_pages_or_raise(stop_name: str, chi_text: str, six_word: bool) -> list[str]:
    pages = led_pages(stop_name, chi_text, six_word)
    if not pages[0].strip():
        raise LEDGenerationError(
            f"No page 1 text for {'6' if six_word else '8'}-word LED: Chinese name {chi_text!r} is blank"
        )
    return pages


def _render_led_bmp(
    word: str,
    out_path: Path,
    font: ImageFont.FreeTypeFont,
    text_size: tuple[int, int],
    canvas_size: tuple[int, int],
    text_anchor_x: int,
    led_pixel_template: Path,
) -> None:
    """Render LED BMP with pixel simulation.
    
    Args:
        word: Text to render
        out_path: Output BMP path
        font: Font to use
        text_size: (width, height) for text rendering
        canvas_size: (width, height) for final canvas
        text_anchor_x: X anchor for text positioning
        led_pixel_template: Path to LED pixel template
        
    Raises:
        LEDGenerationError: If rendering fails
    """
    images = ExitStack()
    try:
        # Render text to 1-bit image
        newimg = images.enter_context(closing(Image.new(mode="1", size=text_size, color=0)))
        draw = ImageDraw.Draw(newimg)
        draw.text((text_anchor_x, -1), word, font=font, fill=1, anchor="ma")
        
        # Load LED pixel template
        template = images.enter_context(closing(Image.open(led_pixel_template)))
        led_img = images.enter_context(closing(Image.new(mode="RGB", size=canvas_size)))
        
        # Apply pixel template to lit bits
        cx = 0
        cy = 119
        for bit in list(newimg.getdata()):
            if cx == canvas_size[0]:
                cy += 7
                cx = 0
            if int(bit) == 1:
                led_img.paste(template, (cx, cy))
            cx += 7
        
        # Save as BMP
        led_img.save(str(out_path), format="BMP")
        
    except Exception as exc:
        raise LEDGenerationError(f"Failed to render LED BMP: {exc}") from exc
    finally:
        images.close()


def generate_led8_item(
    stop_name: str,
    chi_text: str,
    output_stem: str,
    fonts: FontAssets | None = None,
    templates: TemplateAssets | None = None,
    *,
    target_path: Path,
) -> list[LEDItemResult]:
    """Generate 8-word LED BMP files for one stop.
    
    Args:
        stop_name: Stop name with marker prefix
        chi_text: Chinese text with @ separators
        output_stem: Unused; the caller picks the output path from the asset stem
        fonts: Validated font assets
        templates: Validated template assets
        target_path: Complete target path for first page (from export planner)
        
    Returns:
        List of LEDItemResult for each page
        
    Raises:
        LEDGenerationError: If generation fails
    """
    if fonts is None or templates is None:
        raise LEDGenerationError("fonts and templates are required")
    
    pages = _led_pages_or_raise(stop_name, chi_text, six_word=False)
    
    base_path = target_path
    base_path.parent.mkdir(parents=True, exist_ok=True)
    
    font = ImageFont.truetype(str(fonts.new_kailun_mingliu), size=16)
    
    results = []
    for idx, word in enumerate(pages):
        # Build output path with page suffix
        if idx == 0:
            output_path = base_path
        else:
            # Apply page suffix to stem, preserving extension
            stem = base_path.stem
            ext = base_path.suffix
            output_path = base_path.parent / f"{stem}_{idx + 1}{ext}"
        
        # Skip empty pages
        if not word.strip():
            continue
        
        _render_led_bmp(
            word=word,
            out_path=output_path,
            font=font,
            text_size=(128, 15),
            canvas_size=(896, 224),
            text_anchor_x=64,
            led_pixel_template=templates.led_pixel,
        )
        
        results.append(LEDItemResult(
            output_path=output_path,
            status="complete",
        ))
    
    return results


def generate_led6_item(
    stop_name: str,
    chi_text: str,
    output_stem: str,
    fonts: FontAssets | None = None,
    templates: TemplateAssets | None = None,
    *,
    target_path: Path,
) -> list[LEDItemResult]:
    """Generate 6-word LED BMP files for one stop.
    
    Args:
        stop_name: Stop name with marker prefix
        chi_text: Chinese text with @ separators
        output_stem: Unused; the caller picks the output path from the asset stem
        fonts: Validated font assets
        templates: Validated template assets
        target_path: Complete target path for first page (from export planner)
        
    Returns:
        List of LEDItemResult for each page
        
    Raises:
        LEDGenerationError: If generation fails
    """
    if fonts is None or templates is None:
        raise LEDGenerationError("fonts and templates are required")
    
    pages = _led_pages_or_raise(stop_name, chi_text, six_word=True)
    
    base_path = target_path
    base_path.parent.mkdir(parents=True, exist_ok=True)
    
    font = ImageFont.truetype(str(fonts.new_kailun_mingliu), size=16)
    
    results = []
    for idx, word in enumerate(pages):
        # Build output path with page suffix
        if idx == 0:
            output_path = base_path
        else:
            # Apply page suffix to stem, preserving extension
            stem = base_path.stem
            ext = base_path.suffix
            output_path = base_path.parent / f"{stem}_{idx + 1}{ext}"
        
        # Skip empty pages
        if not word.strip():
            continue
        
        _render_led_bmp(
            word=word,
            out_path=output_path,
            font=font,
            text_size=(96, 15),
            canvas_size=(672, 224),
            text_anchor_x=48,
            led_pixel_template=templates.led_pixel,
        )
        
        results.append(LEDItemResult(
            output_path=output_path,
            status="complete",
        ))
    
    return results
