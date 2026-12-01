"""Tests for shared naming policy and derived naming records."""

import pytest

from app.kmb_hof.naming import (
    asset_stem,
    build_naming_record,
    clean_en,
    hof_display,
    stop_identity,
)


def test_display_keeps_literal_path_characters_and_clean_en_drops_marker_only_text():
    assert hof_display("_Central|Station") == "_Central@Station"
    assert hof_display("Central-Station/North") == "Central-Station/North"
    assert clean_en("@|~!()") == ""


@pytest.mark.parametrize("text", ["Central    Station", "  Central Station  "])
def test_only_stop_identity_normalizes_whitespace(text):
    assert asset_stem(text, "S001") == text
    record = stop_identity(text, "", fallback_id="S001")
    assert record.name == record.asset_stem == "Central Station"
    assert record.display_name == text.strip()
    assert record.source_name == text
    assert record.clean_en == "Central Station"


@pytest.mark.parametrize(
    "name",
    [
        "Central!@#$%Station",
        "_Central@Station",
        "_中環",
        "~101_101-O",
    ],
)
def test_asset_stem_preserves_legal_punctuation_and_marker_codes(name):
    assert asset_stem(name, "S001") == name


@pytest.mark.parametrize(
    "name_en, name_tc, expected",
    [
        ("Central Station", "中環(車站)",
         ("Central Station", "Central Station", "Central Station", "Central Station", "中環(車站)", "Central Station")),
        ("Central|Station>North", "中環>車站",
         ("Central|Station>North", "!Central Station North!", "Central@Station@North@", "Central Station North", "中環車站", "!Central Station North!")),
        ("", "中環車站",
         ("S001", "S001", "", "", "中環車站", "S001")),
        ("Ferry@Pier", "天星@碼頭",
         ("Ferry@Pier", "!Ferry Pier", "Ferry@Pier", "Ferry Pier", "天星碼頭", "!Ferry Pier")),
        ("Central~Station!North", "中環車站",
         ("Central~Station!North", "Central Station North!", "Central@Station@North@", "Central Station North", "中環車站", "Central Station North!")),
        ("Ferry|Pier>Central~East!West@North", "碼頭",
         ("Ferry|Pier>Central~East!West@North", "Ferry Pier Central East West North!", "Ferry@Pier@Central@East@West@North", "Ferry Pier Central East West North", "碼頭", "Ferry Pier Central East West North!")),
        ("Central|Station~North!(MTR)", "中環@車站|北角",
         ("Central|Station~North!(MTR)", "!!Central Station North (MTR)!", "Central@Station@North@(MTR)", "Central Station North MTR", "中環車站北角", "!!Central Station North (MTR)!")),
    ],
    ids=["plain", "page-code-and-tail", "fallback", "one-separator", "tilde-and-bang", "all-markers", "parentheses"],
)
def test_build_naming_record_derives_all_downstream_values(name_en, name_tc, expected):
    record = build_naming_record(name_en, name_tc, "S001")
    assert (
        record.source_name,
        record.name,
        record.display_name,
        record.clean_en,
        record.clean_tc,
        record.asset_stem,
    ) == expected


def test_build_naming_record_is_frozen():
    record = build_naming_record("Central Station", "中環車站", "S001")
    with pytest.raises(AttributeError):
        record.name = "Modified"


def test_welcome_and_thank_you_names_are_trip_key_identities():
    from app.kmb_hof.naming import thank_you_name, trip_key, welcome_name

    # Both a TerminusRecord.code and a bare terminus code identify the same trip.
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
        # A word ending in BUS / BT is not terminus wording.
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
