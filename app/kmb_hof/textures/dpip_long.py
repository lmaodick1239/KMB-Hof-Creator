"""Long DPIP texture generation for route, color, dot, and stop-list displays.

Generates PNG files for long-route displays without runtime GenList/effectiveStops dependencies.
Enforces maximum 100 served stops and reports excess as family/item failures.
"""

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
from ..models import RouteView, StopRecord


class DPIPLongGenerationError(TextureError):
    """Raised when DPIP long generation fails."""


@dataclass(frozen=True)
class DPIPLongItemResult:
    """Result of DPIP long texture generation for one item."""
    
    output_path: Path
    status: Literal["complete", "failed"]
    warnings: tuple[str, ...] = ()


def _textsize(text_string: str, font: ImageFont.FreeTypeFont) -> tuple[int, int]:
    """Get text bounding box size."""
    bbox = font.getmask(text_string).getbbox()
    if bbox is None:
        return (0, 0)
    return (bbox[2], bbox[3])


def _auto_scale_text(
    text: str,
    initial_size: int,
    max_width: int,
    font_path: str,
) -> ImageFont.FreeTypeFont:
    """Auto-scale font to fit text within max width.
    
    Raises:
        Exception: If font cannot be loaded or text measurement fails
    """
    try:
        size = initial_size
        font = ImageFont.truetype(font_path, size=size)
        while _textsize(text, font)[0] > max_width and size > 10:
            size -= 1
            font = ImageFont.truetype(font_path, size=size)
        return font
    except Exception as exc:
        # Re-raise to be caught by caller
        raise Exception(f"Failed to load font from {font_path}: {exc}") from exc


def generate_dpip_long_route(
    route_text: str,
    destination_tc: str,
    destination_en: str,
    output_stem: str,
    output_dir: Path | None = None,
    fonts: FontAssets | None = None,
    templates: TemplateAssets | None = None,
    *,
    target_path: Path | None = None,
) -> DPIPLongItemResult:
    """Generate long-route DPIP PNG file.
    
    Renders route text and destination on long-route template.
    Based on reference texGen_longRoute.py logic.
    
    Args:
        route_text: Route number/identifier
        destination_tc: Chinese destination name
        destination_en: English destination name
        output_stem: Normalized output filename stem
        output_dir: Output directory (deprecated, use target_path)
        fonts: Validated font assets
        templates: Validated template assets
        target_path: Complete target path for output (from export planner)
        
    Returns:
        DPIPLongItemResult
    """
    if fonts is None or templates is None:
        raise DPIPLongGenerationError("fonts and templates are required")
    
    # Determine output path
    if target_path is not None:
        # Runtime export mode: use planner-provided target path
        output_path = target_path
        output_path.parent.mkdir(parents=True, exist_ok=True)
    else:
        # Legacy mode: construct path from output_dir and output_stem
        if output_dir is None:
            raise DPIPLongGenerationError("Either target_path or output_dir must be provided")
        output_dir.mkdir(parents=True, exist_ok=True)
        output_path = output_dir / f"{output_stem}.png"
    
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
    
    try:
        # Create base canvas (assuming standard dimensions from reference)
        base = Image.new(mode="RGB", size=(2598, 755), color="#e1e6ed")
        draw = ImageDraw.Draw(base)
        
        font_path = str(fonts.ms_jhenghei_bold)
        
        # Draw route and destination in multiple positions (reference has 4 sections)
        # Position 1: Top section
        font_route_1 = _auto_scale_text(route_text, 111, 278, font_path)
        draw.text((1593, 76), text=route_text, font=font_route_1, fill="black", anchor="mm")
        
        font_chi_1 = _auto_scale_text(dest_chi, 89, 614, font_path)
        draw.text((1970, 52), text=dest_chi, font=font_chi_1, fill="black", anchor="lm")
        
        font_eng_1 = _auto_scale_text(dest_eng, 38, 626, font_path)
        draw.text((1970, 127), text=dest_eng, font=font_eng_1, fill="black", anchor="lm")
        
        # Position 2
        font_route_2 = _auto_scale_text(route_text, 119, 268, font_path)
        draw.text((1539, 247), text=route_text, font=font_route_2, fill="black", anchor="mm")
        
        font_chi_2 = _auto_scale_text(dest_chi, 94, 713, font_path)
        draw.text((1926, 254), text=dest_chi, font=font_chi_2, fill="black", anchor="lm")
        
        # Position 3
        font_route_3 = _auto_scale_text(route_text, 119, 268, font_path)
        draw.text((1364, 414), text=route_text, font=font_route_3, fill="black", anchor="mm")
        
        font_eng_3 = _auto_scale_text(dest_eng, 55, 904, font_path)
        draw.text((1744, 419), text=dest_eng, font=font_eng_3, fill="black", anchor="lm")
        
        # Position 4 (with length-based layout)
        font_route_4 = _auto_scale_text(route_text, 131, 268, font_path)
        draw.text((1196, 587), text=route_text, font=font_route_4, fill="black", anchor="mm")
        
        if len(dest_chi) > 6:
            font_chi_4 = _auto_scale_text(dest_chi, 89, 535, font_path)
            draw.text((1597, 580), text=dest_chi, font=font_chi_4, fill="black", anchor="lm")
            
            font_eng_4 = _auto_scale_text(dest_eng, 61, 921, font_path)
            draw.text((2148, 582), text=dest_eng, font=font_eng_4, fill="black", anchor="lm")
        else:
            font_chi_4 = ImageFont.truetype(font_path, size=89)
            chi_width = _textsize(dest_chi, font_chi_4)[0]
            draw.text((1597, 580), text=dest_chi, font=font_chi_4, fill="black", anchor="lm")
            
            font_eng_4 = _auto_scale_text(dest_eng, 61, 1452 - chi_width, font_path)
            draw.text((1611 + chi_width, 582), text=dest_eng, font=font_eng_4, fill="black", anchor="lm")
        
        base.save(str(output_path))
        return DPIPLongItemResult(output_path=output_path, status="complete")
        
    except Exception as exc:
        return DPIPLongItemResult(
            output_path=output_path,
            status="failed",
            warnings=(f"Failed to render long-route: {exc}",),
        )


