"""Asset stems have one authority, ``naming.asset_stem`` (spec I2, I3, I4, I5; sections 3.3, 3.4)."""

import re
from pathlib import Path

import pytest

from app.kmb_hof import naming
from app.kmb_hof.export_plan import build_project_export_plan, get_dpip_stop_name, get_trip_key
from app.kmb_hof.generation import _unique_asset_targets
from app.kmb_hof.models import RouteSelection, RouteView, SequenceRecord, StopRecord, TerminusRecord
from app.kmb_hof.textures.common import build_generator_input, safe_normalize_output_name


def _identities(name_en, name_tc, fallback_id="S001"):
    stop = StopRecord(stop_id=fallback_id, name_tc=name_tc, name_en=name_en, autoskip=True)
    return [identity for _, identity in naming.stop_identities(stop)]


def _decode(stem):
    """Split a stem into (autoskip, pagecode, readable, tail) using only the section 3.1 grammar."""
    match = re.fullmatch(r"(_?)(!!|~!|!|~|)(.*?)(!?)", stem)
    return bool(match[1]), match[2], match[3], bool(match[4])


# (name_en, name_tc, expected pagecode, expected readable, expected tail). The page code
# follows the section 3.1 table by hand from name_tc alone; the tail is "!" exactly when
# the padded EngDisplay has more than one @. Names with characters from the section 3.3
# safety table (e.g. "/") are outside the decode invariant: their stem carries "_" in place
# of the unsafe character, so it decodes to a different readable part (tested separately).
DECODE_CASES = [
    # (0,0) no code, no @ in display
    ("CENTRAL STATION", "中環站", "", "CENTRAL STATION", False),
    # tc one "|" -> (1,1) "!"; en two @ is padded to three -> tail
    ("LOWER|NGAU TAU KOK EST>PARK", "彩虹|牛頭角", "!", "LOWER NGAU TAU KOK EST PARK", True),
    # tc "|" and ">" -> (2,2) "!!"; en two @ -> tail
    ("KWUN TONG|BBI>MILLENNIUM CITY", "觀塘|BBI>千禧新世紀廣場", "!!", "KWUN TONG BBI MILLENNIUM CITY", True),
    # (1,1) "!", one @ in display -> no tail
    ("KWUN TONG TOWN CENTRE", "觀塘|市中心", "!", "KWUN TONG TOWN CENTRE", False),
    ("PING TIN|BUS TERMINUS", "平田|巴士總站", "!", "PING TIN BUS TERMINUS", False),
    # tc "~" only -> (0,1) "~"; en three folded markers -> tail
    ("FERRY~PIER!TERMINAL!GATE", "天星~碼頭", "~", "FERRY PIER TERMINAL GATE", True),
    # tc "|" and "~" -> (1,2) "~!"
    ("KOWLOON BAY|CENTRE", "九龍灣|中心~廣場", "~!", "KOWLOON BAY CENTRE", False),
    # three literal @ in tc -> out of range, no code; en three @ -> tail
    ("A@B@C@D", "甲@乙@丙@丁", "", "A B C D", True),
    # a "!" in tc is not a marker for the page code
    ("TSIM SHA TSUI (EAST)", "尖沙咀(東)!", "", "TSIM SHA TSUI (EAST)", False),
    ("ST. JOHN'S & CO - 1-2", "聖約翰", "", "ST. JOHN'S & CO - 1-2", False),
    # blank name_en: EngDisplay empty, readable is the fallback id
    ("", "中環碼頭", "", "S001", False),
    ("   ", "中環|碼頭", "!", "S001", False),
    # a Chinese name_en is kept verbatim
    ("中環碼頭", "中環碼頭", "", "中環碼頭", False),
    ("@|~", "中環", "", "S001", True),
]


@pytest.mark.parametrize("name_en,name_tc,pagecode,readable,tail", DECODE_CASES)
def test_stem_decodes_back_to_same_identity(name_en, name_tc, pagecode, readable, tail):
    twin, ordinary = _identities(name_en, name_tc)
    assert _decode(twin.asset_stem) == (True, pagecode, readable, tail)
    assert _decode(ordinary.asset_stem) == (False, pagecode, readable, tail)


def test_unsafe_characters_are_folded_out_of_the_identity():
    identity = naming.stop_identity('A/B:C*D?"E<F', "甲", fallback_id="S001")
    assert identity.name == "A B C D E F"
    assert identity.asset_stem == identity.name
    assert naming.asset_stem('A/B:C*D?"E<F', "S001") == "A_B_C_D__E_F"


