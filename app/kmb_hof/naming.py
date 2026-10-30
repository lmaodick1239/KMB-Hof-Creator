"""Shared naming policy for HOF builder.

Provides consistent normalization and transformation of stop/route names across
English and Chinese text, HOF runtime names, display names, and filesystem-safe
asset stems.

Key distinctions (grammar: NAMING_DESIGN_SPEC section 3):
- source_name: selects name_en or fallback_id, preserving all markers
- stop_identity: the single authority for a stop's HOF ``name`` and ``EngDisplay``
- hof_display: ``EngDisplay`` (| > ~ ! folded to @, padded to 3 @ when it has 2)
- runtime_name: display producer helper, same folding and pad as hof_display
- asset_stem: the identity verbatim, with only filesystem-safety replacements
- clean_en/clean_tc: removes markers for DPIP/LED display (broader flattening)
"""

import re
from dataclasses import dataclass
from types import MappingProxyType
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from .models import StopRecord


@dataclass(frozen=True)
class NamingRecord:
    """Frozen naming record containing all derived name forms.

    Attributes:
        source_name: Original source name preserving all markers
        name: HOF identity, ``[autoskip][pagecode]readable[tail]``
        display_name: ``EngDisplay``, markers kept as @ and padded to 3 @ when it has 2
        clean_en: English display name with all markers removed
        clean_tc: Chinese display name with all markers removed
        asset_stem: ``name`` made filesystem-safe (identical to ``name`` for ordinary stops)
        autoskip: Whether ``name`` carries the leading ``_``
        pagecode: Leading page code from ``name_tc``: "", "!", "!!", "~" or "~!"
        tail: Trailing "!" when ``display_name`` has more than one @, else ""
    """
    source_name: str
    name: str
    display_name: str
    clean_en: str
    clean_tc: str
    asset_stem: str
    autoskip: bool = False
    pagecode: str = ""
    tail: str = ""

    @property
    def runtime_name(self) -> str:
        """Alias of ``name`` kept for existing callers."""
        return self.name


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
    """Convert text to ``EngDisplay`` (spec section 3.2).

    1. Fold |, >, ~ and ! to @; existing @ are kept.
    2. If the result has exactly two @, append one @.

    Args:
        text: English stop/route name

    Returns:
        HOF display text with @ markers

    Examples:
        >>> hof_display("Central|Station")
        'Central@Station'
        >>> hof_display("Central|Station>North")
        'Central@Station@North@'
        >>> hof_display("Ferry~Pier!Terminal!Gate")
        'Ferry@Pier@Terminal@Gate'
    """
    result = text
    for marker in "|>~!":
        result = result.replace(marker, "@")
    if result.count("@") == 2:
        result += "@"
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
    """Return the stripped ``EngDisplay`` form of a source name.

    Delegates to ``hof_display`` so there is one folding and padding rule.
    The HOF ``name`` itself comes from ``stop_identity``.

    Examples:
        >>> runtime_name("  Central|Station  ")
        'Central@Station'
        >>> runtime_name("LOWER|NGAU TAU KOK EST>PARK")
        'LOWER@NGAU TAU KOK EST@PARK@'
    """
    return hof_display(source_name).strip()


_PAGE_CODES = MappingProxyType({(2, 2): "!!", (1, 2): "~!", (1, 1): "!", (0, 1): "~"})


def _page_code(name_tc: str) -> str:
    """Leading page code, a function of ``name_tc`` only (spec section 3.1).

    Counts are literal @ counts after folding, not segment counts. ``|`` and
    ``>`` count for both the 8w and 6w views, ``~`` for the 6w view only.
    The generator never emits ``!~``.
    """
    eight = name_tc.replace("|", "@").replace(">", "@")
    six = eight.replace("~", "@")
    return _PAGE_CODES.get((eight.count("@"), six.count("@")), "")


def stop_identity(
    name_en: str,
    name_tc: str,
    *,
    autoskip: bool = False,
    fallback_id: str = "",
) -> NamingRecord:
    """Produce a stop's HOF ``name`` and ``EngDisplay`` from one call.

    ``name = ["_"] pagecode readable tail`` where ``pagecode`` comes from
    ``name_tc`` only, ``readable`` is the padded ``EngDisplay`` with @ folded to
    single spaces, and ``tail`` is "!" when the padded display has more than
    one @. ``name_tc`` never contributes letters. When ``name_en`` is blank,
    ``EngDisplay`` is empty and ``readable`` is ``fallback_id``.

    Examples:
        >>> stop_identity("LOWER|NGAU TAU KOK EST>PARK", "彩虹|牛頭角").name
        '!LOWER NGAU TAU KOK EST PARK!'
        >>> stop_identity("KWUN TONG TOWN CENTRE", "觀塘|市中心", autoskip=True).name
        '_!KWUN TONG TOWN CENTRE'
    """
    display = hof_display(name_en.strip())
    pagecode = _page_code(name_tc)
    tail = "!" if display.count("@") > 1 else ""
    readable = " ".join(display.replace("@", " ").split()) or fallback_id
    name = ("_" if autoskip else "") + pagecode + readable + tail
    return NamingRecord(
        source_name=source_name(name_en, fallback_id),
        name=name,
        display_name=display,
        clean_en=clean_en(name_en),
        clean_tc=clean_tc(name_tc),
        asset_stem=asset_stem(name, fallback_id),
        autoskip=autoskip,
        pagecode=pagecode,
        tail=tail,
    )


