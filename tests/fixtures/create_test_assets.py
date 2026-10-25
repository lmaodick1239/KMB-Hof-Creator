"""Create minimal test assets for texture generation tests.

These are minimal placeholder assets for testing, not production assets.
Production assets require licensed fonts and templates.
"""

from pathlib import Path

from PIL import Image

# Create fixtures directory
fixtures_dir = Path(__file__).parent
assets_dir = fixtures_dir / "test_assets"
fonts_dir = assets_dir / "fonts"
templates_dir = assets_dir / "templates"

fonts_dir.mkdir(parents=True, exist_ok=True)
templates_dir.mkdir(parents=True, exist_ok=True)

# Note: Real font files cannot be generated programmatically.
# Tests will create placeholder .ttf files to simulate presence,
# but actual font loading tests require licensed fonts.

# Create minimal template images for testing dimensions/mode only
def create_pixel_template():
    """Create LED pixel template (7x7 px)."""
    img = Image.new("RGB", (7, 7), color="red")
    img.save(templates_dir / "pixel.png")

def create_rail_template():
    """Create rail template (1080x181 px)."""
    img = Image.new("RGB", (1080, 181), color="black")
    img.save(templates_dir / "rail.png")

def create_blank_3stop_template():
    """Create blank 3-stop template (2598x558 px)."""
    img = Image.new("RGB", (2598, 558), color="#e1e6ed")
    img.save(templates_dir / "blank_3stop.png")

def create_base_5stop_template():
    """Create base 5-stop template (2598x1088 px)."""
    img = Image.new("RGB", (2598, 1088), color="#e1e6ed")
    img.save(templates_dir / "base_5stop.png")

def create_end_5stop_template():
    """Create end 5-stop template (2598x307 px)."""
    img = Image.new("RGB", (2598, 307), color="#e1e6ed")
    img.save(templates_dir / "end_5stop.png")

if __name__ == "__main__":
    create_pixel_template()
    create_rail_template()
    create_blank_3stop_template()
    create_base_5stop_template()
    create_end_5stop_template()
    print(f"Created test asset templates in {templates_dir}")