def _view(stops, route="31"):
    return RouteView(
        selection=RouteSelection(route, "O", "bus"),
        stops=tuple(stops),
        sequences=tuple(
            SequenceRecord(route, "O", "bus", i + 1, s.stop_id, record_kind="stop")
            for i, s in enumerate(stops)
        ),
        termini=(),
    )


def _marked_view(route="31"):
    stops = [
        StopRecord("S001", name_tc="彩虹|牛頭角", name_en="LOWER|NGAU TAU KOK EST>PARK"),
        StopRecord("S002", name_tc="觀塘|市中心", name_en="KWUN TONG TOWN CENTRE", autoskip=True),
        StopRecord("S003", name_tc="終", name_en="PING TIN|BUS TERMINUS"),
    ]
    return _view(stops, route), stops


def test_every_producer_agrees_with_stop_identity():
    view, stops = _marked_view()
    expected = {stop.stop_id: [i.asset_stem for _, i in naming.stop_identities(stop)] for stop in stops}

    targets = _unique_asset_targets(view)
    assert [stem for _, _, stem in targets] == [stem for s in stops for stem in expected[s.stop_id]]
    assert all(stem == naming.asset_stem(name, stop.stop_id) for stop, name, stem in targets)

    plan = build_project_export_plan((view,), frozenset(["audio"]), Path("/p"))
    planned = {a.stop_id: a.runtime_name for a in plan.route_plans[0].assets if a.stop_id}
    assert planned == {sid: stems[-1] for sid, stems in expected.items()}

    for stop in stops:
        built = build_generator_input(stop.stop_id, stop.name_tc, stop.name_en)
        assert built.output_name_stem == expected[stop.stop_id][-1]


def test_trip_key_is_filesystem_safe_even_for_an_unsafe_route():
    view, _ = _marked_view(route="3/8")
    assert get_trip_key(view) == "3/8_PIT"
    assert get_dpip_stop_name(view) == naming.asset_stem("3/8_PIT") == "3_8_PIT"


def test_dpip_stop_name_fallback_is_a_stop_identity_stem():
    """Without a usable terminal name_en the key is the first stop's identity stem."""
    first = StopRecord("S001", name_tc="彩虹|牛頭角", name_en="LOWER|NGAU TAU KOK EST>PARK")
    last = StopRecord("S002", name_tc="終", name_en="")
    assert get_trip_key(_view([first, last])) is None
    assert get_dpip_stop_name(_view([first, last])) == "!LOWER NGAU TAU KOK EST PARK!"


def _terminus_view(route, welcome="PING TIN", thank_you="PING TIN"):
    stops = [
        StopRecord("S001", name_tc="起", name_en="ORIGIN"),
        StopRecord("S002", name_tc="終", name_en="PING TIN|BUS TERMINUS"),
    ]
    terminus = TerminusRecord(
        code=naming.terminus_code(route, "PING TIN|BUS TERMINUS"),
        route=route,
        destination="PING TIN",
        welcome_display=welcome,
        thank_you_display=thank_you,
    )
    view = _view(stops, route)
    return RouteView(selection=view.selection, stops=view.stops, sequences=view.sequences, termini=(terminus,))


def _trip_assets(view):
    plan = build_project_export_plan((view,), frozenset(["audio"]), Path("/p"))
    return plan, {a.runtime_name for a in plan.route_plans[0].assets if a.stop_id is None}


@pytest.mark.parametrize(
    "route, expected",
    [("38", {"~38_PIT", "#38_PIT"}), ("3/8", {"~3_8_PIT", "#3_8_PIT"})],
)
def test_trip_assets_use_safe_welcome_and_thank_you_stems(route, expected):
    _, trip = _trip_assets(_terminus_view(route))
    assert trip == expected


def test_unresolved_trip_messages_use_the_safe_stems():
    plan, trip = _trip_assets(_terminus_view("3/8", welcome="", thank_you=""))
    assert trip == set()
    assert any("~3_8_PIT" in message for message in plan.unresolved)
    assert any("#3_8_PIT" in message for message in plan.unresolved)


def test_safe_normalize_output_name_with_empty_fallback_returns_empty():
    assert safe_normalize_output_name("", "") == ""
    assert safe_normalize_output_name("CON", "") == ""


def test_dpip_stop_name_is_none_without_a_usable_stop():
    assert get_dpip_stop_name(_view([])) is None
    nameless = StopRecord("S001", name_tc="中環", name_en="")
    assert get_trip_key(_view([nameless])) is None
    assert get_dpip_stop_name(_view([nameless])) is None
