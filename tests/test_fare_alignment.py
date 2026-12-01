"""Ordered bilingual fare mapping, shared across production consumers."""
from dataclasses import replace

from app.kmb_hof import fare_data, generation
from app.kmb_hof.hof_builder import _supplemental_fares, _get_full_fare
from app.kmb_hof.models import (RouteFareList, RouteFareListEntry, RouteSelection,
                                RouteView, SequenceRecord, StopRecord, FareDataset)


def view(names, ids=None, bound="金鐘東"):
    ids = ids or [f"W{i}" for i in range(len(names))]
    return RouteView(RouteSelection("680", bound, "正常"),
                     tuple(StopRecord(sid, name_en=name) for sid, name in zip(ids, names)),
                     tuple(SequenceRecord("680", bound, "正常", i + 1, sid)
                           for i, sid in enumerate(ids)))


def entry(ids, fares, destination="ADMIRALTY (EAST)"):
    return RouteFareListEntry("680", "O", "LEE ON", destination, "kmb", tuple(ids), tuple(fares))


def feed(entries, names):
    return RouteFareList(tuple(entries), "test",
                         {sid: StopRecord(sid, name_en=name) for sid, name in names.items()})


def test_order_selects_normal_not_first_via_variant():
    normal = entry(["a", "b", "c"], ["20", "10"])
    via = entry(["a", "x", "b", "c"], ["21", "19", "10"])
    data = feed([via, normal], dict(a="LEE ON", x="CHUNG ON", b="MIDDLE", c="ADMIRALTY (EAST)"))
    route = view(["LEE ON", "MIDDLE", "ADMIRALTY EAST"])
    assert fare_data.find_view_fare_entry(data, route) == normal
    assert _get_full_fare("680", None, route.selection.bound, data, route) == 20
    assert _supplemental_fares(route, data)[0] == {("W0", 1): 20, ("W1", 2): 10}
    assert fare_data.find_view_fare_entry(data, view(["LEE ON", "CHUNG ON", "MIDDLE", "ADMIRALTY EAST"])) == via


def test_later_equivalent_platform_fare_is_shared_by_manifest_and_route_boundary():
    from app.kmb_hof.route_data import _build_section_boundaries

    data = feed([entry(["a", "p1", "p2", "z"], ["24", "20.6", "11.7"])],
                dict(a="ORIGIN", p1="TAI LAM TUNNEL BBI (YL232)",
                     p2="TAI LAM TUNNEL BBI (YL235)", z="TERMINAL"))
    route = view(["ORIGIN", "TAI LAM TUNNEL BBI", "TERMINAL"])
    assert _supplemental_fares(route, data)[0] == {("W0", 1): 24, ("W1", 2): 11.7}

    # The same later-platform resolution must reach both downstream consumers.
    section = SequenceRecord("680", "金鐘東", "正常", 998, "SECT1", record_kind="section")
    route = replace(route, sequences=(route.sequences[0], section, *route.sequences[1:]))
    full, resolved, unresolved = generation._fare_summary(route, FareDataset(), data)
    assert full == "24" and not unresolved
    assert [r["price"] for r in resolved] == ["11.7"]
    boundaries = _build_section_boundaries(list(route.sequences), list(route.sequences),
                                          route.selection, route_fare_list=data, stops=route.stops)
    assert boundaries[0].fare_amount == "$11.7"


def test_exact_platform_id_precedes_equivalent_name():
    data = feed([entry(["a", "p1", "p2", "z"], ["24", "20.6", "11.7"])],
                dict(a="ORIGIN", p1="TAI LAM BBI (YL232)", p2="TAI LAM BBI (YL235)", z="TERMINAL"))
    route = view(["ORIGIN", "TAI LAM BBI", "TERMINAL"], ["a", "p1", "z"])
    assert _supplemental_fares(route, data)[0][("p1", 2)] == 20.6


def test_ambiguous_feed_variants_leave_government_fares_authoritative():
    from app.kmb_hof.hof_builder import build_hof_from_route
    from app.kmb_hof.models import FareRecord, RouteFareRecord

    first = entry(["a", "b", "c"], ["20", "10"])
    second = entry(["d", "e", "f"], ["30", "15"])
    data = feed([first, second], dict(a="ORIGIN", b="MIDDLE", c="TERMINAL",
                                     d="ORIGIN", e="MIDDLE", f="TERMINAL"))
    route = view(["ORIGIN", "MIDDLE", "TERMINAL"])
    assert fare_data.find_view_fare_entry(data, route) is None

    government = FareDataset(routes=(RouteFareRecord("680", "KMB", "680", "22", 1,
        section_fares=(FareRecord("680", 1, 1, 2, 3, "8.2"),)),))
    result = build_hof_from_route(replace(route, selection=replace(route.selection, bound="O")),
                                 fare_dataset=government, route_fare_list=data)
    middle = next(row for row in result.hof.stopreporter if row.name == "MIDDLE")
    assert middle.Outbound_sectionfare == 8.2
    assert result.hof.ddu[0].Outbound_price == 22


