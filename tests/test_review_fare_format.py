"""Accepted human fare decimals survive the real HOF and SQLite boundaries."""
import sqlite3

import pytest

from HOF import HOF_Hanover


@pytest.mark.parametrize("format_name", ["v1", "v2", "db"])
@pytest.mark.parametrize("assignment", ["constructor", "setter"])
@pytest.mark.parametrize("full, section, full_text, section_text", [
    (4.85, 2.35, "4.85", "2.35"),
    (0.0, 0.0, "0.0", "0.0"),
    (4.8, 2.3, "4.8", "2.3"),
    (10.0, 2.0, "10.0", "2.0"),
    (1e-7, 1e20, "0.0000001", "100000000000000000000.0"),
])
def test_fare_digits_survive_public_assignment_save_and_reload(
    tmp_path, format_name, assignment, full, section, full_text, section_text,
):
    hof = HOF_Hanover()
    if assignment == "constructor":
        hof.add_ddu("E32", "OUT", "BACK", full, section)
        hof.add_stopreporter(name="BOARDING STOP", EngDisplay="Boarding stop",
                            Outbound_sectionfare=section, Inbound_sectionfare=full)
    else:
        hof.add_ddu("E32", "OUT", "BACK")
        hof.add_stopreporter(name="BOARDING STOP", EngDisplay="Boarding stop")
        hof.ddu[0].Outbound_price = full
        hof.ddu[0].Inbound_price = section
        hof.stopreporter[0].Outbound_sectionfare = section
        hof.stopreporter[0].Inbound_sectionfare = full
    hof.add_infosystem(route="E32", dir1="OUT", dir2="BACK",
                       bustoplist1=["BOARDING STOP"], bustoplist2=[])
    assert str(hof.ddu[0]).splitlines()[4:6] == [f"${full_text}", f"${section_text}"]
    assert str(hof.stopreporter[0]).splitlines()[4:6] == [f"${section_text}", f"${full_text}"]

    path = tmp_path / ("fares.db" if format_name == "db" else "fares.hof")
    if format_name == "db":
        hof.save_to_db(str(path))
        with sqlite3.connect(path) as connection:
            assert connection.execute("SELECT Outbound_price, Inbound_price FROM ddu").fetchone() == (full, section)
            assert connection.execute("SELECT Outbound_sectionfare, Inbound_sectionfare FROM stopreporter").fetchone() == (section, full)
    elif format_name == "v1":
        hof.export_hof(str(path))
    else:
        hof.export_hof_v2(str(path))

    loaded = HOF_Hanover()
    if format_name == "db":
        loaded.load_from_db(str(path))
    else:
        loaded.load_from_hof(str(path))
    assert len(loaded.ddu) == len(loaded.stopreporter) == 1
    assert (loaded.ddu[0].Outbound_price, loaded.ddu[0].Inbound_price) == (full, section)
    assert (loaded.stopreporter[0].Outbound_sectionfare, loaded.stopreporter[0].Inbound_sectionfare) == (section, full)
    assert str(loaded.ddu[0]).splitlines()[4:6] == [f"${full_text}", f"${section_text}"]
    assert str(loaded.stopreporter[0]).splitlines()[4:6] == [f"${section_text}", f"${full_text}"]


@pytest.mark.parametrize("format_name", ["v1", "v2", "db"])
@pytest.mark.parametrize("outbound, inbound", [(0.0, -1.0), (-1.0, 0.0),
                                               (4.85, -1.0), (-1.0, 2.35)])
def test_ddu_unknown_fare_stays_distinct_from_zero_on_reload(tmp_path, format_name, outbound, inbound):
    hof = HOF_Hanover()
    hof.add_ddu("E32", "OUT", "BACK", outbound, inbound)
    hof.add_infosystem(route="E32", dir1="OUT", dir2="BACK", bustoplist1=[], bustoplist2=[])
    path = tmp_path / ("unknown.db" if format_name == "db" else "unknown.hof")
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
    assert len(loaded.ddu) == 1
    assert (loaded.ddu[0].Outbound_price, loaded.ddu[0].Inbound_price) == (outbound, inbound)


@pytest.mark.parametrize("format_name", ["v1", "v2"])
@pytest.mark.parametrize("invalid", [-2.0, -0.5])
def test_ddu_other_negative_fares_keep_existing_zero_fallback(tmp_path, format_name, invalid):
    hof = HOF_Hanover()
    hof.add_ddu("E32", "OUT", "BACK", invalid, invalid)
    path = tmp_path / "invalid.hof"
    if format_name == "v1":
        hof.export_hof(str(path))
    else:
        hof.export_hof_v2(str(path))
    loaded = HOF_Hanover()
    loaded.load_from_hof(str(path))
    assert (loaded.ddu[0].Outbound_price, loaded.ddu[0].Inbound_price) == (0.0, 0.0)


@pytest.mark.parametrize("format_name", ["v1", "v2", "db"])
@pytest.mark.parametrize("outbound_dir, inbound_dir", [("", "123"), ("123", ""),
                                                       ("GATE12", "PLATFORM 123")])
@pytest.mark.parametrize("outbound_count, inbound_count", [(-1, 12), (12, -1)])
def test_ddu_signed_section_count_preserves_complete_direction_labels(
    tmp_path, format_name, outbound_dir, inbound_dir, outbound_count, inbound_count,
):
    hof = HOF_Hanover()
    hof.add_ddu("E32", outbound_dir, inbound_dir, 4.85, -1.0, outbound_count, inbound_count)
    hof.add_infosystem(route="E32", dir1=outbound_dir, dir2=inbound_dir,
                       bustoplist1=[], bustoplist2=[])
    path = tmp_path / ("counts.db" if format_name == "db" else "counts.hof")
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
    assert len(loaded.ddu) == 1
    ddu = loaded.ddu[0]
    assert (ddu.Outbound_dir, ddu.Inbound_dir, ddu.sectiontimes_Y, ddu.sectiontimes_Z) == (
        outbound_dir, inbound_dir, outbound_count, inbound_count,
    )
    assert (ddu.Outbound_price, ddu.Inbound_price) == (4.85, -1.0)


@pytest.mark.parametrize("format_name", ["v1", "v2"])
@pytest.mark.parametrize("invalid", [-2, -12])
def test_ddu_other_negative_section_counts_use_zero_without_corrupting_labels(tmp_path, format_name, invalid):
    hof = HOF_Hanover()
    hof.add_ddu("E32", "GATE12", "PLATFORM 123", 0.0, 0.0, invalid, invalid)
    path = tmp_path / "invalid_counts.hof"
    if format_name == "v1":
        hof.export_hof(str(path))
    else:
        hof.export_hof_v2(str(path))
    loaded = HOF_Hanover()
    loaded.load_from_hof(str(path))
    ddu = loaded.ddu[0]
    assert (ddu.Outbound_dir, ddu.Inbound_dir, ddu.sectiontimes_Y, ddu.sectiontimes_Z) == (
        "GATE12", "PLATFORM 123", 0, 0,
    )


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
