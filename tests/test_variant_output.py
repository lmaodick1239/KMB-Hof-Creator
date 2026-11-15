"""Readable special-route aliases retain source identity and safe HOF lookups."""
from dataclasses import replace
import json
import sqlite3
import struct

import pytest

from HOF import HOF_Hanover
from app.kmb_hof import generation
from app.kmb_hof.models import (
    FareDataset, GenerationOptions, RouteFareList, RouteFareListEntry,
    RouteSelection, RouteView, SequenceRecord, StopRecord,
)


def route_view(route, kind="正常", bound="O"):
    return RouteView(
        RouteSelection(route, bound, kind),
        tuple(StopRecord(sid, name_en=sid, autoskip=True) for sid in ("START", "MIDDLE", "END")),
        tuple(SequenceRecord(route, bound, kind, i, sid) for i, sid in
              enumerate(("START", "MIDDLE", "END"), 1)),
    )


def generate(tmp_path, views, single=False):
    options = GenerationOptions("Hanover", frozenset({"hof"}), tmp_path / "audio",
                                tmp_path / "assets", tmp_path)
    feed = RouteFareList(tuple(RouteFareListEntry(
        route, "O", "START", "END", "kmb", ("START", "MIDDLE", "END"), ("10", "5"),
    ) for route in dict.fromkeys(v.selection.route for v in views)), "test")
    run = generation.run_generation if single else generation.run_generation_multi
    report = run(views[0] if single else tuple(views), FareDataset(), options, {}, route_fare_list=feed)
    items = [item for item in report.items if item.family == "hof" and item.output_paths]
    assert items, report.items
    paths = [path for item in items for path in item.output_paths]
    database = next(path for path in paths if path.suffix == ".db")
    with sqlite3.connect(database) as connection:
        labels = [row[0] for row in connection.execute("SELECT RTNO FROM ddu")]
        info = [row[0] for row in connection.execute("SELECT route FROM infosystem")]
    assert labels == info
    return report, labels, paths, json.loads(report.manifest_path.read_text())


@pytest.mark.parametrize("route, expected", [("E32", "E321"), ("E32A", "E32A1"), ("40X", "40X1")])
@pytest.mark.parametrize("single", [False, True])
def test_special_only_outputs_append_suffix_without_losing_letters(tmp_path, route, expected, single):
    report, labels, paths, manifest = generate(tmp_path, (route_view(route, "special"),), single=single)
    assert labels == [expected]
    rows = manifest.get("routes", [manifest])
    assert rows[0]["route"] == route
    assert rows[0]["hof_route"] == expected
    assert float(rows[0]["full_fare"]) == 10


@pytest.mark.parametrize("route, special", [("E32", "E321"), ("E32A", "E32A1"), ("40X", "40X1")])
def test_normal_and_special_keep_readable_labels_in_all_outputs(tmp_path, route, special):
    _, labels, paths, manifest = generate(tmp_path, (route_view(route), route_view(route, "special")))
    assert set(labels) == {route, special}
    assert {(row["route"], row["route_type"], row["hof_route"]) for row in manifest["routes"]} == {
        (route, "正常", route), (route, "special", special),
    }
    for path in paths:
        loaded = HOF_Hanover()
        if path.suffix == ".db":
            loaded.load_from_db(str(path))
        else:
            loaded.load_from_hof(str(path))
        assert {row.RTNO for row in loaded.ddu} == {route, special}, path
        assert {info.route for info in loaded.infosystem} == {route, special}, path


def test_aliases_are_stable_for_queue_order_and_keep_paired_directions_together(tmp_path):
    views = (route_view("E32", "special-b", "I"), route_view("E32"),
             route_view("E32", "special-a"), route_view("E32", "special-b"))
    _, labels, _, manifest = generate(tmp_path / "first", views)
    _, _, _, reversed_manifest = generate(tmp_path / "second", tuple(reversed(views)))
    mapping = lambda data: {(row["route"], row["route_type"], row["bound"]): row["hof_route"]
                            for row in data["routes"]}
    assert mapping(manifest) == mapping(reversed_manifest)
    assert set(labels) == {"E32", "E321", "E322"}
    assert mapping(manifest)[("E32", "special-b", "I")] == "E322"
    assert mapping(manifest)[("E32", "special-b", "O")] == "E322"


