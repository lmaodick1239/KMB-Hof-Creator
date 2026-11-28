"""Long DPIP texture generation for route, color, dot, and stop-list displays.

Generates PNG files faithful to reference implementations in DPIPv2:
- texGen_longRoute.py
- texGen_longColor.py
- texGen_longDot.py
- texGen_longStopList.py

Accepts DPIPLongInput for color/dot/stop-list to preserve GenList control lines,
raw line indices, roll points, and effective-stop duplication.
"""

import shutil
from contextlib import ExitStack, closing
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
from .dpip_long_input import DPIPLongInput


LONG_MAX_STOPS = 100
LONG_STOPS_PER_PAGE = 41


def long_page_count(served: int) -> int:
    """Legacy scalar page helper; rendering uses DPIPLongInput.page_count.

    41 stops per page, at most 3. With no stops or more than ``LONG_MAX_STOPS``
    they write one failed page-1 item instead, so this returns 1 there.
    """
    if served > LONG_MAX_STOPS:
        return 1
    return max(1, -(-served // LONG_STOPS_PER_PAGE))


class DPIPLongGenerationError(TextureError):
    """Raised when DPIP long generation fails."""


@dataclass(frozen=True)
class DPIPLongItemResult:
    """Result of DPIP long texture generation for one item."""

    output_path: Path
    status: Literal["complete", "failed"]
    warnings: tuple[str, ...] = ()


def _textsize(text_string: str, font: ImageFont.FreeTypeFont) -> tuple[int, int]:
    """Get text bounding box size with getbbox() fallback."""
    try:
        bbox = font.getmask(text_string).getbbox()
        if bbox is None:
            return (0, 0)
        return (bbox[2], bbox[3])
    except Exception:
        # Fallback to getbbox() for raqm_layout failures
        bbox = font.getbbox(text_string)
        if bbox is None:
            return (0, 0)
        return (bbox[2] - bbox[0], bbox[3] - bbox[1])


def _auto_scale_text(
    text: str,
    initial_size: int,
    max_width: int,
    font_path: str,
    *,
    bbox_width: bool = False,
) -> ImageFont.FreeTypeFont:
    """Fit text at any positive font size, failing if no size fits.

    Raises:
        Exception: If font cannot be loaded or text measurement fails
    """
    try:
        size = initial_size
        font = ImageFont.truetype(font_path, size=size)
        while True:
            if bbox_width:
                bounds = font.getbbox(text)
                width = bounds[2] - bounds[0]
            else:
                width = _textsize(text, font)[0]
            if width <= max_width:
                return font
            if size <= 1:
                raise DPIPLongGenerationError("Text cannot fit at the minimum font size")
            size -= 1
            font = ImageFont.truetype(font_path, size=size)
    except Exception as exc:
        # Re-raise to be caught by caller
        raise Exception(f"Failed to load font from {font_path}: {exc}") from exc


def generate_dpip_long_route(
    route_text: str,
    destination_tc: str,
    destination_en: str,
    output_stem: str,
    fonts: FontAssets | None = None,
    templates: TemplateAssets | None = None,
    *,
    target_path: Path,
) -> DPIPLongItemResult:
    """Generate long-route DPIP PNG file.

    Renders route text and destination on long-route template.
    Based on reference texGen_longRoute.py logic.

    Args:
        route_text: Route number/identifier
        destination_tc: Chinese destination name
        destination_en: English destination name
        output_stem: Unused; the caller picks the output path from the asset stem
        fonts: Validated font assets
        templates: Validated template assets
        target_path: Complete target path for output (from export planner)

    Returns:
        DPIPLongItemResult
    """
    if fonts is None or templates is None:
        raise DPIPLongGenerationError("fonts and templates are required")

    output_path = target_path
    output_path.parent.mkdir(parents=True, exist_ok=True)

    # Handle empty inputs
    if not route_text or not route_text.strip():
        return DPIPLongItemResult(
            output_path=output_path,
            status="failed",
            warnings=("Route text empty, cannot generate long-route",),
        )

    if not destination_tc or not destination_tc.strip():
        return DPIPLongItemResult(
            output_path=output_path,
            status="failed",
            warnings=("Destination Chinese text empty, cannot generate long-route",),
        )

    # Normalize destination
    dest_chi = normalize_dpip_chinese(destination_tc)
    dest_eng = normalize_dpip_english(destination_en).upper()

    images = ExitStack()
    try:
        # Open base template (reference: Image.open('Template 2023/longRoute_Base.png'))
        with closing(Image.open(templates.dpip_long_route_base)) as template:
            base = images.enter_context(closing(template.copy()))
        draw = ImageDraw.Draw(base)

        font_path = str(fonts.ms_jhenghei_bold)

        # Draw route and destination in multiple positions (reference has 4 sections)
        # Text fill is #e1e6ed on the template artwork

        # Position 1: Top section (reference lines 36-38)
        font_route_1 = _auto_scale_text(route_text, 111, 278, font_path)
        draw.text((1593, 76), text=route_text, font=font_route_1, fill="#e1e6ed", anchor="mm")

        font_chi_1 = _auto_scale_text(dest_chi, 89, 614, font_path)
        draw.text((1970, 52), text=dest_chi, font=font_chi_1, fill="#e1e6ed", anchor="lm")

        font_eng_1 = _auto_scale_text(dest_eng, 38, 626, font_path)
        draw.text((1970, 127), text=dest_eng, font=font_eng_1, fill="#e1e6ed", anchor="lm")

        # Position 2 (reference lines 40-41)
        font_route_2 = _auto_scale_text(route_text, 119, 268, font_path)
        draw.text((1539, 247), text=route_text, font=font_route_2, fill="#e1e6ed", anchor="mm")

        font_chi_2 = _auto_scale_text(dest_chi, 94, 713, font_path)
        draw.text((1926, 254), text=dest_chi, font=font_chi_2, fill="#e1e6ed", anchor="lm")

        # Position 3 (reference lines 43-44)
        font_route_3 = _auto_scale_text(route_text, 119, 268, font_path)
        draw.text((1364, 414), text=route_text, font=font_route_3, fill="#e1e6ed", anchor="mm")

        font_eng_3 = _auto_scale_text(dest_eng, 55, 904, font_path)
        draw.text((1744, 419), text=dest_eng, font=font_eng_3, fill="#e1e6ed", anchor="lm")

        # Position 4 (with length-based layout, reference lines 46-54)
        font_route_4 = _auto_scale_text(route_text, 131, 268, font_path)
        draw.text((1196, 587), text=route_text, font=font_route_4, fill="#e1e6ed", anchor="mm")

        if len(dest_chi) > 6:
            font_chi_4 = _auto_scale_text(dest_chi, 89, 535, font_path)
            draw.text((1597, 580), text=dest_chi, font=font_chi_4, fill="#e1e6ed", anchor="lm")

            font_eng_4 = _auto_scale_text(dest_eng, 61, 921, font_path)
            draw.text((2148, 582), text=dest_eng, font=font_eng_4, fill="#e1e6ed", anchor="lm")
        else:
            font_chi_4 = ImageFont.truetype(font_path, size=89)
            chi_width = _textsize(dest_chi, font_chi_4)[0]
            draw.text((1597, 580), text=dest_chi, font=font_chi_4, fill="#e1e6ed", anchor="lm")

            font_eng_4 = _auto_scale_text(dest_eng, 61, 1452 - chi_width, font_path)
            draw.text((1611 + chi_width, 582), text=dest_eng, font=font_eng_4, fill="#e1e6ed", anchor="lm")

        base.save(str(output_path))
        return DPIPLongItemResult(output_path=output_path, status="complete")

    except Exception as exc:
        return DPIPLongItemResult(
            output_path=output_path,
            status="failed",
            warnings=(f"Failed to render long-route: {exc}",),
        )
    finally:
        images.close()


def generate_dpip_long_color(
    dpip_input: DPIPLongInput,
    output_stem: str,
    output_dir: Path,
    fonts: FontAssets | None,
    templates: TemplateAssets,
) -> list[DPIPLongItemResult]:
    """Generate long-color DPIP PNG files (1-3 pages).

    Renders grey color bar showing route progress with roll gaps and effective-stop duplication.
    Based on reference texGen_longColor.py logic.

    Args:
        dpip_input: DPIPLongInput with lines, effective_stops, translations
        output_stem: Normalized output filename stem
        output_dir: Output directory
        fonts: Validated font assets
        templates: Validated template assets

    Returns:
        List of DPIPLongItemResult (1-3 pages based on step count)
    """
    output_dir.mkdir(parents=True, exist_ok=True)

    # Enforce maximum 100 raw lines
    if len(dpip_input.lines) > LONG_MAX_STOPS:
        output_path = output_dir / f"{output_stem}.png"
        return [DPIPLongItemResult(
            output_path=output_path,
            status="failed",
            warnings=(f"Route has {len(dpip_input.lines)} raw lines, exceeds maximum 100",),
        )]

    # Handle empty sequence
    if len(dpip_input.lines) == 0:
        output_path = output_dir / f"{output_stem}.png"
        return [DPIPLongItemResult(
            output_path=output_path,
            status="failed",
            warnings=("No lines, cannot generate long-color",),
        )]

    images = ExitStack()
    try:
        # Get step list with roll gaps and effective-stop duplication
        step_list = dpip_input.steps("color")

        # Open base template (reference: Image.open('Template 2023/longColor_Base.png'))
        with closing(Image.open(templates.dpip_long_color_base)) as template:
            img_base = images.enter_context(closing(template.copy()))
        grey = (116, 120, 119)

        # Draw grey columns based on step values (reference lines 50-56)
        pos_x = 0
        for step in step_list:
            # Draw column from 0 to step+1 (reference: for c2 in range(0,step+1))
            for c1 in range(pos_x, pos_x + 2):
                for c2 in range(0, step + 1):
                    if c1 < img_base.width and c2 < img_base.height:
                        img_base.putpixel((c1, c2), grey)
            pos_x += 2

        # Save pages based on step count (reference lines 60-65)
        results = []
        page_count = dpip_input.page_count("color")
        for page in range(1, page_count + 1):
            output_path = output_dir / (f"{output_stem}.png" if page == 1 else f"{output_stem}_{page}.png")
            if page == 1:
                img_base.save(str(output_path))
            else:
                shutil.copyfile(results[0].output_path, output_path)
            results.append(DPIPLongItemResult(output_path=output_path, status="complete"))

        return results

    except Exception as exc:
        output_path = output_dir / f"{output_stem}.png"
        return [DPIPLongItemResult(
            output_path=output_path,
            status="failed",
            warnings=(f"Failed to render long-color: {exc}",),
        )]
    finally:
        images.close()


def generate_dpip_long_dot(
    dpip_input: DPIPLongInput,
    output_stem: str,
    output_dir: Path,
    fonts: FontAssets | None,
    templates: TemplateAssets,
) -> list[DPIPLongItemResult]:
    """Generate long-dot DPIP PNG files (1-3 pages).

    Renders dot markers showing stop positions with roll offset and effective-stop duplication.
    Based on reference texGen_longDot.py logic.

    Args:
        dpip_input: DPIPLongInput with lines, effective_stops, translations
        output_stem: Normalized output filename stem
        output_dir: Output directory
        fonts: Validated font assets
        templates: Validated template assets

    Returns:
        List of DPIPLongItemResult (1-3 pages based on step count)
    """
    output_dir.mkdir(parents=True, exist_ok=True)

    # Enforce maximum 100 raw lines
    if len(dpip_input.lines) > LONG_MAX_STOPS:
        output_path = output_dir / f"{output_stem}.png"
        return [DPIPLongItemResult(
            output_path=output_path,
            status="failed",
            warnings=(f"Route has {len(dpip_input.lines)} raw lines, exceeds maximum 100",),
        )]

    # Handle empty sequence
    if len(dpip_input.lines) == 0:
        output_path = output_dir / f"{output_stem}.png"
        return [DPIPLongItemResult(
            output_path=output_path,
            status="failed",
            warnings=("No lines, cannot generate long-dot",),
        )]

    images = ExitStack()
    try:
        # Get step list with roll offset and effective-stop duplication
        step_list = dpip_input.steps("dot")

        # Create transparent base canvas (reference line 45)
        img_base = images.enter_context(closing(Image.new(mode="RGBA", size=(2048, 7200), color=(0, 0, 0, 0))))

        # Open dot template (reference line 46)
        with closing(Image.open(templates.dpip_long_dot)) as template:
            img_dot = images.enter_context(closing(template.copy()))

        # Place dots based on step values (reference lines 48-52)
        pos_y = 144
        for step in step_list:
            # X position from step value (reference: 25 + step*49)
            pos_x = 25 + step * 49
            img_base.paste(img_dot, (pos_x, pos_y))
            pos_y += 72

        # Save pages based on step count (reference lines 54-61)
        results = []
        page_count = dpip_input.page_count("dot")
        for page in range(1, page_count + 1):
            output_path = output_dir / (f"{output_stem}.png" if page == 1 else f"{output_stem}_{page}.png")
            if page == 1:
                img_base.save(str(output_path))
            else:
                shutil.copyfile(results[0].output_path, output_path)
            results.append(DPIPLongItemResult(output_path=output_path, status="complete"))

        return results

    except Exception as exc:
        output_path = output_dir / f"{output_stem}.png"
        return [DPIPLongItemResult(
            output_path=output_path,
            status="failed",
            warnings=(f"Failed to render long-dot: {exc}",),
        )]
    finally:
        images.close()


def generate_dpip_long_stop_list(
    dpip_input: DPIPLongInput,
    output_stem: str,
    output_dir: Path | None = None,
    fonts: FontAssets | None = None,
    templates: TemplateAssets | None = None,
    *,
    target_dir: Path | None = None,
) -> list[DPIPLongItemResult]:
    """Generate long-stop-list DPIP PNG files (1-3 pages).

    Renders full stop list with Chinese and English names, control markers, and chrome.
    Based on reference texGen_longStopList.py logic.

    Args:
        dpip_input: DPIPLongInput with lines, effective_stops, translations
        output_stem: Normalized output filename stem
        output_dir: Output directory (deprecated, use target_dir)
        fonts: Validated font assets
        templates: Validated template assets
        target_dir: Target directory for numbered pages (from export planner)

    Returns:
        List of DPIPLongItemResult (1-3 pages based on raw line count)
    """
    if fonts is None or templates is None:
        raise DPIPLongGenerationError("fonts and templates are required")

    # Determine base directory
    if target_dir is not None:
        # Runtime export mode: use planner-provided directory
        base_dir = target_dir
        base_dir.mkdir(parents=True, exist_ok=True)
        use_numbered_pages = True
    else:
        # Legacy mode: construct from output_dir
        if output_dir is None:
            raise DPIPLongGenerationError("Either target_dir or output_dir must be provided")
        base_dir = output_dir
        base_dir.mkdir(parents=True, exist_ok=True)
        use_numbered_pages = False

    # Enforce maximum 100 raw lines
    if len(dpip_input.lines) > LONG_MAX_STOPS:
        if use_numbered_pages:
            output_path = base_dir / "01.png"
        else:
            output_path = base_dir / f"{output_stem}.png"
        return [DPIPLongItemResult(
            output_path=output_path,
            status="failed",
            warnings=(f"Route has {len(dpip_input.lines)} raw lines, exceeds maximum 100",),
        )]

    # Handle empty sequence
    if len(dpip_input.lines) == 0:
        if use_numbered_pages:
            output_path = base_dir / "01.png"
        else:
            output_path = base_dir / f"{output_stem}.png"
        return [DPIPLongItemResult(
            output_path=output_path,
            status="failed",
            warnings=("No lines, cannot generate long-stop-list",),
        )]

    images = ExitStack()
    try:
        # Reference heights for each row (from texGen_longStopList.py line 11)
        height_list = [
            34, 106, 177, 249, 321, 392, 464, 535, 607, 678, 750, 821, 893, 964,
            1036, 1108, 1179, 1251, 1322, 1394, 1465, 1537, 1608, 1680, 1751,
            1823, 1894, 1966, 2038, 2109, 2181, 2252, 2324, 2395, 2467, 2538,
            2610, 2681, 2753, 2825, 2896, 2968
        ]

        # Load paste templates (reference lines 30-34)
        parts = []
        for path in (templates.dpip_long_stop_head, templates.dpip_long_stop_stop,
                     templates.dpip_long_stop_pass, templates.dpip_long_stop_end,
                     templates.dpip_long_stop_row):
            with closing(Image.open(path)) as template:
                parts.append(images.enter_context(closing(template.copy())))
        paste_head, paste_stop, paste_pass, paste_end, paste_row = parts

        # Split lines into pages (41 per page, reference lines 51-63)
        page_count = dpip_input.page_count("stop_list")
        set_process = []
        raw_lines = dpip_input.lines
        if page_count >= 3:
            set_process.append(raw_lines[0:41])
            set_process.append(raw_lines[41:82])
            set_process.append(raw_lines[82:])
        elif page_count >= 2:
            set_process.append(raw_lines[0:41])
            set_process.append(raw_lines[41:])
        else:
            set_process.append(raw_lines[:])

        font_path = str(fonts.ms_jhenghei_bold)
        results = []

        for set_dex, itn in enumerate(set_process):
            # Create base canvas (reference line 68)
            with closing(Image.new(mode="RGBA", size=(1906, 3002), color=(225, 230, 237, 255))) as img_base:
                draw_base = ImageDraw.Draw(img_base)

                # Track whether inside a stop block (reference line 70-73)
                inside = (set_dex != 0)

                for itn_ct in range(len(itn)):
                    if itn_ct >= len(height_list):
                        break

                    # Paste row separator if inside and height difference is 72 (reference line 75-76)
                    if inside and itn_ct > 0 and (height_list[itn_ct] - height_list[itn_ct - 1] == 72):
                        img_base.paste(paste_row, (0, height_list[itn_ct] - 1))

                    line = itn[itn_ct].rstrip('\r\n')

                    # Handle control markers (reference lines 77-100)
                    if line == '-':
                        # Start of stop block
                        inside = True
                        img_base.paste(paste_stop, (0, height_list[itn_ct]))
                        img_base.paste(paste_head, (0, height_list[itn_ct] - 29))

                    elif line == '=':
                        # End of stop block
                        inside = False
                        img_base.paste(paste_end, (0, height_list[itn_ct] - 6))

                    elif line == '':
                        # Pass row (newline within stop block)
                        if inside:
                            img_base.paste(paste_pass, (0, height_list[itn_ct]))

                    elif inside:
                        # Stop or dot row
                        img_base.paste(paste_stop, (0, height_list[itn_ct]))

                        if line == '.':
                            # Dot row (reference line 87-88)
                            font_chi = _auto_scale_text(".", 50, 790, font_path, bbox_width=True)
                            draw_base.text((131, height_list[itn_ct] + 35), text=".", font=font_chi, fill=(0, 0, 0, 0), anchor="lm")

                            font_eng = _auto_scale_text(".", 48, 790, font_path, bbox_width=True)
                            draw_base.text((1080, height_list[itn_ct] + 35), text=".", font=font_eng, fill=(0, 0, 0, 0), anchor="lm")
                        else:
                            # Stop name row (reference line 90-96)
                            try:
                                chi_name, eng_name = dpip_input.translations[line]
                                chi_name = chi_name.replace('@', '')
                                eng_name = eng_name.replace('@', ' ')
                            except KeyError:
                                chi_name, eng_name = '-', '-'

                            font_chi = _auto_scale_text(chi_name, 50, 790, font_path, bbox_width=True)
                            draw_base.text((131, height_list[itn_ct] + 35), text=chi_name, font=font_chi, fill=(0, 0, 0, 0), anchor="lm")

                            font_eng = _auto_scale_text(eng_name, 48, 790, font_path, bbox_width=True)
                            draw_base.text((1080, height_list[itn_ct] + 35), text=eng_name, font=font_eng, fill=(0, 0, 0, 0), anchor="lm")

                # Save page with appropriate naming (reference lines 102-111)
                if use_numbered_pages:
                    # Runtime export: numbered pages (01.png, 02.png, ...)
                    output_path = base_dir / f"{set_dex + 1:02d}.png"
                else:
                    # Legacy mode: suffixed names
                    if set_dex == 2:
                        output_path = base_dir / f"{output_stem}_3.png"
                    elif set_dex == 1:
                        output_path = base_dir / f"{output_stem}_2.png"
                    else:
                        output_path = base_dir / f"{output_stem}.png"

                img_base.save(str(output_path))
            # ImageDraw also retains the pixel buffer between pages.
            draw_base = None
            results.append(DPIPLongItemResult(output_path=output_path, status="complete"))

        return results

    except Exception as exc:
        if use_numbered_pages:
            output_path = base_dir / "01.png"
        else:
            output_path = base_dir / f"{output_stem}.png"
        return [DPIPLongItemResult(
            output_path=output_path,
            status="failed",
            warnings=(f"Failed to render long-stop-list: {exc}",),
        )]
    finally:
        images.close()
