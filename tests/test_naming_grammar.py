"""Tests for the naming grammar encoder (NAMING_DESIGN_SPEC §3, §10)."""

import importlib.util
from pathlib import Path

import pytest

from app.kmb_hof import naming
from app.kmb_hof.naming import asset_stem, build_naming_record, stop_identity

# (case, name_tc, name_en, autoskip, expected name, expected EngDisplay)
SPEC_MATRIX = [
    ("plain", "牛頭角站", "NGAU TAU KOK|STATION", False,
     "NGAU TAU KOK STATION", "NGAU TAU KOK@STATION"),
    ("pad, no code", "彩虹站", "LOWER|NGAU TAU KOK EST>PARK", False,
     "LOWER NGAU TAU KOK EST PARK!", "LOWER@NGAU TAU KOK EST@PARK@"),
    ("code !, tail", "彩虹|牛頭角", "LOWER|NGAU TAU KOK EST>PARK", False,
     "!LOWER NGAU TAU KOK EST PARK!", "LOWER@NGAU TAU KOK EST@PARK@"),
    ("pad, no code 2", "黃大仙祠", "WONG TAI SIN|BBI|TEMPLE", False,
     "WONG TAI SIN BBI TEMPLE!", "WONG TAI SIN@BBI@TEMPLE@"),
    ("no code, no tail", "觀塘市中心", "KWUN TONG TOWN CENTRE", False,
     "KWUN TONG TOWN CENTRE", "KWUN TONG TOWN CENTRE"),
    ("code !", "觀塘|市中心", "KWUN TONG TOWN CENTRE", False,
     "!KWUN TONG TOWN CENTRE", "KWUN TONG TOWN CENTRE"),
    ("autoskip twin", "觀塘|市中心", "KWUN TONG TOWN CENTRE", True,
     "_!KWUN TONG TOWN CENTRE", "KWUN TONG TOWN CENTRE"),
    ("code ~", "黃大仙~祠", "WONG TAI SIN TEMPLE", False,
     "~WONG TAI SIN TEMPLE", "WONG TAI SIN TEMPLE"),
    ("code ~!", "黃大仙|祠~A", "WONG TAI SIN TEMPLE", False,
     "~!WONG TAI SIN TEMPLE", "WONG TAI SIN TEMPLE"),
    ("code !!", "A|B|C", "WONG TAI SIN TEMPLE", False,
     "!!WONG TAI SIN TEMPLE", "WONG TAI SIN TEMPLE"),
]


@pytest.mark.parametrize(
    "case,name_tc,name_en,autoskip,expected_name,expected_display",
    SPEC_MATRIX,
    ids=[row[0] for row in SPEC_MATRIX],
)
def test_spec_matrix_row(case, name_tc, name_en, autoskip, expected_name, expected_display):
    rec = stop_identity(name_en, name_tc, autoskip=autoskip)
    assert rec.name == expected_name
    assert rec.display_name == expected_display


def test_spec_matrix_blank_row_falls_back_to_stop_id():
    rec = stop_identity("", "", fallback_id="S001")
    assert rec.name == "S001"
    assert rec.display_name == ""
    assert asset_stem(rec.name, "S001") == "S001"


def test_blank_without_fallback_is_empty():
    rec = stop_identity("   ", "")
    assert rec.name == ""
    assert rec.display_name == ""


def test_blank_keeps_autoskip_prefix_on_fallback():
    rec = stop_identity("", "", autoskip=True, fallback_id="S001")
    assert rec.name == "_S001"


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


def test_page_code_never_emits_bang_tilde():
    for name_tc in ("A|B~C", "A~B|C", "A|B|C~D~E", "~|"):
        assert not naming._page_code(name_tc).startswith("!~")


def test_name_tc_never_contributes_letters():
    a = stop_identity("KWUN TONG", "觀塘|市中心")
    b = stop_identity("KWUN TONG", "XYZ|ABC")
    assert (a.name, a.display_name) == (b.name, b.display_name)


def test_tail_uses_padded_display():
    # Two '@' in name_en are padded to three, so the tail appears.
    assert stop_identity("A|B|C", "").name == "A B C!"
    # One '@' never gets a tail.
    assert stop_identity("A|B", "").name == "A B"
    # Three '@' keeps its tail without a further pad.
    rec = stop_identity("A|B|C|D", "")
    assert rec.display_name == "A@B@C@D"
    assert rec.name == "A B C D!"


