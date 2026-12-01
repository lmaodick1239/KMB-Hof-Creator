"""HOF naming, autoskip identities and infosystem references through the builder."""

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
        sequences=tuple(SequenceRecord(route, bound, "bus", i, stop.stop_id)
                        for i, stop in enumerate(stops, 1)),
    )


def test_mixed_plain_and_autoskip_names_displays_and_repeated_references():
    shapes = [
        ("牛頭角站", "NGAU TAU KOK|STATION", "NGAU TAU KOK STATION", "NGAU TAU KOK@STATION"),
        ("彩虹站", "LOWER|NGAU TAU KOK EST>PARK", "LOWER NGAU TAU KOK EST PARK!", "LOWER@NGAU TAU KOK EST@PARK@"),
        ("彩虹|牛頭角", "LOWER|NGAU TAU KOK EST>PARK", "!LOWER NGAU TAU KOK EST PARK!", "LOWER@NGAU TAU KOK EST@PARK@"),
        ("觀塘市中心", "KWUN TONG TOWN CENTRE", "KWUN TONG TOWN CENTRE", "KWUN TONG TOWN CENTRE"),
        ("黃大仙~祠", "WONG TAI SIN TEMPLE", "~WONG TAI SIN TEMPLE", "WONG TAI SIN TEMPLE"),
    ]
    stops = [StopRecord(f"S{autoskip}-{i}", name_tc=tc, name_en=en, autoskip=autoskip)
             for autoskip in (False, True) for i, (tc, en, _, _) in enumerate(shapes)]
    view = _view(stops)
    hof = build_hof_from_route(view, termini=()).hof
    ordinary = [(name, display) for _, _, name, display in shapes]
    twins = [("_" + name, display) for name, display in ordinary]
    assert [(r.name, r.EngDisplay) for r in hof.stopreporter] == ordinary + twins
    ordinary_names = [name for name, _ in ordinary]
    twin_names = [name for name, _ in twins]
    expected_names = ordinary_names + [name for pair in zip(twin_names, ordinary_names) for name in pair]
    listed = hof.infosystem[0].busstop_list1_class
    assert listed._busstops == expected_names
    records = {record.busstopID: record.name for record in hof.stopreporter}
    assert len(records) == len(hof.stopreporter)
    assert [records[record_id] for record_id in listed.bustops_withid] == expected_names
    assert [(stop.stop_id, name) for stop, name in generation._served_hof_stop_names(view)] == [
        (stop.stop_id, name) for stop, (_, _, ordinary_name, _) in zip(stops, shapes * 2)
        for name in (["_" + ordinary_name, ordinary_name] if stop.autoskip else [ordinary_name])
    ]


def test_list_check_fails_when_a_listed_twin_has_no_record():
    hof = build_hof_from_route(_view([StopRecord("S001", name_en="PLAIN")]), termini=()).hof
    with pytest.raises(HOFBuilderError):
        _validate_infosystem_references(hof, (("direction 1", ["_PLAIN", "PLAIN"], ["x", hof.stopreporter[0].busstopID]),))


@pytest.mark.parametrize("system", ["Hanover", "Gorba"])
def test_real_terminus_trip_key_announcements_and_serialized_rtid_agree(system):
    stops = (StopRecord("S001", name_tc="起", name_en="ORIGIN"),
             StopRecord("S002", name_tc="終", name_en="PING TIN|BUS TERMINUS"))
    sequences = (SequenceRecord("38", "O", "bus", 1, "S001"),
                 SequenceRecord("38", "O", "bus", 2, "S002"))
    view = RouteDataService(Dataset(stops=stops, sequences=sequences)).select(RouteSelection("38", "O", "bus"))
    code = naming.terminus_code("38", "PING TIN|BUS TERMINUS")
    assert view.termini[0].code == code == "38-PIT"
    assert get_trip_key(view) == "38_PIT"
    hof = build_hof_from_route(view, termini=view.termini, display_system=system).hof
    names = {record.name for record in hof.stopreporter}
    assert {"~38_PIT", "#38_PIT"} <= names
    listed = hof.infosystem[0].busstop_list1_class._busstops
    assert listed[0] == naming.welcome_name("38", code) == "~38_PIT"
    assert listed[-1] == naming.thank_you_name("38", code) == "#38_PIT"
    rtid = hof.termini[0].RTID
    assert rtid.endswith("+PING TIN|BUS TERMINUS")
    assert "PIT" not in rtid.split("+")[0]


@pytest.mark.parametrize("autoskip, expected", [
    (False, ["ONE", PHTH_NAME, "TWO", "THREE"]),
    (True, ["_ONE", "ONE", "_TWO", PHTH_NAME, "TWO", "_THREE", "THREE"]),
], ids=["plain", "autoskip"])
def test_infosystem_places_phth_before_the_arrival_and_resolves_every_reference(autoskip, expected):
    stops = [StopRecord("S001", name_en="ONE", autoskip=autoskip),
             StopRecord("S002", name_en="TWO", audio_pth="phth.mp3", autoskip=autoskip),
             StopRecord("S003", name_en="THREE", autoskip=autoskip)]
    hof = build_hof_from_route(_view(stops), termini=()).hof
    listed = hof.infosystem[0].busstop_list1_class
    assert listed._busstops == expected
    records = {record.busstopID: record.name for record in hof.stopreporter}
    assert len(records) == len(hof.stopreporter)
    assert [records[record_id] for record_id in listed.bustops_withid] == expected
