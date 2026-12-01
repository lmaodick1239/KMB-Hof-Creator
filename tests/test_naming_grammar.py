"""Tests for the naming grammar encoder (NAMING_DESIGN_SPEC §3, §10)."""

import importlib.util
from pathlib import Path

import pytest

from app.kmb_hof import naming
from app.kmb_hof.naming import asset_stem, stop_identity


@pytest.mark.parametrize(
    "name_en, autoskip, fallback, expected_name",
    [("", False, "S001", "S001"), ("   ", False, "", ""), ("", True, "S001", "_S001")],
)
def test_blank_names_keep_the_fallback_and_autoskip_prefix(name_en, autoskip, fallback, expected_name):
    rec = stop_identity(name_en, "", autoskip=autoskip, fallback_id=fallback)
    assert rec.name == rec.asset_stem == expected_name
    assert rec.source_name == fallback
    assert rec.display_name == ""


@pytest.mark.parametrize(
    "name_tc,expected",
    [
        ("牛頭角站", ""),
        ("A~B", "~"),
        ("A|B", "!"),
        ("A>B", "!"),
        ("A|B~C", "~!"),
        ("A|B|C", "!!"),
        ("A>B|C", "!!"),
        ("A~B~C", ""),          # (0,2) is not in the table
        ("A|B|C|D", ""),         # (3,3) out of scope, no "!!!"
        ("A|B|C~D", ""),         # (2,3) out of scope
        ("A@B", "!"),            # a literal @ counts for both views
    ],
)
def test_page_code_table(name_tc, expected):
    assert naming._page_code(name_tc) == expected


def test_name_tc_never_contributes_letters():
    a = stop_identity("KWUN TONG", "觀塘|市中心")
    b = stop_identity("KWUN TONG", "XYZ|ABC")
    assert (a.name, a.display_name) == (b.name, b.display_name)


def test_readable_collapses_adjacent_markers_and_trims():
    rec = stop_identity(" A||B ", "")
    assert rec.display_name == "A@@B@"
    assert rec.name == "A B!"


# ----------------------------------------------------------------------------
# Naming record fields
# ----------------------------------------------------------------------------

def test_record_exposes_grammar_fields():
    rec = stop_identity("LOWER|NGAU TAU KOK EST>PARK", "彩虹|牛頭角", autoskip=True)
    assert rec.autoskip is True
    assert rec.pagecode == "!"
    assert rec.tail == "!"
    assert rec.name == "_!LOWER NGAU TAU KOK EST PARK!"
    assert rec.asset_stem == rec.name


# ----------------------------------------------------------------------------
# asset_stem filesystem safety (§3.3)
# ----------------------------------------------------------------------------

@pytest.mark.parametrize("char", list('/\\:*?"<>|') + ["\x00", "\x01", "\x1f", "\x7f", "\n", "\t"])
def test_unsafe_char_is_sanitized_in_file_stems_and_stop_identities(char):
    assert asset_stem(f"A{char}B", "S001") == "A_B"
    rec = stop_identity(f"A{char}B", "", fallback_id="S001")
    assert not set(UNSAFE_CHARS) & set(rec.name)
    assert not set(UNSAFE_CHARS) & set(rec.display_name)
    assert rec.asset_stem == rec.name
    assert asset_stem(rec.name, "S001") == rec.asset_stem


@pytest.mark.parametrize("reserved", ["CON", "PRN", "AUX", "NUL", "COM1", "COM9", "LPT1", "LPT9", "con", "Nul"])
def test_asset_stem_reserved_names_fall_back(reserved):
    assert asset_stem(reserved, "S001") == "S001"


@pytest.mark.parametrize("value", ["", "   ", "..", "A/../B"])
def test_asset_stem_empty_and_traversal_fall_back(value):
    assert asset_stem(value, "S001") == "S001"


def test_asset_stem_fallback_argument_is_optional():
    assert asset_stem("Central Station") == "Central Station"
    assert asset_stem("") == ""


UNSAFE_CHARS = list('/\\:*?"<>|')


def test_terminal_with_slash_has_stem_equal_to_name():
    rec = stop_identity("KWUN TONG|YUE MAN SQ. B/T", "觀塘", fallback_id="S001")
    assert rec.name == "KWUN TONG YUE MAN SQ. B T"
    assert rec.display_name == "KWUN TONG@YUE MAN SQ. B T"
    assert rec.asset_stem == rec.name
    assert asset_stem(rec.name, "S001") == rec.name


def test_adjacent_unsafe_chars_and_blanks_collapse_to_one_space():
    rec = stop_identity(' A  /: B *? C ', "", fallback_id="S001")
    assert rec.name == "A B C"
    assert rec.display_name == "A B C"


@pytest.mark.parametrize(
    "name_en, autoskip, expected_name, expected_stem",
    [
        ("CON", False, "CON", "S001"),
        ("CON", True, "_CON", "_CON"),
        ("A/../B", False, "A .. B", "S001"),
        ("A/../B", True, "_A .. B", "S001"),
    ],
)
def test_identity_uses_a_safe_stem_when_its_name_is_reserved_or_contains_traversal(name_en, autoskip, expected_name, expected_stem):
    rec = stop_identity(name_en, "", autoskip=autoskip, fallback_id="S001")
    assert rec.name == expected_name
    assert rec.asset_stem == asset_stem(rec.name, "S001") == expected_stem


# ----------------------------------------------------------------------------
# Round trip against the reference decoder
# ----------------------------------------------------------------------------

_DECODER_PATH = (
    Path(__file__).resolve().parents[1] / ".gitignorefolder" / "DPIPv2" / "stop_name_encoder.py"
)


def _load_decoder():
    if not _DECODER_PATH.is_file():
        pytest.skip("reference decoder .gitignorefolder/DPIPv2/stop_name_encoder.py not present")
    spec = importlib.util.spec_from_file_location("_ref_stop_name_encoder", _DECODER_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.decode_stop_name


@pytest.mark.parametrize(
    "name_tc, name_en, autoskip, pages, different, multiline, base_name",
    [
        ("牛頭角站", "A|B", False, 1, False, False, "A B"),
        ("A~B", "A|B|C", True, 2, True, True, "A B C"),
        ("A|B", "A|B|C", False, 2, False, True, "A B C"),
        ("A|B|C", "A|B", True, 3, False, False, "A B"),
    ],
    ids=["single-page", "different-width-pages", "two-pages", "three-pages"],
)
def test_round_trip_through_reference_decoder(name_tc, name_en, autoskip, pages, different, multiline, base_name):
    decode = _load_decoder()
    props = decode(stop_identity(name_en, name_tc, autoskip=autoskip).name)
    assert (props.autoskip, props.chi_pages, props.w8w6_different,
            props.eng_multiline, props.base_name) == (autoskip, pages, different, multiline, base_name)


def test_reference_decoder_reads_tilde_bang_as_tilde_plus_bang_base_name():
    """Pins spec §3.1: the decoder has no "~!" branch, so it reads "~!X" as "~" + base "!X".

    The generator therefore emits "~!" for the 8w-once / 6w-twice case and never "!~".
    """
    decode = _load_decoder()
    rec = stop_identity("WONG TAI SIN TEMPLE", "黃大仙|祠~A")
    assert rec.name.startswith("~!")
    props = decode(rec.name)
    assert props.w8w6_different is True
    assert props.chi_pages == 2
    assert props.base_name.startswith("!")