def generate_dpip_long_color(
    served_stops: tuple[StopRecord, ...],
    output_stem: str,
    output_dir: Path,
    fonts: FontAssets,
    templates: TemplateAssets,
) -> list[DPIPLongItemResult]:
    """Generate long-color DPIP PNG files (1-3 pages).
    
    Renders grey color bar showing route progress.
    Based on reference texGen_longColor.py logic.
    
    Args:
        served_stops: Tuple of served stop records (excluding control records)
        output_stem: Normalized output filename stem
        output_dir: Output directory
        fonts: Validated font assets
        templates: Validated template assets
        
    Returns:
        List of DPIPLongItemResult (1-3 pages based on stop count)
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    
    # Enforce maximum 100 served stops
    if len(served_stops) > 100:
        output_path = output_dir / f"{output_stem}.png"
        return [DPIPLongItemResult(
            output_path=output_path,
            status="failed",
            warnings=(f"Route has {len(served_stops)} served stops, exceeds maximum 100",),
        )]
    
    # Handle empty sequence
    if len(served_stops) == 0:
        output_path = output_dir / f"{output_stem}.png"
        return [DPIPLongItemResult(
            output_path=output_path,
            status="failed",
            warnings=("No served stops, cannot generate long-color",),
        )]
    
    try:
        # Create base image (grey color bar)
        grey = (116, 120, 119)
        img_base = Image.new(mode="RGB", size=(2048, 100), color="#e1e6ed")
        
        # Calculate positions for each stop (2 pixels per stop)
        pos_x = 0
        for idx in range(len(served_stops)):
            # Draw grey column for this stop
            for x in range(pos_x, pos_x + 2):
                for y in range(0, 100):
                    if x < img_base.width and y < img_base.height:
                        img_base.putpixel((x, y), grey)
            pos_x += 2
        
        # Save pages based on stop count
        results = []
        output_path = output_dir / f"{output_stem}.png"
        img_base.save(str(output_path))
        results.append(DPIPLongItemResult(output_path=output_path, status="complete"))
        
        # Page 2 for > 41 stops
        if len(served_stops) > 41:
            output_path_2 = output_dir / f"{output_stem}_2.png"
            img_base.save(str(output_path_2))
            results.append(DPIPLongItemResult(output_path=output_path_2, status="complete"))
        
        # Page 3 for > 82 stops
        if len(served_stops) > 82:
            output_path_3 = output_dir / f"{output_stem}_3.png"
            img_base.save(str(output_path_3))
            results.append(DPIPLongItemResult(output_path=output_path_3, status="complete"))
        
        return results
        
    except Exception as exc:
        output_path = output_dir / f"{output_stem}.png"
        return [DPIPLongItemResult(
            output_path=output_path,
            status="failed",
            warnings=(f"Failed to render long-color: {exc}",),
        )]


def generate_dpip_long_dot(
    served_stops: tuple[StopRecord, ...],
    output_stem: str,
    output_dir: Path,
    fonts: FontAssets,
    templates: TemplateAssets,
) -> list[DPIPLongItemResult]:
    """Generate long-dot DPIP PNG files (1-3 pages).
    
    Renders dot markers showing stop positions.
    Based on reference texGen_longDot.py logic.
    
    Args:
        served_stops: Tuple of served stop records (excluding control records)
        output_stem: Normalized output filename stem
        output_dir: Output directory
        fonts: Validated font assets
        templates: Validated template assets
        
    Returns:
        List of DPIPLongItemResult (1-3 pages based on stop count)
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    
    # Enforce maximum 100 served stops
    if len(served_stops) > 100:
        output_path = output_dir / f"{output_stem}.png"
        return [DPIPLongItemResult(
            output_path=output_path,
            status="failed",
            warnings=(f"Route has {len(served_stops)} served stops, exceeds maximum 100",),
        )]
    
    # Handle empty sequence
    if len(served_stops) == 0:
        output_path = output_dir / f"{output_stem}.png"
        return [DPIPLongItemResult(
            output_path=output_path,
            status="failed",
            warnings=("No served stops, cannot generate long-dot",),
        )]
    
    try:
        # Create transparent base canvas
        img_base = Image.new(mode="RGBA", size=(2048, 7200), color=(0, 0, 0, 0))
        
        # Create simple dot marker (10x10 grey circle)
        dot_size = 10
        dot_img = Image.new(mode="RGBA", size=(dot_size, dot_size), color=(0, 0, 0, 0))
        dot_draw = ImageDraw.Draw(dot_img)
        dot_draw.ellipse([0, 0, dot_size-1, dot_size-1], fill=(116, 120, 119, 255))
        
        # Place dots for each stop
        pos_y = 144
        for idx in range(len(served_stops)):
            # Horizontal position based on stop index
            pos_x = 25 + (idx % 42) * 49
            img_base.paste(dot_img, (pos_x, pos_y))
            pos_y += 72
        
        # Save pages based on stop count
        results = []
        output_path = output_dir / f"{output_stem}.png"
        img_base.save(str(output_path))
        results.append(DPIPLongItemResult(output_path=output_path, status="complete"))
        
        # Page 2 for > 41 stops
        if len(served_stops) > 41:
            output_path_2 = output_dir / f"{output_stem}_2.png"
            img_base.save(str(output_path_2))
            results.append(DPIPLongItemResult(output_path=output_path_2, status="complete"))
        
        # Page 3 for > 82 stops
        if len(served_stops) > 82:
            output_path_3 = output_dir / f"{output_stem}_3.png"
            img_base.save(str(output_path_3))
            results.append(DPIPLongItemResult(output_path=output_path_3, status="complete"))
        
        return results
        
    except Exception as exc:
        output_path = output_dir / f"{output_stem}.png"
        return [DPIPLongItemResult(
            output_path=output_path,
            status="failed",
            warnings=(f"Failed to render long-dot: {exc}",),
        )]


