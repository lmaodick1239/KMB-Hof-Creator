"""HOF names, EngDisplay and autoskip twins through hof_builder (NAMING_DESIGN_SPEC 3.1, 3.2, 4)."""

from types import SimpleNamespace

import pytest

from app.kmb_hof import generation, naming
from app.kmb_hof.export_plan import get_trip_key
from app.kmb_hof.hof_builder import PHTH_NAME, HOFBuilderError, _validate_infosystem_references, build_hof_from_route
from app.kmb_hof.models import Dataset, RouteSelection, RouteView, SequenceRecord, StopRecord
from app.kmb_hof.route_data import RouteDataService


def _view(stops, route="101", bound="O"):
    return RouteView(
        selection=RouteSelection(route, bound, "bus"),
        stops=tuple(stops),
        sequences=tuple(
            SequenceRecord(route, bound, "bus", i + 1, s.stop_id, record_kind="stop")
            for i, s in enumerate(stops)
        ),
        termini=(),
    )


def _real_view(terminal_en="PING TIN|BUS TERMINUS", route="38", bound="O"):
    """A view built by RouteDataService so the terminus code comes from the production path."""
    stops = (
        StopRecord("S001", name_tc="起", name_en="ORIGIN"),
        StopRecord("S002", name_tc="終", name_en=terminal_en),
    )
    sequences = (
        SequenceRecord(route, bound, "bus", 1, "S001"),
        SequenceRecord(route, bound, "bus", 2, "S002"),
    )
    return RouteDataService(Dataset(stops=stops, sequences=sequences)).select(RouteSelection(route, bound, "bus"))


# Spec 3.2 / section 10 rows, asserted through hof_builder: (name_tc, name_en, name, EngDisplay)
SHAPES = [
    pytest.param("牛頭角站", "NGAU TAU KOK|STATION", "NGAU TAU KOK STATION", "NGAU TAU KOK@STATION", id="one-marker"),
    pytest.param("彩虹站", "LOWER|NGAU TAU KOK EST>PARK", "LOWER NGAU TAU KOK EST PARK!", "LOWER@NGAU TAU KOK EST@PARK@", id="two-markers-padded"),
    pytest.param("彩虹|牛頭角", "LOWER|NGAU TAU KOK EST>PARK", "!LOWER NGAU TAU KOK EST PARK!", "LOWER@NGAU TAU KOK EST@PARK@", id="pagecode-and-tail"),
    pytest.param("觀塘市中心", "KWUN TONG TOWN CENTRE", "KWUN TONG TOWN CENTRE", "KWUN TONG TOWN CENTRE", id="no-markers"),
    pytest.param("黃大仙~祠", "WONG TAI SIN TEMPLE", "~WONG TAI SIN TEMPLE", "WONG TAI SIN TEMPLE", id="tilde-pagecode"),
]


@pytest.mark.parametrize(("name_tc", "name_en", "name", "display"), SHAPES)
def test_hof_name_and_eng_display_pairs(name_tc, name_en, name, display):
    result = build_hof_from_route(_view([StopRecord("S001", name_tc=name_tc, name_en=name_en)]), termini=())

    assert [(r.name, r.EngDisplay) for r in result.hof.stopreporter] == [(name, display)]


@pytest.mark.parametrize(("name_tc", "name_en", "name", "display"), SHAPES)
def test_autoskip_twin_is_the_underscore_identity_with_the_same_display(name_tc, name_en, name, display):
    stop = StopRecord("S001", name_tc=name_tc, name_en=name_en, autoskip=True)
    result = build_hof_from_route(_view([stop]), termini=())

    assert [(r.name, r.EngDisplay) for r in result.hof.stopreporter] == [("_" + name, display), (name, display)]


def test_stop_without_autoskip_has_one_identity_and_autoskip_has_two():
    stops = [
        StopRecord("S001", name_tc="一", name_en="PLAIN"),
        StopRecord("S002", name_tc="二", name_en="TWINNED", autoskip=True),
    ]
    result = build_hof_from_route(_view(stops), termini=())

    assert [r.name for r in result.hof.stopreporter] == ["PLAIN", "_TWINNED", "TWINNED"]
    info = result.hof.infosystem[0]
    assert info.busstop_list1_class._busstops == ["PLAIN", "_TWINNED", "TWINNED"]


def test_twin_gets_its_own_id_and_is_not_a_copy_of_the_ordinary_record():
    result = build_hof_from_route(_view([StopRecord("S001", name_en="TWINNED", autoskip=True)]), termini=())

    twin, ordinary = result.hof.stopreporter
    assert twin.name != ordinary.name
    assert twin.busstopID != ordinary.busstopID


