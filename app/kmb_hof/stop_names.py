"""Stop-name compatibility: reference prefix/suffix parsing for autoskip, page counts, and multiline state."""

from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class StopNameMarkers:
    """Parsed reference markers from stop name."""
    
    autoskip: bool = False
    """Stop should be auto-skipped."""
    
    page_count: int | None = None
    """Number of pages for this stop (6 or 8 words difference)."""
    
    word_difference: Literal[6, 8] | None = None
    """6-word or 8-word display difference marker."""
    
    english_multiline: bool = False
    """English name requires multiline display."""
    
    clean_name: str = ""
    """Name with markers removed."""


class StopNameError(Exception):
    """Base exception for stop name operations."""


class StopNameParseError(StopNameError):
    """Raised when stop name marker parsing fails."""


def parse_stop_name_markers(name: str) -> StopNameMarkers:
    """
    Parse reference prefixes and suffixes from stop name.
    
    Reference grammar markers (distinct from @ page and | field separators):
    - `#`: autoskip prefix
    - `*N`: page count suffix (e.g., *2)
    - `&`: 6-word difference marker
    - `$`: 8-word difference marker
    - `%`: English multiline state marker
    
    Page separators (@) and field separators (|) are NOT parsed here—they
    belong to different layers of the reference format.
    
    Args:
        name: Stop name with potential markers
    
    Returns:
        StopNameMarkers with parsed flags and clean name
    
    Raises:
        StopNameParseError: If marker format is invalid
    
    Examples:
        >>> parse_stop_name_markers("#Central Station")
        StopNameMarkers(autoskip=True, clean_name="Central Station")
        
        >>> parse_stop_name_markers("Central*2")
        StopNameMarkers(page_count=2, clean_name="Central")
        
        >>> parse_stop_name_markers("Central&")
        StopNameMarkers(word_difference=6, clean_name="Central")
        
        >>> parse_stop_name_markers("#Central*3$%")
        StopNameMarkers(autoskip=True, page_count=3, word_difference=8, 
                       english_multiline=True, clean_name="Central")
    """
    if not name:
        return StopNameMarkers(clean_name="")
    
    autoskip = False
    page_count = None
    word_difference = None
    english_multiline = False
    clean_name = name
    
    # Parse prefix: # for autoskip
    if clean_name.startswith("#"):
        autoskip = True
        clean_name = clean_name[1:]
    
    # Parse suffixes from right to left
    # Suffix order (right to left): % $ & *N
    
    # English multiline: %
    if clean_name.endswith("%"):
        english_multiline = True
        clean_name = clean_name[:-1]
    
    # Word difference: $ (8-word) or & (6-word)
    if clean_name.endswith("$"):
        word_difference = 8
        clean_name = clean_name[:-1]
    elif clean_name.endswith("&"):
        word_difference = 6
        clean_name = clean_name[:-1]
    
    # Page count: *N
    if "*" in clean_name:
        # Find last * (rightmost)
        star_pos = clean_name.rfind("*")
        suffix = clean_name[star_pos + 1:]
        
        # Validate page count is numeric
        if not suffix:
            raise StopNameParseError(f"Page count marker '*' missing number in: {name}")
        
        try:
            page_count = int(suffix)
        except ValueError:
            raise StopNameParseError(
                f"Invalid page count '{suffix}' after '*' in: {name}"
            )
        
        if page_count <= 0:
            raise StopNameParseError(
                f"Page count must be positive, got {page_count} in: {name}"
            )
        
        # Remove *N from clean name
        clean_name = clean_name[:star_pos]
    
    return StopNameMarkers(
        autoskip=autoskip,
        page_count=page_count,
        word_difference=word_difference,
        english_multiline=english_multiline,
        clean_name=clean_name,
    )


def split_pages(text: str) -> list[str]:
    """
    Split text by @ page separator.
    
    The @ separator divides content into pages. This is distinct from
    stop-name markers and field separators.
    
    Args:
        text: Text with potential @ separators
    
    Returns:
        List of page strings (empty list for empty input)
    
    Examples:
        >>> split_pages("Page1@Page2@Page3")
        ['Page1', 'Page2', 'Page3']
        
        >>> split_pages("Single")
        ['Single']
        
        >>> split_pages("")
        []
    """
    if not text:
        return []
    
    return text.split("@")


def split_fields(text: str) -> list[str]:
    """
    Split text by | field separator.
    
    The | separator divides content into fields. This is distinct from
    stop-name markers and page separators.
    
    Args:
        text: Text with potential | separators
    
    Returns:
        List of field strings (empty list for empty input)
    
    Examples:
        >>> split_fields("Field1|Field2|Field3")
        ['Field1', 'Field2', 'Field3']
        
        >>> split_fields("Single")
        ['Single']
        
        >>> split_fields("")
        []
    """
    if not text:
        return []
    
    return text.split("|")