def test_display_folds_tilde_and_bang_in_name_en():
    rec = stop_identity("A~B!C", "")
    assert rec.display_name == "A@B@C@"
    assert rec.name == "A B C!"


def test_hof_display_pads_exactly_two_at():
    assert naming.hof_display("A|B>C") == "A@B@C@"
    assert naming.hof_display("A|B") == "A@B"
    assert naming.hof_display("A|B|C|D") == "A@B@C@D"
    assert naming.hof_display("Terminal") == "Terminal"


def test_readable_collapses_adjacent_markers_and_trims():
    rec = stop_identity(" A||B ", "")
    assert rec.display_name == "A@@B@"
    assert rec.name == "A B!"


def test_name_has_no_marker_characters_besides_codes():
    for _, name_tc, name_en, autoskip, *_ in SPEC_MATRIX:
        name = stop_identity(name_en, name_tc, autoskip=autoskip).name
        body = name.lstrip("_!~").removesuffix("!")
        assert not set("@|>~!") & set(body)


# ----------------------------------------------------------------------------
# Record shape and build_naming_record
# ----------------------------------------------------------------------------

def test_record_exposes_grammar_fields():
    rec = stop_identity("LOWER|NGAU TAU KOK EST>PARK", "彩虹|牛頭角", autoskip=True)
    assert rec.autoskip is True
    assert rec.pagecode == "!"
    assert rec.tail == "!"
    assert rec.name == "_!LOWER NGAU TAU KOK EST PARK!"
    assert rec.asset_stem == rec.name


def test_build_naming_record_follows_new_grammar():
    rec = build_naming_record("Central|Station>North", "中環@車站", "S001")
    assert rec.source_name == "Central|Station>North"
    assert rec.display_name == "Central@Station@North@"
    assert rec.name == "!Central Station North!"
    assert rec.asset_stem == "!Central Station North!"
    assert rec.clean_en == "Central Station North"
    assert rec.clean_tc == "中環車站"


def test_build_naming_record_blank_english_uses_fallback():
    rec = build_naming_record("", "中環車站", "S001")
    assert rec.asset_stem == "S001"
    assert rec.name == "S001"


# ----------------------------------------------------------------------------
# asset_stem filesystem safety (§3.3)
# ----------------------------------------------------------------------------

@pytest.mark.parametrize("char", list('/\\:*?"<>|') + ["\x00", "\x01", "\x1f", "\x7f", "\n", "\t"])
def test_asset_stem_replaces_unsafe_char_with_underscore(char):
    assert asset_stem(f"A{char}B", "S001") == "A_B"


def test_asset_stem_is_identity_for_documented_codes():
    for name in ("_!KWUN TONG!", "~WONG TAI SIN", "!!A B C", "~!X Y", "A&B'S-1.(2)"):
        assert asset_stem(name, "S001") == name


def test_asset_stem_does_not_map_at_or_collapse_whitespace():
    assert asset_stem("A@B", "S001") == "A@B"
    assert asset_stem("A  B", "S001") == "A  B"


@pytest.mark.parametrize("reserved", ["CON", "PRN", "AUX", "NUL", "COM1", "COM9", "LPT1", "LPT9", "con", "Nul"])
def test_asset_stem_reserved_names_fall_back(reserved):
    assert asset_stem(reserved, "S001") == "S001"


@pytest.mark.parametrize("value", ["", "   ", "..", "A/../B"])
def test_asset_stem_empty_and_traversal_fall_back(value):
    assert asset_stem(value, "S001") == "S001"


def test_asset_stem_fallback_argument_is_optional():
    assert asset_stem("Central Station") == "Central Station"
    assert asset_stem("") == ""


def test_stem_of_identity_never_contains_marker_chars():
    for _, name_tc, name_en, autoskip, *_ in SPEC_MATRIX:
        stem = stop_identity(name_en, name_tc, autoskip=autoskip).asset_stem
        assert "@" not in stem
        assert "|" not in stem


UNSAFE_CHARS = list('/\\:*?"<>|')


def test_terminal_with_slash_has_stem_equal_to_name():
    rec = stop_identity("KWUN TONG|YUE MAN SQ. B/T", "觀塘", fallback_id="S001")
    assert rec.name == "KWUN TONG YUE MAN SQ. B T"
    assert rec.display_name == "KWUN TONG@YUE MAN SQ. B T"
    assert rec.asset_stem == rec.name
    assert asset_stem(rec.name, "S001") == rec.name