def test_real_route_label_reserves_a_special_suffix(tmp_path):
    _, labels, _, manifest = generate(tmp_path, (route_view("E32", "special"), route_view("E321")))
    assert set(labels) == {"E322", "E321"}
    assert {(row["route"], row["hof_route"]) for row in manifest["routes"]} == {
        ("E32", "E322"), ("E321", "E321"),
    }


def test_long_labels_and_safe_numeric_trip_codes_survive_all_roundtrips(tmp_path):
    _, labels, paths, _ = generate(tmp_path, (
        route_view("E32A"), route_view("E32A", "special"),
        route_view("249X"), route_view("249X", "special"),
    ))
    expected_labels = {"E32A", "E32A1", "249X", "249X1"}
    assert set(labels) == expected_labels
    original_codes = None
    for path in paths:
        loaded = HOF_Hanover()
        if path.suffix == ".db":
            loaded.load_from_db(str(path))
        else:
            loaded.load_from_hof(str(path))
        assert {row.RTNO for row in loaded.ddu} == expected_labels, path
        assert {info.route for info in loaded.infosystem} == expected_labels
        codes = {(info.route, direction): int(trip.ericcode)
                 for info in loaded.infosystem
                 for direction, trip in enumerate((info.trip1_class, info.trip2_class))}
        numbers = list(codes.values())
        assert len(set(numbers)) == 8
        assert all(struct.unpack("f", struct.pack("f", code))[0] == code for code in numbers)
        if original_codes is None:
            original_codes = codes
        assert codes == original_codes, path
        assert all(row.Outbound_price == 10 for row in loaded.ddu)


def test_natural_code_collision_reserves_safe_fallback_across_queue_reversal(tmp_path):
    # E32 and 2232 share 223291/223292; 0001 reserves fallback 191/192 without padding.
    views = (route_view("E32"), route_view("2232"), route_view("0001"))
    expected_codes = {("0001", 0): 191, ("0001", 1): 192,
                      ("2232", 0): 223291, ("2232", 1): 223292,
                      ("E32", 0): 291, ("E32", 1): 292}
    for index, queue in enumerate((views, tuple(reversed(views)))):
        _, labels, paths, manifest = generate(tmp_path / str(index), queue)
        assert set(labels) == {"E32", "2232", "0001"}
        assert {(row["route"], row["hof_route"]) for row in manifest["routes"]} == {
            ("E32", "E32"), ("2232", "2232"), ("0001", "0001"),
        }
        for path in paths:
            loaded = HOF_Hanover()
            if path.suffix == ".db":
                loaded.load_from_db(str(path))
            else:
                loaded.load_from_hof(str(path))
            codes = {(info.route, direction): int(trip.ericcode)
                     for info in loaded.infosystem
                     for direction, trip in enumerate((info.trip1_class, info.trip2_class))}
            assert codes == expected_codes, path
            assert len(set(codes.values())) == 6
            assert all(struct.unpack("f", struct.pack("f", code))[0] == code
                       for code in codes.values())
            assert {row.RTNO for row in loaded.ddu} == {"E32", "2232", "0001"}, path


def test_legacy_generic_normal_kind_keeps_base_label(tmp_path):
    _, labels, _, _ = generate(tmp_path, (route_view("101R", "bus"),), single=True)
    assert labels == ["101R"]


