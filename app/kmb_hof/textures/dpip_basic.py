"""Basic DPIP texture generation for 8-word, 3-stop, and 5-stop displays.

Generates PNG files matching reference canvas dimensions and template selection.
"""

import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from PIL import Image, ImageDraw, ImageFont

from .common import (
    FontAssets,
    TemplateAssets,
    TextureError,
    normalize_dpip_chinese,
    normalize_dpip_english,
)


class DPIPGenerationError(TextureError):
    """Raised when DPIP generation fails."""


@dataclass(frozen=True)
class DPIPItemResult:
    """Result of DPIP texture generation for one item."""
    
    output_path: Path
    status: Literal["complete", "failed"]
    warnings: tuple[str, ...] = ()


def _textsize(text_string: str, font: ImageFont.FreeTypeFont) -> tuple[int, int]:
    """Get text bounding box size.
    
    Falls back to getbbox() if getmask() fails (e.g., raqm_layout issues).
    """
    try:
        bbox = font.getmask(text_string).getbbox()
        if bbox is None:
            return (0, 0)
        return (bbox[2], bbox[3])
    except Exception:
        # Fallback to getbbox() if getmask() fails (e.g., raqm_layout issues)
        try:
            bbox = font.getbbox(text_string)
            if bbox is None:
                return (0, 0)
            return (bbox[2] - bbox[0], bbox[3] - bbox[1])
        except Exception:
            # Last resort: return conservative estimate
            return (len(text_string) * font.size, font.size)


def _process_5stop_english(
    text: str,
    font: ImageFont.FreeTypeFont,
    max_width: int = 1094,
) -> str:
    """Apply the reference sliding-window wrapping to 5-stop English text."""
    text = text.replace("|", "@")
    for group_idx in range(min(2, text.count("@"))):
        positions = [i for i, char in enumerate(text) if char == "@"]
        if group_idx >= len(positions):
            break
        pos = positions[group_idx]
        candidate = text[:pos] + " " + text[pos + 1:]
        lines = candidate.replace("@", "\n").split("\n")
        if max(_textsize(line, font)[0] for line in lines) <= max_width:
            text = candidate
        else:
            text = text[:pos] + "\n" + text[pos + 1:]

    positions = [i for i, char in enumerate(text) if char == "@"]
    for relative_idx in range(max(0, len(positions) - 2), len(positions)):
        positions = [i for i, char in enumerate(text) if char == "@"]
        if relative_idx >= len(positions):
            break
        pos = positions[relative_idx]
        candidate = text[:pos] + " " + text[pos + 1:]
        lines = candidate.replace("@", "\n").split("\n")
        if max(_textsize(line, font)[0] for line in lines) <= max_width:
            text = candidate
        else:
            text = text[:pos] + "\n" + text[pos + 1:]
    return text.replace("@", "\n")


def generate_dpip_8word_item(
    stop_name: str,
    eng_text: str,
    chi_text: str,
    output_stem: str,
    output_dir: Path | None = None,
    fonts: FontAssets | None = None,
    templates: TemplateAssets | None = None,
    *,
    target_path: Path | None = None,
) -> list[DPIPItemResult]:
    """Generate 8-word DPIP PNG files for one stop.
    
    Args:
        stop_name: Stop name (may have marker prefix)
        chi_text: Chinese text with @ separators
        output_stem: Normalized output filename stem
        output_dir: Output directory (deprecated, use target_path)
        fonts: Validated font assets
        templates: Validated template assets
        target_path: Complete target path for first page (from export planner)
        
    Returns:
        List of DPIPItemResult for each page
        
    Raises:
        DPIPGenerationError: If generation fails
    """
    if fonts is None or templates is None:
        raise DPIPGenerationError("fonts and templates are required")
    
    # Determine base path for output
    if target_path is not None:
        # Runtime export mode: use planner-provided target path
        base_path = target_path
        base_path.parent.mkdir(parents=True, exist_ok=True)
    else:
        # Legacy mode: construct path from output_dir and output_stem
        if output_dir is None:
            raise DPIPGenerationError("Either target_path or output_dir must be provided")
        output_dir.mkdir(parents=True, exist_ok=True)
        base_path = output_dir / f"{output_stem}.png"
    
    # Handle special _DINGDONG case
    if stop_name.upper().startswith("_DINGDONG"):
        try:
            shutil.copyfile(templates.dpip_rail, base_path)
            return [DPIPItemResult(output_path=base_path, status="complete")]
        except Exception as exc:
            raise DPIPGenerationError(f"Failed to copy rail template: {exc}") from exc
    
    # Split Chinese text by either supported segment separator.
    chi_text = chi_text.replace("|", "@").replace(">", "@")
    if chi_text == "":
        segments = [""]
    else:
        segments = chi_text.split("@")
    
    results = []
    font_chi = None
    
    for idx, word in enumerate(segments):
        # Build output path with page suffix
        if idx == 0:
            output_path = base_path
        else:
            # Apply page suffix to stem, preserving extension
            stem = base_path.stem
            ext = base_path.suffix
            output_path = base_path.parent / f"{stem}_{idx + 1}{ext}"
        
        # Use rail template for empty pages
        if not word.strip():
            try:
                shutil.copyfile(templates.dpip_rail, output_path)
                results.append(DPIPItemResult(output_path=output_path, status="complete"))
            except Exception as exc:
                results.append(DPIPItemResult(
                    output_path=output_path,
                    status="failed",
                    warnings=(f"Failed to copy rail template: {exc}",),
                ))
            continue
        
        # Render text page
        try:
            if font_chi is None:
                font_chi = ImageFont.truetype(str(fonts.ms_jhenghei_bold), size=135)
            base_8word = Image.new(mode="RGB", size=(1080, 181), color="#e1e6ed")
            draw_8word = ImageDraw.Draw(base_8word)
            draw_8word.text((540, 34), text=word, font=font_chi, fill="black", anchor="mt")
            base_8word.save(str(output_path))
            results.append(DPIPItemResult(output_path=output_path, status="complete"))
        except Exception as exc:
            results.append(DPIPItemResult(
                output_path=output_path,
                status="failed",
                warnings=(f"Failed to render 8-word page: {exc}",),
            ))
    
    return results


