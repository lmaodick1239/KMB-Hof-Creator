"""Tests for shared naming policy."""

import pytest

from app.kmb_hof.naming import (
    NamingRecord,
    asset_stem,
    build_naming_record,
    clean_en,
    clean_tc,
    hof_display,
    runtime_name,
    source_name,
)


# ============================================================================
# clean_en tests
# ============================================================================

def test_clean_en_basic():
    """Test basic English text passes through."""
    assert clean_en("Central Station") == "Central Station"


def test_clean_en_pipe_marker():
    """Test | marker converted to space."""
    assert clean_en("Central|Station") == "Central Station"


def test_clean_en_greater_marker():
    """Test > marker converted to space."""
    assert clean_en("Central>Station") == "Central Station"


def test_clean_en_tilde_marker():
    """Test ~ marker converted to space."""
    assert clean_en("Central~Station") == "Central Station"


def test_clean_en_exclamation_marker():
    """Test ! marker converted to space."""
    assert clean_en("Central!Station") == "Central Station"


def test_clean_en_at_marker():
    """Test @ marker converted to space."""
    assert clean_en("Central@Station") == "Central Station"


def test_clean_en_multiple_markers():
    """Test multiple different markers."""
    assert clean_en("Central|Station>North~East!West") == "Central Station North East West"


def test_clean_en_parentheses():
    """Test parentheses removed."""
    assert clean_en("Central (MTR)") == "Central MTR"


def test_clean_en_mixed_markers_and_parens():
    """Test markers and parentheses together."""
    assert clean_en("Ferry~Pier!(MTR)") == "Ferry Pier MTR"


def test_clean_en_collapse_whitespace():
    """Test multiple spaces collapsed."""
    assert clean_en("Central    Station") == "Central Station"


def test_clean_en_strip_edges():
    """Test leading/trailing spaces stripped."""
    assert clean_en("  Central Station  ") == "Central Station"


# ============================================================================
# clean_tc tests
# ============================================================================

def test_clean_tc_basic():
    """Test basic Chinese text passes through."""
    assert clean_tc("中環車站") == "中環車站"


def test_clean_tc_at_marker():
    """Test @ marker removed for non-8-word DPIP."""
    assert clean_tc("中環@西環") == "中環西環"


def test_clean_tc_pipe_marker():
    """Test | marker removed."""
    assert clean_tc("天星碼頭|港鐵站") == "天星碼頭港鐵站"


def test_clean_tc_greater_marker():
    """Test > marker removed."""
    assert clean_tc("中環>西環") == "中環西環"


def test_clean_tc_multiple_markers():
    """Test multiple markers removed."""
    assert clean_tc("中環@西環|北角>東區") == "中環西環北角東區"


def test_clean_tc_preserves_other_chars():
    """Test other characters preserved."""
    assert clean_tc("中環(車站)") == "中環(車站)"


# ============================================================================
# hof_display tests
# ============================================================================

def test_hof_display_basic():
    """Test basic text passes through."""
    assert hof_display("Central Station") == "Central Station"


def test_hof_display_pipe_to_at():
    """Test | normalized to @."""
    assert hof_display("Central|Station") == "Central@Station"


def test_hof_display_greater_to_at():
    """Test > normalized to @."""
    assert hof_display("Central>Station") == "Central@Station"


def test_hof_display_tilde_to_at():
    """Test ~ normalized to @."""
    assert hof_display("Central~Station") == "Central@Station"


def test_hof_display_exclamation_to_at():
    """Test ! normalized to @."""
    assert hof_display("Central!Station") == "Central@Station"


def test_hof_display_preserves_at():
    """Test @ markers preserved."""
    assert hof_display("Central@Station@North") == "Central@Station@North"


def test_hof_display_mixed_markers():
    """Test multiple markers normalized to @."""
    assert hof_display("Central|Station>North~East!West") == "Central@Station@North@East@West"


# ============================================================================
# source_name tests
# ============================================================================

def test_source_name_uses_english():
    """Test source_name returns name_en when present."""
    assert source_name("Central Station", "S001") == "Central Station"


def test_source_name_empty_fallback():
    """Test source_name uses fallback when name_en empty."""
    assert source_name("", "S001") == "S001"


def test_source_name_whitespace_fallback():
    """Test source_name uses fallback when name_en whitespace-only."""
    assert source_name("   ", "S001") == "S001"


def test_source_name_with_markers():
    """Test source_name preserves markers."""
    assert source_name("Central|Station", "S001") == "Central|Station"