@pytest.mark.parametrize("char", UNSAFE_CHARS + ["\x00", "\x01", "\x1f", "\x7f"])
def test_unsafe_char_in_name_en_is_folded_before_name_and_display(char):
    rec = stop_identity(f"A{char}B", "", fallback_id="S001")
    assert not set(UNSAFE_CHARS) & set(rec.name)
    assert not set(UNSAFE_CHARS) & set(rec.display_name)
    assert rec.asset_stem == rec.name
    assert asset_stem(rec.name, "S001") == rec.asset_stem


def test_adjacent_unsafe_chars_and_blanks_collapse_to_one_space():
    rec = stop_identity(' A  /: B *? C ', "", fallback_id="S001")
    assert rec.name == "A B C"
    assert rec.display_name == "A B C"


@pytest.mark.parametrize(
    "name_en",
    ["A/B", "//", "/", ' / ', "CON", "con", "A..B", "A/../B", "  ", "", 'X:Y*Z?"<>|', "a\\b|c>d/e", "NUL/"],
)
@pytest.mark.parametrize("autoskip", [False, True])
def test_asset_stem_of_name_equals_identity_asset_stem_for_every_input(name_en, autoskip):
    rec = stop_identity(name_en, "中|環", autoskip=autoskip, fallback_id="S001")
    assert asset_stem(rec.name, "S001") == rec.asset_stem
    falls_back = (
        not rec.name.strip() or ".." in rec.name or rec.name.upper() in {"CON", "PRN", "AUX", "NUL"}
    )
    assert rec.asset_stem == ("S001" if falls_back else rec.name)


# ----------------------------------------------------------------------------
# Determinism (I5)
# ----------------------------------------------------------------------------

def test_stop_identity_is_deterministic_and_order_independent():
    forward = [stop_identity(en, tc, autoskip=a) for _, tc, en, a, *_ in SPEC_MATRIX]
    backward = [stop_identity(en, tc, autoskip=a) for _, tc, en, a, *_ in reversed(SPEC_MATRIX)]
    assert forward == list(reversed(backward))
    assert forward == [stop_identity(en, tc, autoskip=a) for _, tc, en, a, *_ in SPEC_MATRIX]


def test_naming_module_holds_no_mutable_state():
    mutable = [
        name for name, value in vars(naming).items()
        if not name.startswith("__") and isinstance(value, (list, dict, set, bytearray))
    ]
    assert mutable == []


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


# decoder chi_pages for each code it can read; "~!" is generator-only (§3.1)
_DECODED_PAGES = {"": (1, False), "!": (2, False), "!!": (3, False), "~": (2, True)}


@pytest.mark.parametrize("autoskip", [False, True])
@pytest.mark.parametrize("name_tc", ["牛頭角站", "A~B", "A|B", "A>B", "A|B|C", "A|B|C|D", "A~B~C"])
@pytest.mark.parametrize("name_en", ["PLAIN NAME", "A|B", "A|B|C", "A|B|C|D"])
def test_round_trip_through_reference_decoder(name_tc, name_en, autoskip):
    decode = _load_decoder()
    rec = stop_identity(name_en, name_tc, autoskip=autoskip)
    assert rec.pagecode in _DECODED_PAGES
    pages, different = _DECODED_PAGES[rec.pagecode]

    props = decode(rec.name)

    assert props.autoskip is autoskip
    assert props.chi_pages == pages
    assert props.w8w6_different is different
    assert props.eng_multiline is (rec.display_name.count("@") > 1)
    assert props.base_name == " ".join(
        p for p in rec.display_name.split("@") if p
    )


def test_spec_matrix_pagecode_agrees_with_decoder_where_decoder_can_read_it():
    decode = _load_decoder()
    for _, name_tc, name_en, autoskip, expected_name, _ in SPEC_MATRIX:
        rec = stop_identity(name_en, name_tc, autoskip=autoskip)
        assert rec.name == expected_name
        if rec.pagecode == "~!":
            continue  # decoder only knows the hand-typed "!~" spelling
        props = decode(rec.name)
        assert props.autoskip is autoskip
        assert props.chi_pages == _DECODED_PAGES[rec.pagecode][0]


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
