"""Fare precision, unknown values and signed counts across real file formats."""

import sqlite3

import pytest

from HOF import HOF_Hanover


def round_trip(hof, tmp_path, format_name):
    path = tmp_path / ("fares.db" if format_name == "db" else "fares.hof")
    exporter = {"db": hof.save_to_db, "v1": hof.export_hof, "v2": hof.export_hof_v2}[format_name]
    exporter(str(path))
    loaded = HOF_Hanover()
    loader = loaded.load_from_db if format_name == "db" else loaded.load_from_hof
    loader(str(path))
    return loaded, path


@pytest.mark.parametrize("format_name", ["v1", "v2", "db"])
def test_fares_and_signed_counts_survive_a_multi_record_round_trip(tmp_path, format_name):
    hof = HOF_Hanover()
    expected_ddu = []
    expected_stops = []
    fare_text = []
    amounts = [
        (4.85, 2.35, "4.85", "2.35"),
        (0.0, 0.0, "0.0", "0.0"),
        (4.8, 2.3, "4.8", "2.3"),
        (10.0, 2.0, "10.0", "2.0"),
        (1e-7, 1e20, "0.0000001", "100000000000000000000.0"),
    ]
    for assignment in ("constructor", "setter"):
        for full, section, full_text, section_text in amounts:
            route = f"E{len(hof.ddu) + 1}"
            name = f"BOARDING STOP {route}"
            if assignment == "constructor":
                hof.add_ddu(route, "OUT", "BACK", full, section)
                hof.add_stopreporter(name=name, EngDisplay=name,
                                    Outbound_sectionfare=section, Inbound_sectionfare=full)
            else:
                hof.add_ddu(route, "OUT", "BACK")
                hof.add_stopreporter(name=name, EngDisplay=name)
                hof.ddu[-1].Outbound_price = full
                hof.ddu[-1].Inbound_price = section
                hof.stopreporter[-1].Outbound_sectionfare = section
                hof.stopreporter[-1].Inbound_sectionfare = full
            hof.add_infosystem(route=route, dir1="OUT", dir2="BACK",
                               bustoplist1=[name], bustoplist2=[])
            expected_ddu.append((route, "OUT", "BACK", full, section, 0, 0))
            expected_stops.append((name, section, full))
            fare_text.append(([f"${full_text}", f"${section_text}"],
                              [f"${section_text}", f"${full_text}"]))

    for outbound, inbound in [(0.0, -1.0), (-1.0, 0.0), (4.85, -1.0), (-1.0, 2.35)]:
        route = f"E{len(hof.ddu) + 1}"
        hof.add_ddu(route, "OUT", "BACK", outbound, inbound)
        hof.add_infosystem(route=route, dir1="OUT", dir2="BACK", bustoplist1=[], bustoplist2=[])
        expected_ddu.append((route, "OUT", "BACK", outbound, inbound, 0, 0))

    for outbound_dir, inbound_dir in [("", "123"), ("123", ""), ("GATE12", "PLATFORM 123")]:
        for outbound_count, inbound_count in [(-1, 12), (12, -1)]:
            route = f"E{len(hof.ddu) + 1}"
            hof.add_ddu(route, outbound_dir, inbound_dir, 4.85, -1.0, outbound_count, inbound_count)
            hof.add_infosystem(route=route, dir1=outbound_dir, dir2=inbound_dir, bustoplist1=[], bustoplist2=[])
            expected_ddu.append((route, outbound_dir, inbound_dir, 4.85, -1.0, outbound_count, inbound_count))

    loaded, path = round_trip(hof, tmp_path, format_name)
    assert [(d.RTNO, d.Outbound_dir, d.Inbound_dir, d.Outbound_price, d.Inbound_price,
             d.sectiontimes_Y, d.sectiontimes_Z) for d in loaded.ddu] == expected_ddu
    assert [(s.name, s.Outbound_sectionfare, s.Inbound_sectionfare)
            for s in loaded.stopreporter] == expected_stops
    for record_set in (hof, loaded):
        for ddu, stop, (ddu_text, stop_text) in zip(record_set.ddu, record_set.stopreporter, fare_text):
            assert str(ddu).splitlines()[4:6] == ddu_text, ddu.RTNO
            assert str(stop).splitlines()[4:6] == stop_text, stop.name
    if format_name == "db":
        with sqlite3.connect(path) as connection:
            assert connection.execute(
                "SELECT Outbound_price, Inbound_price FROM ddu ORDER BY rowid"
            ).fetchall() == [(row[3], row[4]) for row in expected_ddu]
            assert connection.execute(
                "SELECT Outbound_sectionfare, Inbound_sectionfare FROM stopreporter ORDER BY rowid"
            ).fetchall() == [(row[1], row[2]) for row in expected_stops]


@pytest.mark.parametrize("format_name", ["v1", "v2"])
def test_invalid_negative_fares_and_counts_reload_as_zero_without_corrupting_labels(tmp_path, format_name):
    hof = HOF_Hanover()
    for invalid in [-2.0, -0.5]:
        hof.add_ddu(f"E{len(hof.ddu) + 1}", "OUT", "BACK", invalid, invalid)
    for invalid in [-2, -12]:
        hof.add_ddu(f"E{len(hof.ddu) + 1}", "GATE12", "PLATFORM 123", 0.0, 0.0, invalid, invalid)

    loaded, _ = round_trip(hof, tmp_path, format_name)
    assert [(d.Outbound_dir, d.Inbound_dir, d.Outbound_price, d.Inbound_price,
             d.sectiontimes_Y, d.sectiontimes_Z) for d in loaded.ddu] == [
        ("OUT", "BACK", 0.0, 0.0, 0, 0),
        ("OUT", "BACK", 0.0, 0.0, 0, 0),
        ("GATE12", "PLATFORM 123", 0.0, 0.0, 0, 0),
        ("GATE12", "PLATFORM 123", 0.0, 0.0, 0, 0),
    ]


def test_database_loader_does_not_round_existing_precise_fares(tmp_path):
    hof = HOF_Hanover()
    hof.add_ddu("E32", "OUT", "BACK", 0.0, 0.0)
    hof.add_stopreporter(name="BOARDING STOP", EngDisplay="Boarding stop")
    path = tmp_path / "existing.db"
    hof.save_to_db(str(path))
    with sqlite3.connect(path) as connection:
        connection.execute("UPDATE ddu SET Outbound_price=4.85, Inbound_price=2.35")
        connection.execute("UPDATE stopreporter SET Outbound_sectionfare=2.35, Inbound_sectionfare=4.85")
    loaded = HOF_Hanover()
    loaded.load_from_db(str(path))
    assert (loaded.ddu[0].Outbound_price, loaded.ddu[0].Inbound_price) == (4.85, 2.35)
    assert (loaded.stopreporter[0].Outbound_sectionfare, loaded.stopreporter[0].Inbound_sectionfare) == (2.35, 4.85)
    for exporter in (loaded.export_hof, loaded.export_hof_v2):
        hof_path = tmp_path / "reexported.hof"
        exporter(str(hof_path))
        reloaded = HOF_Hanover()
        reloaded.load_from_hof(str(hof_path))
        assert (reloaded.ddu[0].Outbound_price, reloaded.ddu[0].Inbound_price) == (4.85, 2.35)
        assert (reloaded.stopreporter[0].Outbound_sectionfare, reloaded.stopreporter[0].Inbound_sectionfare) == (2.35, 4.85)