# ============================================================================
# runtime_name tests
# ============================================================================

def test_runtime_name_basic():
    """Test basic text passes through."""
    assert runtime_name("Central Station") == "Central Station"


def test_runtime_name_pipe_to_at():
    """Test | normalized to @ and preserved."""
    assert runtime_name("Central|Station") == "Central@Station"


def test_runtime_name_greater_to_at():
    """Test > normalized to @ and preserved."""
    assert runtime_name("Central>Station") == "Central@Station"


def test_runtime_name_tilde_preserved():
    """Test ~ NOT normalized by nameentostopreporter (only | and >)."""
    assert runtime_name("Central~Station") == "Central~Station"


def test_runtime_name_exclamation_preserved():
    """Test ! NOT normalized by nameentostopreporter (only | and >)."""
    assert runtime_name("Central!Station") == "Central!Station"


def test_runtime_name_at_preserved():
    """Test existing @ is preserved."""
    assert runtime_name("Central@Station") == "Central@Station"


def test_runtime_name_two_at_append_third():
    """Test exactly 2 @ markers get a third appended."""
    assert runtime_name("Ferry@Pier@North") == "Ferry@Pier@North@"
    assert runtime_name("LOWER|NGAU TAU KOK EST>PARK") == "LOWER@NGAU TAU KOK EST@PARK@"


def test_runtime_name_three_at_not_padded():
    """Test 3 @ markers are left unchanged."""
    assert runtime_name("Central@Station@North@East") == "Central@Station@North@East"


def test_runtime_name_zero_at():
    """Test no @ markers."""
    assert runtime_name("Terminal") == "Terminal"


def test_runtime_name_strip():
    """Test surrounding whitespace stripped."""
    assert runtime_name("  Central|Station  ") == "Central@Station"


def test_runtime_name_preserves_autoskip_prefix():
    assert runtime_name("_Central|Station") == "_Central@Station"


def test_runtime_name_nameentostopreporter_semantics():
    """Test exact nameentostopreporter semantics from scratchpad.py."""
    assert runtime_name("A@B@C") == "A@B@C@"
    assert runtime_name("A@B@C@D") == "A@B@C@D"
    assert runtime_name("Single") == "Single"
    assert runtime_name("A|B") == "A@B"
    assert runtime_name("A>B") == "A@B"
    assert runtime_name("A~B") == "A~B"
    assert runtime_name("A!B") == "A!B"


# ============================================================================
# asset_stem tests
# ============================================================================

def test_asset_stem_basic():
    """Test basic runtime name."""
    assert asset_stem("Central Station North", "S001") == "Central Station North"


def test_asset_stem_removes_special():
    """Test path-unsafe characters replaced, legal punctuation kept."""
    assert asset_stem("Central-Station/North", "S001") == "Central-Station North"


def test_asset_stem_collapse_whitespace():
    """Test multiple spaces collapsed."""
    assert asset_stem("Central    Station", "S001") == "Central Station"


def test_asset_stem_strip():
    """Test edges stripped."""
    assert asset_stem("  Central Station  ", "S001") == "Central Station"


def test_asset_stem_empty_fallback():
    """Test empty runtime_name uses fallback."""
    assert asset_stem("", "S001") == "S001"


def test_asset_stem_whitespace_fallback():
    """Test whitespace-only runtime_name uses fallback."""
    assert asset_stem("   ", "S001") == "S001"


def test_asset_stem_becomes_empty_fallback():
    """Test runtime_name with nothing alphanumeric uses fallback."""
    assert asset_stem("@|~-/", "S001") == "S001"


def test_asset_stem_traversal_fallback():
    """Test path traversal uses fallback."""
    assert asset_stem("Central/../Station", "S001") == "S001"


def test_asset_stem_reserved_con_fallback():
    """Test reserved name CON uses fallback."""
    assert asset_stem("CON", "S001") == "S001"


def test_asset_stem_reserved_com1_fallback():
    """Test reserved name COM1 uses fallback."""
    assert asset_stem("COM1", "S001") == "S001"


def test_asset_stem_reserved_case_insensitive():
    """Test reserved names case-insensitive."""
    assert asset_stem("con", "S001") == "S001"


def test_asset_stem_filesystem_safe():
    """Test result is filesystem-safe."""
    # Runtime name with special chars -> safe stem
    result = asset_stem("Central!@#$%Station", "S001")
    assert result == "Central!@#$%Station"
    assert asset_stem('A|B/C\\D:E*F?G"H<I>J', "S001") == "A B C D E F G H I J"


