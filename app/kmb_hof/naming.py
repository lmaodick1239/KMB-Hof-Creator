"""Shared naming policy for HOF builder.

Provides consistent normalization and transformation of stop/route names across
English and Chinese text, HOF runtime names, display names, and filesystem-safe
asset stems.

Key distinctions:
- source_name: selects name_en or fallback_id, preserving all markers
- runtime_name: nameentostopreporter semantics (only | and > to @, 3-marker padding)
- hof_display: preserves @ markers for HOF runtime display
- asset_stem: filesystem-safe output name without markers
- clean_en/clean_tc: removes markers for DPIP/LED display (broader flattening)
"""

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class NamingRecord:
    """Frozen naming record containing all derived name forms.
    
    Attributes:
        source_name: Original source name preserving all markers
        runtime_name: HOF runtime name with | and > normalized to @, @ preserved
        display_name: HOF display name preserving @ markers
        clean_en: English display name with all markers removed
        clean_tc: Chinese display name with all markers removed
        asset_stem: Filesystem-safe asset filename stem
    """
    source_name: str
    runtime_name: str
    display_name: str
    clean_en: str
    clean_tc: str
    asset_stem: str


def clean_en(text: str) -> str:
    """Remove all marker separators from English text.
    
    Converts |, >, ~, !, @ to spaces; removes ( and ); collapses whitespace.
    Used for DPIP and LED display output.
    
    Args:
        text: English stop/route name
        
    Returns:
        Cleaned English text with markers removed
        
    Examples:
        >>> clean_en("Central|Station@North")
        'Central Station North'
        >>> clean_en("Ferry~Pier!(MTR)")
        'Ferry Pier MTR'
    """
    # Replace marker separators with spaces
    result = text.replace("|", " ").replace(">", " ").replace("~", " ")
    result = result.replace("!", " ").replace("@", " ")
    # Remove parentheses
    result = result.replace("(", "").replace(")", "")
    # Collapse whitespace and strip
    result = re.sub(r'\s+', ' ', result).strip()
    return result


def clean_tc(text: str) -> str:
    """Remove marker separators from Chinese text for non-8-word DPIP output.
    
    Removes @, |, and > markers. Used for DPIP display where separators
    are not needed.
    
    Args:
        text: Chinese stop/route name
        
    Returns:
        Chinese text with @ and | markers removed
        
    Examples:
        >>> clean_tc("中環@西環")
        '中環西環'
        >>> clean_tc("天星碼頭|港鐵站")
        '天星碼頭港鐵站'
    """
    return text.replace("@", "").replace("|", "").replace(">", "")


def hof_display(text: str) -> str:
    """Convert text to HOF display format preserving @ markers.
    
    Normalizes |, >, ~, ! to @ but keeps @ for HOF runtime display.
    
    Args:
        text: English stop/route name
        
    Returns:
        HOF display name with normalized @ markers
        
    Examples:
        >>> hof_display("Central|Station>North")
        'Central@Station@North'
        >>> hof_display("Ferry~Pier!Terminal")
        'Ferry@Pier@Terminal'
    """
    result = text.replace("|", "@").replace(">", "@")
    result = result.replace("~", "@").replace("!", "@")
    return result


def source_name(name_en: str, fallback_id: str) -> str:
    """Select source name from English name or fallback identifier.
    
    Returns name_en if non-empty after stripping, otherwise fallback_id.
    
    Args:
        name_en: English stop/route name
        fallback_id: Fallback identifier (typically stop_id)
        
    Returns:
        name_en if present, otherwise fallback_id
        
    Examples:
        >>> source_name("Central Station", "S001")
        'Central Station'
        >>> source_name("", "S001")
        'S001'
        >>> source_name("   ", "S001")
        'S001'
    """
    return name_en if name_en.strip() else fallback_id


