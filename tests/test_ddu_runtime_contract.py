"""Generated HOF contracts consumed by ddu_pos.osc."""
from dataclasses import replace
import json
import sqlite3
from pathlib import Path

import pytest

from app.kmb_hof.generation import _fare_summary, run_generation_multi
from app.kmb_hof.hof_builder import build_hof_from_route
from app.kmb_hof.models import (
    FareDataset, GenerationOptions, RouteFareList, RouteFareListEntry,
    RouteSelection, RouteView, SectionBoundary, SequenceRecord, StopRecord,
)


def route_view(route_type="正常", bound="O", terminal="END"):
    ids = ("A", "B", "C", "D")
    return RouteView(
        RouteSelection("249X", bound, route_type),
        tuple(StopRecord(sid, name_en=terminal if sid == "D" else sid, autoskip=True) for sid in ids),
        tuple(SequenceRecord("249X", bound, route_type, i, sid) for i, sid in enumerate(ids, 1)),
    )


def fare_feed(bound="O", fares=("10.4", "10.4", "5.1")):
    return RouteFareList((RouteFareListEntry(
        "249X", bound, "A", "END", "kmb", ("A", "B", "C", "D"), fares,
    ),), "fixture")


def test_ddu_navigation_has_one_stop_per_fare_change():
    result = build_hof_from_route(route_view(), route_fare_list=fare_feed())
    hof = result.hof
    # GetRouteBusstopIdent(route, 0) must provide the full-fare DDU header.
    assert hof.ddu[0].Outbound_price == 10.4
    assert hof.ddu[0].sectiontimes_Y == 2
    names = hof.infosystem[0].busstop_list1_class.db_export
    reporters = {r.name: r for r in hof.stopreporter}
    prices = [(name, reporters[name]._Outbound_sectionfare) for name in names
              if reporters[name]._Outbound_sectionfare.startswith("$")]
    assert prices == [("C", "$5.1")]
    assert reporters["B"]._Outbound_sectionfare == "B"
    assert reporters["END"]._Outbound_sectionfare == "END"


def test_ddu_keeps_zero_fare_as_a_real_section():
    result = build_hof_from_route(route_view(), route_fare_list=fare_feed(fares=("10.4", "0", "0")))
    hof = result.hof
    assert hof.ddu[0].sectiontimes_Y == 2
    prices = [r._Outbound_sectionfare for r in hof.stopreporter if r._Outbound_sectionfare.startswith("$")]
    assert prices == ["$0.0"]


def test_terminal_alighting_marker_is_not_reported_as_missing_section_fare():
    view = route_view("大圍站特別班", "I", "TAI WAI STATION")
    marker = SequenceRecord("249X", "I", view.selection.route_type, 998, "SECT", record_kind="section")
    view = replace(view, sequences=(*view.sequences[:3], marker, view.sequences[3]),
                   section_boundaries=(SectionBoundary("SECT", 998, 4, "N/A", "249X"),))
    full, resolved, unresolved = _fare_summary(view, FareDataset(), fare_feed("I", ("10.4",) * 3))
    assert full == "10.4"
    assert resolved == []
    assert unresolved == []
    result = build_hof_from_route(view, route_fare_list=fare_feed("I", ("10.4",) * 3))
    assert result.hof.ddu[0].sectiontimes_Z == 1


def test_project_variants_have_distinct_ddu_headers_and_route_codes(tmp_path):
    special = route_view("大圍站特別班", "I", "TAI WAI STATION")
    normal = route_view()
    options = GenerationOptions("Hanover", frozenset({"hof"}), tmp_path / "audio", tmp_path / "assets", tmp_path)
    report = run_generation_multi((special, normal), FareDataset(), options, {})
    item = next(i for i in report.items if i.family == "hof" and i.item_key == "project")
    database = next(p for p in item.output_paths if p.suffix == ".db")
    with sqlite3.connect(database) as connection:
        headers = connection.execute("SELECT RTNO FROM ddu").fetchall()
        routes = connection.execute("SELECT route FROM infosystem").fetchall()
    assert headers == [("249X1",), ("249X",)]
    assert routes == headers
    text = next(p for p in item.output_paths if p.name.endswith("_v1.hof")).read_text()
    codes = [block.splitlines()[0] for block in text.split("[infosystem_trip]\n")[1:]]
    assert len(codes) == len(set(codes)) == 4
    import struct
    script_codes = [struct.unpack("f", struct.pack("f", int(code)))[0] for code in codes]
    assert len(script_codes) == len(set(script_codes)), "OMSI float route codes must remain distinct"
    manifest = json.loads(report.manifest_path.read_text())
    assert [r["route_type"] for r in manifest["routes"]] == ["大圍站特別班", "正常"]
    assert [r["hof_route"] for r in manifest["routes"]] == ["249X1", "249X"]
    from HOF import HOF_Hanover
    for path in item.output_paths:
        if path.suffix != ".hof":
            continue
        loaded = HOF_Hanover()
        loaded.load_from_hof(str(path))
        assert [info.route for info in loaded.infosystem] == ["249X1", "249X"]
        assert loaded.infosystem[0].busstop_list1_class.db_export == []
        assert loaded.infosystem[0].busstop_list2_class.db_export


@pytest.mark.parametrize("bound", ["O", "I"])
def test_actual_ddu_script_navigates_changes_and_resets_half_fare(bound):
    from omsi_ddu import DDU
    script = Path(__file__).parents[1] / "gitignorefolder" / "ddu_pos.osc"
    if not script.exists():
        pytest.skip("Local vehicle script unavailable")
    result = build_hof_from_route(route_view(bound=bound), route_fare_list=fare_feed(bound))
    vm = DDU(script, result.hof)
    vm.n["ddu_return"] = float(bound == "I")
    vm.settle()
    assert vm.snapshot()["fare"] == "$10.4"
    assert vm.snapshot()["half"] == "$5.2"
    vm.run("trigger:ddu_but_up")
    vm.settle()
    assert vm.snapshot()["section"] == vm.snapshot()["total"] == 2
    assert vm.snapshot()["fare"] == "$5.1"
    assert vm.snapshot()["half"] == "$2.6"
    vm.run("trigger:ddu_but_dn")
    vm.settle()
    assert vm.snapshot()["section"] == 1
    assert vm.snapshot()["fare"] == "$10.4"
    assert vm.snapshot()["half"] == "$5.2"