# ============================================================================
# Integration tests: HOF runtime vs asset stem distinction
# ============================================================================

def test_runtime_name_preserves_marker_semantics():
    """Test runtime_name preserves marker semantics (@ count logic)."""
    runtime = runtime_name("Ferry@Pier@North")
    assert runtime == "Ferry@Pier@North@"


def test_asset_stem_is_filesystem_safe_distinct_from_runtime():
    """Test asset_stem produces filesystem-safe output distinct from runtime."""
    runtime = runtime_name("Central|Station>North")
    stem = asset_stem(runtime, "S001")
    
    assert runtime == "Central@Station@North@"
    assert stem == "Central@Station@North@"
    
    runtime2 = runtime_name("Ferry@Pier")
    stem2 = asset_stem(runtime2, "S001")
    
    assert runtime2 == "Ferry@Pier"
    assert stem2 == "Ferry@Pier"


# ============================================================================
# build_naming_record tests
# ============================================================================

def test_build_naming_record_basic():
    """Test building complete naming record."""
    rec = build_naming_record("Central Station", "中環車站", "S001")
    
    assert rec.source_name == "Central Station"
    assert rec.runtime_name == "Central Station"
    assert rec.display_name == "Central Station"
    assert rec.clean_en == "Central Station"
    assert rec.clean_tc == "中環車站"
    assert rec.asset_stem == "Central Station"


def test_build_naming_record_with_markers():
    """Test naming record with markers."""
    rec = build_naming_record("Central|Station>North", "中環@車站", "S001")
    
    assert rec.source_name == "Central|Station>North"
    assert rec.runtime_name == "Central@Station@North@"
    assert rec.display_name == "Central@Station@North"
    assert rec.clean_en == "Central Station North"
    assert rec.clean_tc == "中環車站"
    assert rec.asset_stem == "Central@Station@North@"


def test_build_naming_record_empty_english():
    """Test naming record with empty English name uses fallback."""
    rec = build_naming_record("", "中環車站", "S001")
    
    assert rec.source_name == "S001"
    assert rec.runtime_name == "S001"
    assert rec.display_name == "S001"
    assert rec.clean_en == "S001"
    assert rec.clean_tc == "中環車站"
    assert rec.asset_stem == "S001"


def test_build_naming_record_two_at_markers():
    """Test naming record with 2 @ markers."""
    rec = build_naming_record("Ferry@Pier", "天星@碼頭", "S001")
    
    # Source preserves original
    assert rec.source_name == "Ferry@Pier"
    assert rec.runtime_name == "Ferry@Pier"
    # Display preserves @
    assert rec.display_name == "Ferry@Pier"
    # Clean removes @
    assert rec.clean_en == "Ferry Pier"
    # Clean TC removes @
    assert rec.clean_tc == "天星碼頭"
    # Asset stem matches the runtime name
    assert rec.asset_stem == "Ferry@Pier"


def test_build_naming_record_frozen():
    """Test naming record is frozen."""
    rec = build_naming_record("Central Station", "中環車站", "S001")
    
    # Should raise error trying to modify
    with pytest.raises(AttributeError):
        rec.runtime_name = "Modified"


def test_build_naming_record_preserves_source_markers():
    """Test source_name field retains original markers."""
    # Test with ~ and ! which runtime_name does NOT normalize
    rec = build_naming_record("Central~Station!North", "中環車站", "S001")
    
    # Source preserves all original markers
    assert rec.source_name == "Central~Station!North"
    # Runtime only normalizes | and >, so ~ and ! are preserved
    assert rec.runtime_name == "Central~Station!North"
    # Display normalizes all markers to @
    assert rec.display_name == "Central@Station@North"
    # Clean removes all markers
    assert rec.clean_en == "Central Station North"


def test_build_naming_record_source_name_retains_hof_markers():
    """Test source_name preserves markers for HOF/source identity."""
    # Mix of all marker types
    rec = build_naming_record("Ferry|Pier>Central~East!West@North", "碼頭", "S001")
    
    # Source must retain exact input
    assert rec.source_name == "Ferry|Pier>Central~East!West@North"
    # Runtime only normalizes | and >
    assert rec.runtime_name == "Ferry@Pier@Central~East!West@North"
    # Display normalizes all to @
    assert rec.display_name == "Ferry@Pier@Central@East@West@North"
    # Clean removes all
    assert rec.clean_en == "Ferry Pier Central East West North"