_RESERVED_DEVICE_NAMES = frozenset(
    {"CON", "PRN", "AUX", "NUL"}
    | {f"COM{n}" for n in range(1, 10)}
    | {f"LPT{n}" for n in range(1, 10)}
)


def asset_stem(name: str, fallback_id: str = "") -> str:
    """Return the identity ``name`` as a filesystem-safe stem (spec section 3.3).

    The stem is the identity verbatim. Only these changes are made:
    ``/ \\ : * ? " < > |`` and control characters become ``_``; an empty or
    blank name, a name containing ``..``, or a Windows reserved device name
    returns ``fallback_id``.

    Examples:
        >>> asset_stem("_!KWUN TONG TOWN CENTRE", "S001")
        '_!KWUN TONG TOWN CENTRE'
        >>> asset_stem("A/B", "S001")
        'A_B'
        >>> asset_stem("CON", "S001")
        'S001'
    """
    if not name.strip() or ".." in name:
        return fallback_id
    stem = re.sub(r'[\\/:*?"<>|\x00-\x1f\x7f]', "_", name)
    if stem.upper() in _RESERVED_DEVICE_NAMES:
        return fallback_id
    return stem


_TERMINUS_WORDING = (
    ("BUS", "TERMINUS"),
    ("BUS", "TERM"),
    ("BUS",),
    ("B", "T"),
    ("BT",),
    ("TERMINUS",),
)


def route_code(name_en: str) -> str:
    """Short terminus code from a terminal stop's English name (spec section 5).

    Every non-alphanumeric becomes a space (so ``B/T`` reads ``B T``); trailing
    terminus wording is stripped repeatedly, longest first. Then three or more
    words give their initials, two give ``w1[:2] + w2[0]``, one gives its first
    three letters, none gives ``STOP``.

    Examples:
        >>> route_code("KWUN TONG|YUE MAN SQ. B/T")
        'KTYMS'
        >>> route_code("SIU SAI WAN|ISLAND RESORT")
        'SSWIR'
        >>> route_code("BUS TERMINUS")
        'STOP'
    """
    words = re.sub(r"[\W_]+", " ", name_en).upper().split()
    while True:
        for wording in _TERMINUS_WORDING:
            if len(words) >= len(wording) and tuple(words[-len(wording):]) == wording:
                del words[-len(wording):]
                break
        else:
            break
    if len(words) >= 3:
        return "".join(word[0] for word in words)
    if len(words) == 2:
        return words[0][:2] + words[1][0]
    return words[0][:3] if words else "STOP"


def terminus_code(route: str, terminal_name_en: str) -> str:
    """``TerminusRecord.code``: ``<route>-<route_code(terminal name_en)>`` (spec section 5)."""
    return f"{route}-{route_code(terminal_name_en)}"


def trip_key(route: str, code: str) -> str:
    """The one ``<route>_<code>`` derivation (spec section 5, invariant I3).

    ``code`` is either a bare ``route_code`` or a ``TerminusRecord.code``
    (``<route>-<code>``); a leading ``<route>-`` is stripped.

    Examples:
        >>> trip_key("38", "PIT")
        '38_PIT'
        >>> trip_key("38", "38-PIT")
        '38_PIT'
    """
    return f"{route}_{code.removeprefix(f'{route}-')}"


def welcome_name(route: str, code: str) -> str:
    """HOF welcome identity ``~<trip_key>``; ``code`` is a ``TerminusRecord.code``."""
    return "~" + trip_key(route, code)


def thank_you_name(route: str, code: str) -> str:
    """HOF thank-you identity ``#<trip_key>``; ``code`` is a ``TerminusRecord.code``."""
    return "#" + trip_key(route, code)


def stop_identities(stop: "StopRecord") -> list[tuple[Literal["autoskip", "ordinary"], NamingRecord]]:
    """A stop's HOF identities in list order (spec section 4).

    The ordinary identity always exists; the autoskip twin ``_<...>`` precedes it
    only when ``stop.autoskip``. Both carry the same ``display_name``.
    """
    ordinary = stop_identity(stop.name_en, stop.name_tc, fallback_id=stop.stop_id)
    if not stop.autoskip:
        return [("ordinary", ordinary)]
    twin = stop_identity(stop.name_en, stop.name_tc, autoskip=True, fallback_id=stop.stop_id)
    return [("autoskip", twin), ("ordinary", ordinary)]


def build_naming_record(
    name_en: str,
    name_tc: str,
    fallback_id: str,
) -> NamingRecord:
    """Build a complete naming record (non-autoskip identity) via ``stop_identity``.

    Examples:
        >>> rec = build_naming_record("Central|Station", "中環@車站", "S001")
        >>> rec.display_name
        'Central@Station'
        >>> rec.runtime_name
        '!Central Station'
        >>> rec.asset_stem
        '!Central Station'
    """
    return stop_identity(name_en, name_tc, fallback_id=fallback_id)
