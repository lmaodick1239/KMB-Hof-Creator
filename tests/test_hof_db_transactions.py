"""SQLite exports replace the complete HOF atomically without weakening durability."""
from contextlib import closing
import sqlite3

import pytest

from HOF import HOF_Gorba, HOF_Hanover


TABLE_COLUMNS = {
    "ddu": "RTNO Outbound_dir Inbound_dir Outbound_price Inbound_price sectiontimes_Y sectiontimes_Z",
    "stopreporter": "name EngDisplay ChiSeconds EngSeconds ManSeconds Outbound_sectionfare Inbound_sectionfare comment busstopID",
    "termini": "allexit eric destination busfull flip4 flip3 flip2 flip1 RTID",
    "infosystem": "single_or_dual_dir route dir1 dir2 bustoplist1 bustoplist2 busstoplist1_withid busstoplist2_withid trip1_code trip2_code",
    "project_settings": "key value",
}


def sample_hof(hof_class=HOF_Hanover):
    hof = hof_class("Route 30", "Off duty")
    hof.handrail_flag = False
    hof.add_ddu("30", "OUT", "BACK", 4.8, 2.3, 2, 1)
    hof.add_stopreporter("ALPHA", "Alpha", 1, 2, 3, 4.8, 2.3, "first", "S001")
    hof.add_stopreporter("OMEGA", "Omega", 4, 5, 6, 2.3, 0.0, "last", "S002")
    hof.add_terminus(True, "30", "OUT", "FULL", ["page.bmp"])
    hof.add_infosystem(route="30", dir1="OUT", dir2="BACK",
                       bustoplist1=["ALPHA", "OMEGA"], bustoplist2=["OMEGA", "ALPHA"])
    hof.infosystem[0].trip1_class.ericcode = "100001"
    hof.infosystem[0].trip2_class.ericcode = "100002"
    return hof


def database_snapshot(path):
    with closing(sqlite3.connect(path)) as connection:
        schema = connection.execute("SELECT type, name, tbl_name, sql FROM sqlite_master ORDER BY name").fetchall()
        rows = {table: connection.execute(f'SELECT * FROM "{table}" ORDER BY rowid').fetchall()
                for table in TABLE_COLUMNS}
    return schema, rows


def observe_connections(monkeypatch):
    real_connect = sqlite3.connect
    connections, statements, defaults = [], [], []

    def connect(*args, **kwargs):
        connection = real_connect(*args, **kwargs)
        defaults.append(tuple(connection.execute(f"PRAGMA {key}").fetchone()[0]
                              for key in ("journal_mode", "synchronous")))
        connection.set_trace_callback(lambda sql: statements.append((sql, connection.in_transaction)))
        connections.append(connection)
        return connection

    monkeypatch.setattr(sqlite3, "connect", connect)
    return connections, statements, defaults


@pytest.mark.parametrize("existing", [False, True])
def test_schema_and_rows_are_replaced_in_one_durable_transaction(tmp_path, monkeypatch, existing):
    path = tmp_path / "export.db"
    if existing:
        sample_hof().save_to_db(str(path))
    with closing(sqlite3.connect(path)) as connection:
        defaults = tuple(connection.execute(f"PRAGMA {key}").fetchone()[0]
                         for key in ("journal_mode", "synchronous"))
    with monkeypatch.context() as patcher:
        connections, statements, observed_defaults = observe_connections(patcher)
        sample_hof().save_to_db(str(path))
    assert observed_defaults == [defaults]
    writes = [(sql, active) for sql, active in statements
              if sql.lstrip().upper().startswith(("DROP ", "CREATE ", "DELETE ", "INSERT "))]
    assert writes
    assert all(active for _, active in writes), writes
    assert sum(sql.upper().startswith("BEGIN") for sql, _ in statements) == 1
    assert sum(sql.upper().startswith("COMMIT") for sql, _ in statements) == 1
    assert not any(sql.upper().startswith("PRAGMA") for sql, _ in statements)
    with pytest.raises(sqlite3.ProgrammingError, match="closed"):
        connections[0].execute("SELECT 1")
    with closing(sqlite3.connect(path)) as connection:
        assert tuple(connection.execute(f"PRAGMA {key}").fetchone()[0]
                     for key in ("journal_mode", "synchronous")) == defaults
        assert connection.execute("PRAGMA integrity_check").fetchone() == ("ok",)