def generate_dpip_3stop_item(
    chi_text: str,
    eng_text: str,
    output_stem: str,
    output_dir: Path | None = None,
    fonts: FontAssets | None = None,
    templates: TemplateAssets | None = None,
    *,
    target_dir: Path | None = None,
    page_index: int | None = None,
) -> DPIPItemResult:
    """Generate 3-stop DPIP PNG file for one stop.
    
    Args:
        chi_text: Chinese text
        eng_text: English text
        output_stem: Normalized output filename stem
        output_dir: Output directory (deprecated, use target_dir)
        fonts: Validated font assets
        templates: Validated template assets
        target_dir: Target directory for numbered page (from export planner)
        page_index: Page index for numbered filename (e.g., 1 for "01.png")
        
    Returns:
        DPIPItemResult
        
    Raises:
        DPIPGenerationError: If generation fails
    """
    if fonts is None or templates is None:
        raise DPIPGenerationError("fonts and templates are required")
    
    # Determine output path
    if target_dir is not None and page_index is not None:
        # Runtime export mode: use planner-provided directory and page index
        target_dir.mkdir(parents=True, exist_ok=True)
        output_path = target_dir / f"{page_index:02d}.png"
    else:
        # Legacy mode: construct path from output_dir and output_stem
        if output_dir is None:
            raise DPIPGenerationError("Either target_dir+page_index or output_dir must be provided")
        output_dir.mkdir(parents=True, exist_ok=True)
        output_path = output_dir / f"{output_stem}.png"
    
    # Handle empty/malformed entries
    if not chi_text or not chi_text.strip():
        try:
            shutil.copyfile(templates.dpip_3stop_blank, output_path)
            return DPIPItemResult(
                output_path=output_path,
                status="complete",
                warnings=("Chinese text empty, used blank template",),
            )
        except Exception as exc:
            return DPIPItemResult(
                output_path=output_path,
                status="failed",
                warnings=(f"Failed to copy blank template: {exc}",),
            )
    
    # Remove marker separators
    inputChi = normalize_dpip_chinese(chi_text)
    inputEng = normalize_dpip_english(eng_text)
    
    try:
        # Select font size for Chinese text
        if len(inputChi) <= 8:
            font_chi = ImageFont.truetype(str(fonts.ms_jhenghei_bold), size=314)
        else:
            size = 314
            for i in range(8, 50):
                font_chi = ImageFont.truetype(str(fonts.ms_jhenghei_bold), size=size)
                if _textsize(inputChi, font_chi)[0] < 2561:
                    break
                else:
                    size -= 4 * i
        
        # Select font size for English text
        size = 142
        font_eng = ImageFont.truetype(str(fonts.ms_jhenghei_bold), size=size)
        while _textsize(inputEng, font_eng)[0] > 2561:
            size -= 1
            font_eng = ImageFont.truetype(str(fonts.ms_jhenghei_bold), size=size)
        
        # Render
        base_3stop = Image.new(mode="RGB", size=(2598, 558), color="#e1e6ed")
        draw_3stop = ImageDraw.Draw(base_3stop)
        draw_3stop.text((14, 164), text=inputChi, font=font_chi, fill="black", anchor="lm")
        draw_3stop.text((21, 463), text=inputEng, font=font_eng, fill="black", anchor="lm")
        base_3stop.save(str(output_path))
        
        return DPIPItemResult(output_path=output_path, status="complete")
        
    except Exception as exc:
        return DPIPItemResult(
            output_path=output_path,
            status="failed",
            warnings=(f"Failed to render 3-stop: {exc}",),
        )