@pytest.mark.parametrize("autoskip", [False, True])
@pytest.mark.parametrize("audio_pth", ["", "phth.mp3"])
def test_every_list_entry_resolves_to_exactly_one_record_with_twins_on_and_off(autoskip, audio_pth):
    """I1: names and ids in [infosystem_busstop_list] each match one [addbusstop] row."""
    stops = [
        StopRecord("S001", name_tc="一", name_en="ONE|TWO", autoskip=autoskip),
        StopRecord("S002", name_tc="二", name_en="THREE", autoskip=autoskip, audio_pth=audio_pth),
        StopRecord("S001", name_tc="一", name_en="ONE|TWO", autoskip=autoskip),
    ]
    view = RouteView(
        selection=RouteSelection("101", "O", "bus"),
        stops=tuple(stops[:2]),
        sequences=tuple(SequenceRecord("101", "O", "bus", i + 1, s.stop_id, record_kind="stop") for i, s in enumerate(stops)),
        termini=(),
    )

    hof = build_hof_from_route(view, termini=()).hof

    by_id = {}
    for record in hof.stopreporter:
        assert record.busstopID not in by_id
        by_id[record.busstopID] = record.name
    info = hof.infosystem[0].busstop_list1_class
    assert len(info._busstops) == len(info.bustops_withid) > 0
    for name, busstop_id in zip(info._busstops, info.bustops_withid):
        assert by_id[busstop_id] == name
    twins = [n for n in info._busstops if n.startswith("_") and "PleaseHold" not in n]
    assert bool(twins) is autoskip


def test_list_check_fails_when_a_listed_twin_has_no_record():
    """The I1 check is live: a twin in the list without its stopreporter row is rejected."""
    hof = build_hof_from_route(_view([StopRecord("S001", name_en="PLAIN")]), termini=()).hof

    with pytest.raises(HOFBuilderError):
        _validate_infosystem_references(hof, (("direction 1", ["_PLAIN", "PLAIN"], ["x", hof.stopreporter[0].busstopID]),))


@pytest.mark.parametrize("system", ["Hanover", "Gorba"])
def test_welcome_and_thank_you_identities_are_the_trip_key(system):
    """I3: HOF ~/# identities equal ~/# + get_trip_key(view), which carries no terminus-code route prefix."""
    view = _real_view()
    key = get_trip_key(view)
    assert key == "38_PIT"
    assert view.termini[0].code == "38-PIT"

    hof = build_hof_from_route(view, termini=view.termini, display_system=system).hof

    names = {r.name for r in hof.stopreporter}
    assert {"~" + key, "#" + key} <= names
    listed = hof.infosystem[0].busstop_list1_class._busstops
    assert listed[0] == "~" + key
    assert listed[-1] == "#" + key
    assert naming.welcome_name("38", view.termini[0].code) == "~" + key
    assert naming.thank_you_name("38", view.termini[0].code) == "#" + key


@pytest.mark.parametrize("system", ["Hanover", "Gorba"])
def test_terminus_code_is_not_serialized_into_rtid(system):
    """The HOF Termini classes derive RTID from route and destination, so '38-PIT' stays internal."""
    view = _real_view()

    hof = build_hof_from_route(view, termini=view.termini, display_system=system).hof

    rtid = hof.termini[0].RTID
    assert rtid.endswith("+PING TIN|BUS TERMINUS")
    assert "PIT" not in rtid.split("+")[0]


def test_audio_files_for_an_autoskip_stop_are_two_distinct_paths_and_one_for_a_plain_stop(tmp_path, monkeypatch):
    written = []

    def fake(**kwargs):
        written.append(kwargs["target_path"])
        return SimpleNamespace(status="complete", output_path=kwargs["target_path"], warnings=())

    monkeypatch.setattr(generation, "assemble_audio", fake)
    stops = [
        StopRecord("S001", name_tc="一", name_en="PLAIN"),
        StopRecord("S002", name_tc="二", name_en="TWINNED", autoskip=True),
    ]

    generation._run_audio_family(_view(stops), tmp_path, tmp_path)

    assert [p.stem for p in written] == ["PLAIN", "_TWINNED", "TWINNED"]
    assert len(set(written)) == 3


def test_served_hof_stop_names_emits_the_twin_only_for_autoskip_stops():
    stops = [StopRecord("S001", name_en="PLAIN"), StopRecord("S002", name_en="TWINNED", autoskip=True)]

    names = [(stop.stop_id, name) for stop, name in generation._served_hof_stop_names(_view(stops))]

    assert names == [("S001", "PLAIN"), ("S002", "_TWINNED"), ("S002", "TWINNED")]


@pytest.mark.parametrize(
    ("autoskip", "expected"),
    [
        (False, ["ONE", PHTH_NAME, "TWO", "THREE"]),
        (True, ["_ONE", "ONE", "_TWO", PHTH_NAME, "TWO", "_THREE", "THREE"]),
    ],
    ids=["default-unmarked", "autoskip"],
)
def test_infosystem_list_order_with_phth(autoskip, expected):
    """PHTH sits directly before the ordinary entry of the stop that needs it; unmarked stops have no twin."""
    stops = [
        StopRecord("S001", name_en="ONE", autoskip=autoskip),
        StopRecord("S002", name_en="TWO", audio_pth="phth.mp3", autoskip=autoskip),
        StopRecord("S003", name_en="THREE", autoskip=autoskip),
    ]

    hof = build_hof_from_route(_view(stops), termini=()).hof

    assert hof.infosystem[0].busstop_list1_class._busstops == expected


def test_terminus_code_and_welcome_name_share_one_derivation_with_the_trip_key():
    """I3: RouteDataService's code, naming.terminus_code and get_trip_key agree, so ~ + trip key == welcome_name."""
    view = _real_view()
    code = naming.terminus_code("38", "PING TIN|BUS TERMINUS")

    assert view.termini[0].code == code == "38-PIT"
    assert naming.welcome_name("38", code) == "~" + get_trip_key(view) == "~38_PIT"
