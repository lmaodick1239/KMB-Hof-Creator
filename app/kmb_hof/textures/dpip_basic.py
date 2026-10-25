"""Basic DPIP texture generation for 8-word, 3-stop, and 5-stop displays.

Generates PNG files matching reference canvas dimensions and template selection.
"""

import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from PIL import Image, ImageDraw, ImageFont

from .common import FontAssets, TemplateAssets, TextureError


class DPIPGenerationError(TextureError):
    """Raised when DPIP generation fails."""


@dataclass(frozen=True)
class DPIPItemResult:
    """Result of DPIP texture generation for one item."""
    
    output_path: Path
    status: Literal["complete", "failed"]
    warnings: tuple[str, ...] = ()


def _textsize(text_string: str, font: ImageFont.FreeTypeFont) -> tuple[int, int]:
    """Get text bounding box size."""
    bbox = font.getmask(text_string).getbbox()
    if bbox is None:
        return (0, 0)
    return (bbox[2], bbox[3])


def generate_dpip_8word_item(
    stop_name: str,
    chi_text: str,
    output_stem: str,
    output_dir: Path,
    fonts: FontAssets,
    templates: TemplateAssets,
) -> list[DPIPItemResult]:
    """Generate 8-word DPIP PNG files for one stop.
    
    Args:
        stop_name: Stop name (may have marker prefix)
        chi_text: Chinese text with @ separators
        output_stem: Normalized output filename stem
        output_dir: Output directory
        fonts: Validated font assets
        templates: Validated template assets
        
    Returns:
        List of DPIPItemResult for each page
        
    Raises:
        DPIPGenerationError: If generation fails
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    
    # Handle special _DINGDONG case
    if stop_name.upper().startswith("_DINGDONG"):
        output_path = output_dir / f"{output_stem}.png"
        try:
            shutil.copyfile(templates.dpip_rail, output_path)
            return [DPIPItemResult(output_path=output_path, status="complete")]
        except Exception as exc:
            raise DPIPGenerationError(f"Failed to copy rail template: {exc}") from exc
    
    # Split Chinese text by @ separator
    if chi_text == "":
        segments = [""]
    else:
        segments = chi_text.split("@")
    
    results = []
    font_chi = ImageFont.truetype(str(fonts.ms_jhenghei_bold), size=135)
    
    for idx, word in enumerate(segments):
        # Build output name with page suffix
        page_suffix = "" if idx == 0 else f"_{idx + 1}"
        output_name = f"{output_stem}{page_suffix}.png"
        output_path = output_dir / output_name
        
        # Use rail template for empty pages
        if word == "":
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
    output_dir: Path,
    fonts: FontAssets,
    templates: TemplateAssets,
) -> DPIPItemResult:
    """Generate 3-stop DPIP PNG file for one stop.
    
    Args:
        chi_text: Chinese text
        eng_text: English text
        output_stem: Normalized output filename stem
        output_dir: Output directory
        fonts: Validated font assets
        templates: Validated template assets
        
    Returns:
        DPIPItemResult
        
    Raises:
        DPIPGenerationError: If generation fails
    """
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
    inputChi = chi_text.replace("@", "")
    inputEng = eng_text.replace("@", " ")
    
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
    output_dir: Path,
    fonts: FontAssets,
    templates: TemplateAssets,
) -> DPIPItemResult:
    """Generate 5-stop DPIP PNG file for one stop.
    
    Reference canvas: (2598, 1395)
    Uses base_5stop and end_5stop templates.
    
    Args:
        chi_text: Chinese text
        eng_text: English text
        output_stem: Normalized output filename stem
        output_dir: Output directory
        fonts: Validated font assets
        templates: Validated template assets
        
    Returns:
        DPIPItemResult
        
    Raises:
        DPIPGenerationError: If generation fails
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = output_dir / f"{output_stem}.png"
    
    # Handle empty/malformed entries
    if not chi_text or not chi_text.strip():
        return DPIPItemResult(
            output_path=output_path,
            status="failed",
            warnings=("Chinese text empty, cannot generate 5-stop",),
        )
    
    # Remove marker separators
    inputChi = chi_text.replace("@", "")
    inputEng = eng_text.replace("@", " ")
    
    try:
        # Load templates
        base_template = Image.open(templates.dpip_5stop_base)
        end_template = Image.open(templates.dpip_5stop_end)
        
        # Create canvas
        base_5stop = Image.new(mode="RGB", size=(2598, 1395), color="#e1e6ed")
        
        # Paste templates
        base_5stop.paste(base_template, (0, 0))
        base_5stop.paste(end_template, (0, 1088))
        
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
        
        # Render text
        draw_5stop = ImageDraw.Draw(base_5stop)
        draw_5stop.text((14, 1001), text=inputChi, font=font_chi, fill="black", anchor="lm")
        draw_5stop.text((21, 1300), text=inputEng, font=font_eng, fill="black", anchor="lm")
        base_5stop.save(str(output_path))
        
        return DPIPItemResult(output_path=output_path, status="complete")
        
    except Exception as exc:
        return DPIPItemResult(
            output_path=output_path,
            status="failed",
            warnings=(f"Failed to render 5-stop: {exc}",),
        )
