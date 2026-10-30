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
    stop_identity,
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
    """Spec 3.2: existing @ are kept; a display with exactly two @ is padded to three."""
    assert hof_display("Central@Station@North") == "Central@Station@North@"
    assert hof_display("Central@Station@North@Gate") == "Central@Station@North@Gate"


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
    """Spec 3.2 rule 1: ~ folds to @ in the display form."""
    assert runtime_name("Central~Station") == "Central@Station"


def test_runtime_name_exclamation_preserved():
    """Spec 3.2 rule 1: ! folds to @ in the display form."""
    assert runtime_name("Central!Station") == "Central@Station"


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
    """Spec 3.2: | > ~ ! fold to @, two @ pad to three."""
    assert runtime_name("A@B@C") == "A@B@C@"
    assert runtime_name("A@B@C@D") == "A@B@C@D"
    assert runtime_name("Single") == "Single"
    assert runtime_name("A|B") == "A@B"
    assert runtime_name("A>B") == "A@B"
    assert runtime_name("A~B") == "A@B"
    assert runtime_name("A!B") == "A@B"


# ============================================================================
# asset_stem tests
# ============================================================================

def test_asset_stem_basic():
    """Test basic runtime name."""
    assert asset_stem("Central Station North", "S001") == "Central Station North"


def test_asset_stem_removes_special():
    """Spec 3.3: path-unsafe characters become "_", legal punctuation is kept."""
    assert asset_stem("Central-Station/North", "S001") == "Central-Station_North"


def test_asset_stem_collapse_whitespace():
    """Spec 3.3: no other transformation; whitespace folding belongs to stop_identity."""
    assert asset_stem("Central    Station", "S001") == "Central    Station"
    assert stop_identity("Central    Station", "", fallback_id="S001").name == "Central Station"


def test_asset_stem_strip():
    """Spec 3.3: the stem is the identity verbatim; stop_identity trims edges before it is built."""
    assert asset_stem("  Central Station  ", "S001") == "  Central Station  "
    assert stop_identity("  Central Station  ", "", fallback_id="S001").asset_stem == "Central Station"


def test_asset_stem_empty_fallback():
    """Test empty runtime_name uses fallback."""
    assert asset_stem("", "S001") == "S001"


def test_asset_stem_whitespace_fallback():
    """Test whitespace-only runtime_name uses fallback."""
    assert asset_stem("   ", "S001") == "S001"


def test_asset_stem_becomes_empty_fallback():
    """Spec 3.3: only an empty name, "..", or a reserved device name falls back to the stop id."""
    assert asset_stem("", "S001") == "S001"
    assert asset_stem("   ", "S001") == "S001"
    assert asset_stem("..", "S001") == "S001"
    assert asset_stem("@|~-/", "S001") == "@_~-_"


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
    """Spec 3.3: / \\ : * ? " < > | and control characters become "_"."""
    assert asset_stem("Central!@#$%Station", "S001") == "Central!@#$%Station"
    assert asset_stem('A|B/C\\D:E*F?G"H<I>J', "S001") == "A_B_C_D_E_F_G_H_I_J"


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
    """Spec 10: one | in name_tc gives page code "!"; 3 @ in the padded display gives tail "!"."""
    rec = build_naming_record("Central|Station>North", "中環@車站", "S001")

    assert rec.source_name == "Central|Station>North"
    assert rec.runtime_name == "!Central Station North!"
    assert rec.display_name == "Central@Station@North@"
    assert rec.clean_en == "Central Station North"
    assert rec.clean_tc == "中環車站"
    assert rec.asset_stem == "!Central Station North!"


def test_build_naming_record_empty_english():
    """Spec 10 blank row: empty name_en gives an empty display and the stop id as the name."""
    rec = build_naming_record("", "中環車站", "S001")

    assert rec.source_name == "S001"
    assert rec.runtime_name == "S001"
    assert rec.display_name == ""
    assert rec.clean_en == ""
    assert rec.clean_tc == "中環車站"
    assert rec.asset_stem == "S001"