def test_zero_fare_and_missing_terminal_are_not_filled_or_shifted():
    data = feed([entry(["a", "b", "c"], ["16.9", "0"])], dict(a="ORIGIN", b="MIDDLE", c="TERMINAL"))
    assert _supplemental_fares(view(["ORIGIN", "MIDDLE", "TERMINAL"]), data)[0] == {("W0", 1): 16.9, ("W1", 2): 0}


def test_non_adjacent_repeated_names_stay_separate():
    data = feed([entry(["a", "b", "c", "d"], ["20", "15", "10"])], dict(a="LOOP", b="MIDDLE", c="LOOP", d="TERMINAL"))
    fares = _supplemental_fares(view(["LOOP", "MIDDLE", "LOOP", "TERMINAL"]), data)[0]
    assert fares == {("W0", 1): 20, ("W1", 2): 15, ("W2", 3): 10}


def test_metadata_free_legacy_mapping_requires_unique_variant_and_consistent_ids():
    data = RouteFareList((entry(["a", "b", "c"], ["20", "10"]),), "test")
    assert _supplemental_fares(view(["A", "B", "C"], bound="O"), data)[0] == {("W0", 1): 20, ("W1", 2): 10}
    assert fare_data.find_view_fare_entry(data, view(["A", "C", "B"], ["a", "c", "b"], "O")) is None

    variants = replace(data, entries=(*data.entries, entry(["d", "e", "f"], ["30", "15"])))
    assert fare_data.find_view_fare_entry(variants, view(["A", "B", "C"], bound="O")) is None


def test_complete_metadata_cannot_override_order_ids_or_direction():
    data = feed([entry(["a", "b", "c"], ["20", "10"])], dict(a="ORIGIN", b="MIDDLE", c="TERMINAL"))
    assert fare_data.find_view_fare_entry(data, view(["TERMINAL", "MIDDLE", "ORIGIN"])) is None
    assert fare_data.find_view_fare_entry(data, view(["ORIGIN", "MIDDLE", "TERMINAL"], ["a", "c", "b"])) is None

    inbound = replace(data.entries[0], bound="I")
    opposite = replace(data, entries=(inbound,))
    assert fare_data.find_view_fare_entry(opposite, view(["ORIGIN", "MIDDLE", "TERMINAL"], bound="O")) is None


def test_fetch_official_metadata_reuses_last_good_cache_but_rejects_corruption(tmp_path, monkeypatch):
    import json
    from urllib.error import URLError
    import pytest

    payload = json.dumps({"data": [{"stop": "official", "name_en": "CENTRAL", "name_tc": "中環"}]}).encode()
    monkeypatch.setattr(fare_data, "_fetch_url", lambda url, timeout: payload)
    assert fare_data.fetch_stop_metadata(cache_dir=tmp_path)["official"].name_tc == "中環"

    def offline(url, timeout):
        raise URLError("offline")

    monkeypatch.setattr(fare_data, "_fetch_url", offline)
    assert fare_data.fetch_stop_metadata(cache_dir=tmp_path)["official"].name_en == "CENTRAL"
    monkeypatch.setattr(fare_data, "_fetch_url", lambda url, timeout: b'{"data": []}')
    assert fare_data.fetch_stop_metadata(cache_dir=tmp_path)["official"].name_en == "CENTRAL"

    cache = fare_data._get_cache_path(tmp_path, fare_data.DEFAULT_KMB_STOP_URL)
    cache.write_bytes(b"[]\ninvalid")
    monkeypatch.setattr(fare_data, "_fetch_url", offline)
    with pytest.raises(fare_data.FareDataError):
        fare_data.fetch_stop_metadata(cache_dir=tmp_path)


def test_route_feed_attaches_official_names_but_survives_metadata_outage(tmp_path, monkeypatch):
    import json
    from urllib.error import URLError

    route = {"routeList": {"x": {"route": "680", "co": ["kmb"], "bound": {"kmb": "O"},
             "orig": {"en": "LEE ON"}, "dest": {"en": "ADMIRALTY"},
             "stops": {"kmb": ["a", "b"]}, "fares": ["20"]}}}
    metadata = {"data": [{"stop": "a", "name_en": "LEE ON", "name_tc": "利安"},
                         {"stop": "b", "name_en": "ADMIRALTY", "name_tc": "金鐘"}]}
    monkeypatch.setattr(fare_data, "_fetch_url", lambda url, timeout: json.dumps(
        metadata if url == fare_data.DEFAULT_KMB_STOP_URL else route).encode())
    result = fare_data.fetch_route_fare_list(cache_dir=tmp_path)
    assert result.stop_metadata["a"].name_tc == "利安"
    assert result.entries[0].fares == ("20",)

    def fetch(url, timeout):
        if url == fare_data.DEFAULT_ROUTE_FARE_LIST_URL:
            return json.dumps(route).encode()
        raise URLError("offline")

    monkeypatch.setattr(fare_data, "_fetch_url", fetch)
    # An empty metadata cache makes this an actual outage, not last-good reuse.
    result = fare_data.fetch_route_fare_list(cache_dir=tmp_path / "no-metadata")
    assert result.entries[0].fares == ("20",)