def runtime_name(source_name: str) -> str:
    """Convert source name to HOF runtime name.
    
    Applies nameentostopreporter semantics:
    1. Normalize | and > to @ (only these two markers)
    2. Append @ when exactly 2 markers are present
    3. Strip edges
    
    This is the HOF runtime identifier, distinct from display and asset names.
    Note: ~ and ! are NOT normalized by nameentostopreporter, only | and >.
    
    Args:
        source_name: Source name from source_name()
        
    Returns:
        HOF runtime name with @ markers preserved
        
    Examples:
        >>> runtime_name("Central|Station>North")
        'Central@Station@North@'
        >>> runtime_name("Ferry@Pier")
        'Ferry@Pier'
        >>> runtime_name("Terminal")
        'Terminal'
    """
    result = source_name.replace("|", "@").replace(">", "@")
    if result.count("@") == 2:
        result += "@"
    return result.strip()


def asset_stem(runtime_name: str, fallback_id: str) -> str:
    """Convert runtime name to filesystem-safe asset stem.
    
    Replaces path-unsafe characters with spaces and keeps every other character,
    so marker-bearing runtime names (@, ~, !, #) map to the same file stem.
    A leading autoskip underscore is kept so autoskip and ordinary stems differ.
    Falls back to fallback_id if the result has no ASCII alphanumeric, is unsafe,
    or is reserved.
    
    Args:
        runtime_name: HOF runtime name from runtime_name()
        fallback_id: Fallback identifier (typically stop_id)
        
    Returns:
        Filesystem-safe asset stem or fallback_id
        
    Examples:
        >>> asset_stem("Central Station North", "S001")
        'Central Station North'
        >>> asset_stem("Ferry@Pier/Terminal", "S001")
        'Ferry@Pier Terminal'
        >>> asset_stem("@|~", "S001")
        'S001'
    """
    if runtime_name.startswith("_"):
        return "_" + asset_stem(runtime_name[1:], fallback_id)
    
    if not runtime_name or not runtime_name.strip():
        return fallback_id
    
    # Check for path traversal BEFORE normalization
    if ".." in runtime_name:
        return fallback_id
    
    normalized = re.sub(r'[\\/:*?"<>|\x00-\x1f]', ' ', runtime_name)
    
    # Collapse multiple spaces to single space
    normalized = re.sub(r'\s+', ' ', normalized)
    
    # Strip leading/trailing whitespace
    normalized = normalized.strip()
    
    if not re.search(r'[a-zA-Z0-9]', normalized):
        return fallback_id
    
    # Check for reserved names (Windows)
    reserved_names = {
        "CON", "PRN", "AUX", "NUL",
        "COM1", "COM2", "COM3", "COM4", "COM5", "COM6", "COM7", "COM8", "COM9",
        "LPT1", "LPT2", "LPT3", "LPT4", "LPT5", "LPT6", "LPT7", "LPT8", "LPT9"
    }
    
    if normalized.upper() in reserved_names:
        return fallback_id
    
    return normalized


def welcome_name(route: str, code: str) -> str:
    """HOF welcome identity and per-trip texture key for a route terminus."""
    return f"~{route}_{code}"


def build_naming_record(
    name_en: str,
    name_tc: str,
    fallback_id: str,
) -> NamingRecord:
    """Build complete naming record from source names.
    
    Produces all derived name forms in a single frozen record.
    
    Args:
        name_en: English stop/route name
        name_tc: Chinese stop/route name
        fallback_id: Fallback identifier (typically stop_id)
        
    Returns:
        NamingRecord with all derived name forms
        
    Examples:
        >>> rec = build_naming_record("Central|Station", "中環@車站", "S001")
        >>> rec.source_name
        'Central|Station'
        >>> rec.runtime_name
        'Central Station'
        >>> rec.display_name
        'Central@Station'
        >>> rec.clean_en
        'Central Station'
        >>> rec.clean_tc
        '中環車站'
        >>> rec.asset_stem
        'Central Station'
    """
    src = source_name(name_en, fallback_id)
    runtime = runtime_name(src)
    display = hof_display(src)
    clean_english = clean_en(src)
    clean_chinese = clean_tc(name_tc)
    stem = asset_stem(runtime, fallback_id)
    
    return NamingRecord(
        source_name=src,
        runtime_name=runtime,
        display_name=display,
        clean_en=clean_english,
        clean_tc=clean_chinese,
        asset_stem=stem,
    )