@pytest.mark.parametrize("format_name", ["v1", "v2"])
@pytest.mark.parametrize("route", ["E32A1", "E32"])
@pytest.mark.parametrize("inbound", ["", "123", "RETURN"])
def test_known_route_header_precedes_stop_timing_heuristics(tmp_path, format_name, route, inbound):
    hof = HOF_Hanover()
    hof.add_ddu(route, "OUT", inbound, 4.8, 0.0, 2, 1)
    hof.add_infosystem(route=route, dir1="OUT", dir2=inbound,
                       bustoplist1=["A"], bustoplist2=["B"])
    hof.add_stopreporter(name="A", EngDisplay="ALPHA")
    hof.add_stopreporter(name="B", EngDisplay="BRAVO", ManSeconds=-1)
    path = tmp_path / "headers.hof"
    if format_name == "v1":
        hof.export_hof(str(path))
    else:
        hof.export_hof_v2(str(path))
    loaded = HOF_Hanover()
    loaded.load_from_hof(str(path))
    assert [row.RTNO for row in loaded.ddu] == [route]
    ddu = loaded.ddu[0]
    assert (ddu.Outbound_dir, ddu.Inbound_dir) == ("OUT", inbound)
    assert (ddu.Outbound_price, ddu.Inbound_price) == (4.8, 0.0)
    assert (ddu.sectiontimes_Y, ddu.sectiontimes_Z) == (2, 1)
    assert {stop.name for stop in loaded.stopreporter} == {"A", "B"}
    assert all((stop.ChiSeconds, stop.EngSeconds, stop.ManSeconds) == (0, 0, 0)
               for stop in loaded.stopreporter)


@pytest.mark.parametrize("format_name", ["v1", "v2", "db"])
def test_custom_codes_keep_empty_first_direction_and_real_destinations(tmp_path, format_name):
    hof = HOF_Hanover()
    hof.add_ddu("E32A1", "", "RETURN", 0, 4.8, 0, 1)
    hof.add_infosystem(route="E32A1", dir1="", dir2="RETURN", bustoplist1=[], bustoplist2=["ALPHA", "OMEGA"])
    for name in ("ALPHA", "OMEGA"):
        hof.add_stopreporter(name=name, EngDisplay=name)
    info = hof.infosystem[0]
    info.trip1_class.ericcode = "100001"
    info.trip2_class.ericcode = "100002"
    path = tmp_path / ("custom.db" if format_name == "db" else "custom.hof")
    if format_name == "db":
        hof.save_to_db(str(path))
    elif format_name == "v1":
        hof.export_hof(str(path))
    else:
        hof.export_hof_v2(str(path))
    loaded = HOF_Hanover()
    if format_name == "db":
        loaded.load_from_db(str(path))
    else:
        loaded.load_from_hof(str(path))
    assert [row.RTNO for row in loaded.ddu] == ["E32A1"]
    assert loaded.ddu[0].Outbound_price == 0
    assert loaded.ddu[0].Inbound_price == 4.8
    restored = loaded.infosystem[0]
    assert restored.busstop_list1_class.db_export == []
    assert restored.busstop_list2_class.db_export == ["ALPHA", "OMEGA"]
    assert restored.trip1_class.ericcode == "100001"
    assert restored.trip2_class.ericcode == "100002"
    assert restored.direction1 == ""
    assert restored.direction2 == "RETURN"


def test_legacy_eight_column_database_remains_readable(tmp_path):
    hof = HOF_Hanover()
    hof.add_infosystem(route="101R", dir1="OUT", dir2="BACK", bustoplist1=[], bustoplist2=[])
    path = tmp_path / "legacy.db"
    hof.save_to_db(str(path))
    with sqlite3.connect(path) as connection:
        connection.execute("CREATE TABLE legacy_infosystem AS SELECT single_or_dual_dir, route, dir1, dir2, "
                           "bustoplist1, bustoplist2, busstoplist1_withid, busstoplist2_withid FROM infosystem")
        connection.execute("DROP TABLE infosystem")
        connection.execute("ALTER TABLE legacy_infosystem RENAME TO infosystem")
    loaded = HOF_Hanover()
    loaded.load_from_db(str(path))
    assert loaded.infosystem[0].route == "101R"
    assert loaded.infosystem[0].trip1_class.ericcode == "1016391"
    assert loaded.infosystem[0].trip2_class.ericcode == "1016392"
    assert loaded.infosystem[0].busstop_list1_class.db_export == []