def generate_dpip_long_stop_list(
    served_stops: tuple[StopRecord, ...],
    output_stem: str,
    output_dir: Path | None = None,
    fonts: FontAssets | None = None,
    templates: TemplateAssets | None = None,
    *,
    target_dir: Path | None = None,
) -> list[DPIPLongItemResult]:
    """Generate long-stop-list DPIP PNG files (1-3 pages).
    
    Renders full stop list with Chinese and English names.
    Based on reference texGen_longStopList.py logic.
    
    Args:
        served_stops: Tuple of served stop records (excluding control records)
        output_stem: Normalized output filename stem
        output_dir: Output directory (deprecated, use target_dir)
        fonts: Validated font assets
        templates: Validated template assets
        target_dir: Target directory for numbered pages (from export planner)
        
    Returns:
        List of DPIPLongItemResult (1-3 pages based on stop count)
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
    
    # Enforce maximum 100 served stops
    if len(served_stops) > 100:
        if use_numbered_pages:
            output_path = base_dir / "01.png"
        else:
            output_path = base_dir / f"{output_stem}.png"
        return [DPIPLongItemResult(
            output_path=output_path,
            status="failed",
            warnings=(f"Route has {len(served_stops)} served stops, exceeds maximum 100",),
        )]
    
    # Handle empty sequence
    if len(served_stops) == 0:
        if use_numbered_pages:
            output_path = base_dir / "01.png"
        else:
            output_path = base_dir / f"{output_stem}.png"
        return [DPIPLongItemResult(
            output_path=output_path,
            status="failed",
            warnings=("No served stops, cannot generate long-stop-list",),
        )]
    
    try:
        # Reference heights for each row (from texGen_longStopList.py)
        height_list = [
            34, 106, 177, 249, 321, 392, 464, 535, 607, 678, 750, 821, 893, 964,
            1036, 1108, 1179, 1251, 1322, 1394, 1465, 1537, 1608, 1680, 1751,
            1823, 1894, 1966, 2038, 2109, 2181, 2252, 2324, 2395, 2467, 2538,
            2610, 2681, 2753, 2825, 2896, 2968
        ]
        
        # Split stops into pages (41 stops per page)
        page_stops = []
        if len(served_stops) > 82:
            page_stops.append(served_stops[0:41])
            page_stops.append(served_stops[41:82])
            page_stops.append(served_stops[82:])
        elif len(served_stops) > 41:
            page_stops.append(served_stops[0:41])
            page_stops.append(served_stops[41:])
        else:
            page_stops.append(served_stops)
        
        font_path = str(fonts.ms_jhenghei_bold)
        results = []
        
        for page_idx, stops_slice in enumerate(page_stops):
            # Create base canvas
            img_base = Image.new(mode="RGB", size=(1906, 3002), color="#e1e6ed")
            draw = ImageDraw.Draw(img_base)
            
            # Render each stop
            for idx, stop in enumerate(stops_slice):
                if idx >= len(height_list):
                    break
                
                y_pos = height_list[idx]
                
                # Normalize stop names
                chi_name = normalize_dpip_chinese(stop.name_tc).replace("~", "")
                eng_name = normalize_dpip_english(stop.name_en)
                
                # Handle missing stop data
                if not chi_name:
                    chi_name = "-"
                if not eng_name:
                    eng_name = "-"
                
                # Auto-scale Chinese text
                font_chi = _auto_scale_text(chi_name, 50, 790, font_path)
                draw.text((131, y_pos + 35), text=chi_name, font=font_chi, fill="black", anchor="lm")
                
                # Auto-scale English text
                font_eng = _auto_scale_text(eng_name, 48, 790, font_path)
                draw.text((1080, y_pos + 35), text=eng_name, font=font_eng, fill="black", anchor="lm")
            
            # Save page with appropriate naming
            if use_numbered_pages:
                # Runtime export: numbered pages (01.png, 02.png, ...)
                output_path = base_dir / f"{page_idx + 1:02d}.png"
            else:
                # Legacy mode: suffixed names
                if page_idx == 0:
                    output_path = base_dir / f"{output_stem}.png"
                else:
                    output_path = base_dir / f"{output_stem}_{page_idx + 1}.png"
            
            img_base.save(str(output_path))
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