def test_naming_record_exposes_downstream_values():
    """Test naming record exposes all values needed downstream."""
    rec = build_naming_record("Central|Station~North!(MTR)", "中環@車站|北角", "S001")
    
    # Source preserves original
    assert isinstance(rec.source_name, str)
    assert rec.source_name == "Central|Station~North!(MTR)"
    
    # HOF runtime identifier (only | and > normalized)
    assert isinstance(rec.runtime_name, str)
    # ~ and ! are NOT normalized by runtime_name
    assert rec.runtime_name == "Central@Station~North!(MTR)"
    
    # HOF display with @ markers (all markers normalized to @)
    assert isinstance(rec.display_name, str)
    assert rec.display_name == "Central@Station@North@(MTR)"
    
    # DPIP/LED English display (all markers removed)
    assert isinstance(rec.clean_en, str)
    assert rec.clean_en == "Central Station North MTR"
    
    # DPIP/LED Chinese display
    assert isinstance(rec.clean_tc, str)
    assert rec.clean_tc == "中環車站北角"
    
    # Filesystem-safe asset name keeps legal markers
    assert isinstance(rec.asset_stem, str)
    assert rec.asset_stem == "Central@Station~North!(MTR)"


# ============================================================================
# Edge cases and regressions
# ============================================================================

def test_runtime_name_multiple_sequential_markers():
    """Test runtime_name handles sequential markers."""
    assert runtime_name("Central||Station") == "Central@@Station@"


def test_asset_stem_preserves_alphanumeric():
    """Test asset_stem preserves alphanumeric."""
    assert asset_stem("Route 123 Stop 456", "S001") == "Route 123 Stop 456"


def test_clean_en_empty_after_cleaning():
    """Test clean_en with markers-only input."""
    result = clean_en("@|~!()")
    assert result == ""


def test_hof_display_no_mutation():
    """Test hof_display doesn't mutate unrelated chars."""
    assert hof_display("Central-Station/North") == "Central-Station/North"


def test_source_name_preserves_exact_input():
    """Test source_name doesn't normalize markers."""
    src = source_name("A|B>C~D!E@F", "S001")
    assert src == "A|B>C~D!E@F"


def test_asset_stem_preserves_autoskip_prefix_distinct_from_ordinary():
    assert asset_stem("_Central@Station", "S001") == "_Central@Station"
    assert asset_stem("Central@Station", "S001") == "Central@Station"


def test_asset_stem_autoskip_fallback_keeps_prefix():
    assert asset_stem("_中環", "S001") == "_S001"
    assert asset_stem("_", "S001") == "_S001"


def test_asset_stem_matches_runtime_name_for_marker_bearing_identities():
    for name in ("Origin@Gate", "NGAU TAU KOK@STATION", "Pier@Gate@Park@", "~101_101-O", "_CHI KIANG ST.@PLAYGROUND", "KWUN TONG GOV'T@PRIMARY"):
        assert asset_stem(name, "S001") == name


def test_welcome_name_is_route_and_terminus_code():
    from app.kmb_hof.naming import welcome_name

    assert welcome_name("101", "101-O") == "~101_101-O"


@pytest.mark.parametrize(
    ("name_en", "code"),
    [
        ("PING TIN|BUS TERMINUS", "PIT"),
        ("KENNEDY TOWN|BUS TERMINUS", "KET"),
        ("KWUN TONG|YUE MAN SQ. B/T", "KTYMS"),
        ("ISLAND RESORT|BUS TERMINUS", "ISR"),
        ("SIU SAI WAN|ISLAND RESORT", "SSWIR"),
        ("CHEUNG WAN EST", "CWE"),
        ("Central Ferry Pier", "CFP"),
        ("FU TIP B/T", "FUT"),
        ("Pier BUS TERM", "PIE"),
        ("Pier B T BUS", "PIE"),
        ("Pier TERMINUS BT", "PIE"),
        ("OMNIBUS", "OMN"),
        # a last word that merely ends in BUS / BT is a word, not terminus wording
        ("ABUS", "ABU"),
        ("DEBT", "DEB"),
        ("TAI ABUS", "TAA"),
        ("TAI PO DEBT", "TPD"),
        ("BUS TERMINUS", "STOP"),
        ("", "STOP"),
        ("  |  ", "STOP"),
    ],
)
def test_route_code(name_en, code):
    from app.kmb_hof.naming import route_code

    assert route_code(name_en) == code