def generate_dpip_5stop_item(
    chi_text: str,
    eng_text: str,
    output_stem: str,
    output_dir: Path | None = None,
    fonts: FontAssets | None = None,
    templates: TemplateAssets | None = None,
    *,
    target_path: Path | None = None,
) -> DPIPItemResult:
    """Generate 5-stop DPIP PNG file for one stop using the reference layout.
    
    Args:
        chi_text: Chinese text
        eng_text: English text
        output_stem: Normalized output filename stem
        output_dir: Output directory (deprecated, use target_path)
        fonts: Validated font assets
        templates: Validated template assets
        target_path: Complete target path for output (from export planner)
        
    Returns:
        DPIPItemResult
        
    Raises:
        DPIPGenerationError: If generation fails
    """
    if fonts is None or templates is None:
        raise DPIPGenerationError("fonts and templates are required")
    
    # Determine output path
    if target_path is not None:
        # Runtime export mode: use planner-provided target path
        output_path = target_path
        output_path.parent.mkdir(parents=True, exist_ok=True)
    else:
        # Legacy mode: construct path from output_dir and output_stem
        if output_dir is None:
            raise DPIPGenerationError("Either target_path or output_dir must be provided")
        output_dir.mkdir(parents=True, exist_ok=True)
        output_path = output_dir / f"{output_stem}.png"
    
    # Handle empty/malformed entries
    if not chi_text or not chi_text.strip():
        return DPIPItemResult(
            output_path=output_path,
            status="failed",
            warnings=("Chinese text empty, cannot generate 5-stop",),
        )
    
    inputChi = normalize_dpip_chinese(chi_text)
    
    try:
        base_5stop = Image.open(templates.dpip_5stop_base).convert("RGB")
        
        # Select font size for Chinese text
        size = 121
        font_chi = ImageFont.truetype(str(fonts.ms_jhenghei_bold), size=size)
        while _textsize(inputChi, font_chi)[0] > 1054 and size > 1:
            size -= 1
            font_chi = ImageFont.truetype(str(fonts.ms_jhenghei_bold), size=size)
        
        # Select font size for English text
        size = 65 if "@" in eng_text or "|" in eng_text else 79
        font_eng = ImageFont.truetype(str(fonts.ms_jhenghei_bold), size=size)
        inputEng = _process_5stop_english(eng_text, font_eng)
        while _textsize(inputEng, font_eng)[0] > 1680 and size > 1:
            size -= 1
            font_eng = ImageFont.truetype(str(fonts.ms_jhenghei_bold), size=size)
        
        # Render text
        draw_5stop = ImageDraw.Draw(base_5stop)
        
        # Render Chinese text with raqm fallback handling
        try:
            draw_5stop.text((547, 240), text=inputChi, font=font_chi, fill="black", anchor="mm")
        except Exception as chi_exc:
            # raqm_layout() can fail with very long text or complex scripts
            # Try again without anchor positioning as fallback
            if "raqm_layout" in str(chi_exc):
                try:
                    # Calculate manual positioning when anchor fails
                    bbox = font_chi.getbbox(inputChi)
                    x = 547 - (bbox[2] - bbox[0]) // 2
                    y = 240 - (bbox[3] - bbox[1]) // 2
                    draw_5stop.text((x, y), text=inputChi, font=font_chi, fill="black")
                except Exception:
                    raise chi_exc
            else:
                raise chi_exc
        
        # Render English text with raqm fallback handling
        try:
            draw_5stop.text((547, 457), text=inputEng, font=font_eng, fill="black", anchor="mm", align="center")
        except Exception as eng_exc:
            # raqm_layout() can fail with very long text
            # Try again without anchor positioning as fallback
            if "raqm_layout" in str(eng_exc):
                try:
                    # Calculate manual positioning when anchor fails
                    lines = inputEng.split('\n')
                    line_height = font_eng.size + 5
                    total_height = len(lines) * line_height
                    y = 457 - total_height // 2
                    for line in lines:
                        bbox = font_eng.getbbox(line)
                        x = 547 - (bbox[2] - bbox[0]) // 2
                        draw_5stop.text((x, y), text=line, font=font_eng, fill="black")
                        y += line_height
                except Exception:
                    raise eng_exc
            else:
                raise eng_exc
        
        base_5stop.save(str(output_path))
        
        return DPIPItemResult(output_path=output_path, status="complete")
        
    except Exception as exc:
        return DPIPItemResult(
            output_path=output_path,
            status="failed",
            warnings=(f"Failed to render 5-stop: {exc}",),
        )


FIRST_STOP_PAGE = 2
END_OVERLAY_ORIGIN = (0, 550)


def seed_dpip_trip_pages(
    trip_dir: Path,
    templates: TemplateAssets,
    leading_blanks: int,
    last_page: int,
    trailing_blanks: int,
    end_on_last: bool = False,
) -> list[Path]:
    """Write blank seed pages 00.. and blank pages after the last stop (reference copy_3stop/copy_5stop)."""
    written = []
    for page_index in [*range(leading_blanks), *range(last_page + 1, last_page + 1 + trailing_blanks)]:
        blank = trip_dir / f"{page_index:02d}.png"
        shutil.copyfile(templates.dpip_3stop_blank, blank)
        written.append(blank)
    if end_on_last:
        last = trip_dir / f"{last_page:02d}.png"
        with Image.open(last) as opened, Image.open(templates.dpip_5stop_end) as end:
            page = opened.convert("RGB")
            page.paste(end.convert("RGB"), END_OVERLAY_ORIGIN)
        page.save(last)
    return written