@pytest.mark.parametrize("hof_class", [HOF_Hanover, HOF_Gorba])
@pytest.mark.parametrize("failure", ["duplicate_stop_id", "invalid_project_name"])
def test_insert_failure_preserves_previous_database_and_closes_connection(
    tmp_path, monkeypatch, hof_class, failure,
):
    path = tmp_path / "existing.db"
    sample_hof(hof_class).save_to_db(str(path))
    with closing(sqlite3.connect(path)) as connection:
        connection.execute("CREATE INDEX old_stop_name ON stopreporter(name)")
    before = database_snapshot(path)
    replacement = sample_hof(hof_class)
    replacement.ddu[0].Outbound_dir = "CHANGED"
    if failure == "duplicate_stop_id":
        replacement.stopreporter[1].busstopID = "S001"
    else:
        replacement.name = object()  # Unsupported SQLite binding in the final table's inserts.
    with monkeypatch.context() as patcher:
        connections, statements, _ = observe_connections(patcher)
        try:
            with pytest.raises(sqlite3.Error):
                replacement.save_to_db(str(path))
            assert database_snapshot(path) == before
            assert sum(sql.upper().startswith("ROLLBACK") for sql, _ in statements) == 1
            with pytest.raises(sqlite3.ProgrammingError, match="closed"):
                connections[0].execute("SELECT 1")
        finally:
            for connection in connections:
                connection.close()
    with closing(sqlite3.connect(path, timeout=0)) as connection:
        connection.execute("BEGIN IMMEDIATE")
        connection.rollback()


@pytest.mark.parametrize("hof_class,hof_type", [(HOF_Hanover, "Hanover"), (HOF_Gorba, "Gorba")])
def test_schema_rows_and_settings_survive_database_roundtrip(tmp_path, hof_class, hof_type):
    path, restored_path = tmp_path / "original.db", tmp_path / "restored.db"
    sample_hof(hof_class).save_to_db(str(path))
    with closing(sqlite3.connect(path)) as connection:
        for table, columns in TABLE_COLUMNS.items():
            assert [row[1] for row in connection.execute(f"PRAGMA table_info({table})")] == columns.split()
        assert connection.execute("SELECT * FROM ddu").fetchall() == [("30", "OUT", "BACK", 4.8, 2.3, 2, 1)]
        assert connection.execute("SELECT * FROM stopreporter").fetchall() == [
            ("ALPHA", "Alpha", 1, 2, 3, 4.8, 2.3, "first", "S001"),
            ("OMEGA", "Omega", 4, 5, 6, 2.3, 0.0, "last", "S002"),
        ]
        assert connection.execute("SELECT * FROM termini").fetchall() == [
            ("_allexit", "30", "OUT", "FULL", "", "", "", "page.bmp", "000030+OUT"),
        ]
        assert connection.execute("SELECT * FROM infosystem").fetchall() == [
            (1, "30", "OUT", "BACK", "ALPHA\nOMEGA", "OMEGA\nALPHA",
             "S001\nS002", "S002\nS001", "100001", "100002"),
        ]
        assert dict(connection.execute("SELECT * FROM project_settings")) == {
            "hof_type": hof_type, "name": "Route 30", "servicetrip": "Off duty", "handrail_flag": "0",
        }
    restored = hof_class()
    restored.load_from_db(str(path))
    assert HOF_Hanover.detect_hof_type_from_db(str(path)) == hof_type
    restored.save_to_db(str(restored_path))
    assert database_snapshot(restored_path) == database_snapshot(path)
