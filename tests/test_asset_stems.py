"""Asset stems have one authority, ``naming.asset_stem`` (spec I2, I3, I4, I5; sections 3.3, 3.4)."""

import ast
import re
from pathlib import Path

import pytest

from app.kmb_hof import naming
from app.kmb_hof.export_plan import build_project_export_plan, get_dpip_stop_name, get_trip_key
from app.kmb_hof.generation import _unique_asset_targets
from app.kmb_hof.models import RouteSelection, RouteView, SequenceRecord, StopRecord, TerminusRecord
from app.kmb_hof.textures.common import build_generator_input, safe_normalize_output_name

APP_DIR = Path(__file__).resolve().parent.parent / "app"

# (name_en, name_tc): ordinary, multi-page, tail-only, padded, empty and Chinese-only cases.
NAMES = [
    ("CENTRAL STATION", "中環站"),
    ("LOWER|NGAU TAU KOK EST>PARK", "彩虹|牛頭角"),
    ("KWUN TONG|BBI>MILLENNIUM CITY", "觀塘|BBI>千禧新世紀廣場"),
    ("KWUN TONG TOWN CENTRE", "觀塘|市中心"),
    ("FERRY~PIER!TERMINAL!GATE", "天星~碼頭!"),
    ("A@B@C@D", "甲@乙@丙@丁"),
    ("PING TIN|BUS TERMINUS", "平田|巴士總站"),
    ("TSIM SHA TSUI (EAST)", "尖沙咀(東)"),
    ("ST. JOHN'S & CO - 1/2", "聖約翰"),
    ("", "中環碼頭"),
    ("   ", "中環碼頭"),
    ("@|~", "中環"),
    ("中環碼頭", "中環碼頭"),
]


def _identities(name_en, name_tc, fallback_id="S001"):
    stop = StopRecord(stop_id=fallback_id, name_tc=name_tc, name_en=name_en, autoskip=True)
    return [identity for _, identity in naming.stop_identities(stop)]


def _decode(stem):
    """Split a stem into (autoskip, pagecode, readable, tail) using only the section 3.1 grammar."""
    match = re.fullmatch(r"(_?)(!!|~!|!|~|)(.*?)(!?)", stem)
    return bool(match[1]), match[2], match[3], bool(match[4])


@pytest.mark.parametrize("name_en,name_tc", NAMES)
def test_stem_has_no_marker_outside_leading_code(name_en, name_tc):
    for identity in _identities(name_en, name_tc):
        stem = identity.asset_stem
        assert not set("@|") & set(stem), stem
        _, pagecode, readable, _ = _decode(stem)
        assert not set("@|~") & set(readable), stem
        # `~` may only be the page code, directly after the optional autoskip `_`.
        assert stem.removeprefix("_").count("~") == pagecode.count("~"), stem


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


def test_trip_level_stems_keep_only_their_leading_code():
    assert naming.asset_stem(naming.welcome_name("38", "38-PIT")) == "~38_PIT"
    assert naming.asset_stem(naming.thank_you_name("38", "38-PIT")) == "#38_PIT"


def test_stem_is_deterministic():
    first = naming.stop_identity("LOWER|NGAU TAU KOK EST>PARK", "彩虹|牛頭角", autoskip=True)
    second = naming.stop_identity("LOWER|NGAU TAU KOK EST>PARK", "彩虹|牛頭角", autoskip=True)
    assert first == second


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


def test_no_producer_emits_a_marker_in_a_stem():
    view, _ = _marked_view()
    stems = [stem for _, _, stem in _unique_asset_targets(view, include_controls=True)]
    stems += [a.runtime_name for a in build_project_export_plan((view,), frozenset(["audio"]), Path("/p")).route_plans[0].assets]
    assert stems
    for stem in stems:
        assert not set("@|") & set(stem), stem
        assert "~" not in _decode(stem)[2], stem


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


def test_welcome_and_thank_you_stems_are_filesystem_safe_in_the_export_plan():
    _, trip = _trip_assets(_terminus_view("3/8"))
    assert trip == {"~3_8_PIT", "#3_8_PIT"}


def test_welcome_and_thank_you_stems_keep_only_their_leading_code():
    _, trip = _trip_assets(_terminus_view("38"))
    assert trip == {"~38_PIT", "#38_PIT"}
    for stem in trip:
        assert not set("@|/\\") & set(stem[1:])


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


_SUB_METHODS = {"sub", "subn"}


def _re_sub_calls(source):
    """(line, call) for every re.sub/re.subn however `re` is imported or compiled.

    Covers ``re.sub(...)``, ``import re as X`` aliases, ``from re import sub [as y]``,
    ``re.compile(...).sub(...)`` and ``pattern.sub(...)`` where ``pattern`` was assigned
    from ``re.compile(...)``.
    """
    tree = ast.parse(source)
    modules, functions, patterns, calls = set(), set(), set(), []

    def is_re_compile(node):
        return (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "compile"
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id in modules
        )

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.update(a.asname or a.name for a in node.names if a.name == "re")
        elif isinstance(node, ast.ImportFrom) and node.module == "re":
            for alias in node.names:
                if alias.name in _SUB_METHODS:
                    functions.add(alias.asname or alias.name)
                    calls.append((node.lineno, f"from re import {alias.name}"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and is_re_compile(node.value):
            patterns.update(t.id for t in node.targets if isinstance(t, ast.Name))
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if isinstance(func, ast.Name) and func.id in functions:
            calls.append((node.lineno, func.id))
        elif isinstance(func, ast.Attribute) and func.attr in _SUB_METHODS:
            receiver = func.value
            if (
                (isinstance(receiver, ast.Name) and (receiver.id in modules or receiver.id in patterns))
                or is_re_compile(receiver)
            ):
                calls.append((node.lineno, f".{func.attr}"))
    return sorted(calls)


@pytest.mark.parametrize(
    "source",
    [
        "import re\nre.sub('a', 'b', x)",
        "import re as regex\nregex.subn('a', 'b', x)",
        "from re import sub\nsub('a', 'b', x)",
        "from re import sub as swap\nswap('a', 'b', x)",
        "import re\nre.compile('a').sub('b', x)",
        "import re as r\nP = r.compile('a')\nP.sub('b', x)",
    ],
)
def test_re_sub_guard_detects_every_spelling(source):
    assert _re_sub_calls(source)


def test_re_sub_guard_ignores_unrelated_calls():
    assert _re_sub_calls("import re\nre.match('a', x)\nx.replace('a', 'b')\nother.sub('a')") == []


def test_no_module_outside_naming_calls_re_sub():
    """Spec I3: names are re-derived only in naming.py."""
    offenders = {
        str(path.relative_to(APP_DIR.parent)): calls
        for path in APP_DIR.rglob("*.py")
        if path.name != "naming.py" and (calls := _re_sub_calls(path.read_text(encoding="utf-8")))
    }
    assert offenders == {}