def test_build_naming_record_two_at_markers():
    """One @ in each of name_en and name_tc: page code "!", no tail (display has a single @)."""
    rec = build_naming_record("Ferry@Pier", "天星@碼頭", "S001")

    assert rec.source_name == "Ferry@Pier"
    assert rec.runtime_name == "!Ferry Pier"
    assert rec.display_name == "Ferry@Pier"
    assert rec.clean_en == "Ferry Pier"
    assert rec.clean_tc == "天星碼頭"
    assert rec.asset_stem == "!Ferry Pier"


def test_build_naming_record_frozen():
    """Test naming record is frozen."""
    rec = build_naming_record("Central Station", "中環車站", "S001")
    
    # Should raise error trying to modify
    with pytest.raises(AttributeError):
        rec.runtime_name = "Modified"


def test_build_naming_record_preserves_source_markers():
    """source_name keeps the original markers; the HOF name folds them (spec 3.1)."""
    rec = build_naming_record("Central~Station!North", "中環車站", "S001")

    assert rec.source_name == "Central~Station!North"
    # ~ and ! fold to @ (3 @ -> tail "!"), name_tc has no @ so there is no page code
    assert rec.runtime_name == "Central Station North!"
    assert rec.display_name == "Central@Station@North@"
    assert rec.clean_en == "Central Station North"


def test_build_naming_record_source_name_retains_hof_markers():
    """source_name preserves every marker for source identity."""
    rec = build_naming_record("Ferry|Pier>Central~East!West@North", "碼頭", "S001")

    assert rec.source_name == "Ferry|Pier>Central~East!West@North"
    assert rec.runtime_name == "Ferry Pier Central East West North!"
    assert rec.display_name == "Ferry@Pier@Central@East@West@North"
    assert rec.clean_en == "Ferry Pier Central East West North"


def test_naming_record_exposes_downstream_values():
    """Naming record exposes all values needed downstream."""
    rec = build_naming_record("Central|Station~North!(MTR)", "中環@車站|北角", "S001")

    assert rec.source_name == "Central|Station~North!(MTR)"

    # name_tc has two @ in both views -> page code "!!"; padded display has 4 @ -> tail "!"
    assert rec.runtime_name == "!!Central Station North (MTR)!"
    assert rec.display_name == "Central@Station@North@(MTR)"
    assert rec.clean_en == "Central Station North MTR"
    assert rec.clean_tc == "中環車站北角"
    # Spec 3.3: the stem is the identity verbatim
    assert rec.asset_stem == rec.runtime_name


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
    """An autoskip identity with no English name falls back to "_<stop id>" and keeps the twin prefix."""
    assert stop_identity("", "", autoskip=True, fallback_id="S001").asset_stem == "_S001"
    assert asset_stem("_中環", "S001") == "_中環"


def test_asset_stem_matches_runtime_name_for_marker_bearing_identities():
    for name in ("Origin@Gate", "NGAU TAU KOK@STATION", "Pier@Gate@Park@", "~101_101-O", "_CHI KIANG ST.@PLAYGROUND", "KWUN TONG GOV'T@PRIMARY"):
        assert asset_stem(name, "S001") == name


def test_welcome_and_thank_you_names_are_trip_key_identities():
    from app.kmb_hof.naming import thank_you_name, trip_key, welcome_name

    # Contract: `code` is a TerminusRecord.code ("<route>-<code>"); a bare code works too.
    assert welcome_name("38", "38-PIT") == "~38_PIT"
    assert thank_you_name("38", "38-PIT") == "#38_PIT"
    assert welcome_name("38", "PIT") == "~38_PIT"
    assert trip_key("38", "38-PIT") == trip_key("38", "PIT") == "38_PIT"
    assert welcome_name("101", "101-O") == "~101_O"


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
