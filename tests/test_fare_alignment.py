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


def test_later_equivalent_platform_wins_even_with_different_price():
    data = feed([entry(["a", "p1", "p2", "z"], ["24", "20.6", "11.7"])],
                dict(a="ORIGIN", p1="TAI LAM TUNNEL BBI (YL232)",
                     p2="TAI LAM TUNNEL BBI (YL235)", z="TERMINAL"))
    route = view(["ORIGIN", "TAI LAM TUNNEL BBI", "TERMINAL"])
    assert _supplemental_fares(route, data)[0] == {("W0", 1): 24, ("W1", 2): 11.7}


def test_exact_platform_id_precedes_equivalent_name():
    data = feed([entry(["a", "p1", "p2", "z"], ["24", "20.6", "11.7"])],
                dict(a="ORIGIN", p1="TAI LAM BBI (YL232)", p2="TAI LAM BBI (YL235)", z="TERMINAL"))
    route = view(["ORIGIN", "TAI LAM BBI", "TERMINAL"], ["a", "p1", "z"])
    assert _supplemental_fares(route, data)[0][("p1", 2)] == 20.6


def test_scrambled_shared_ids_are_not_positionally_authorized():
    data = RouteFareList((entry(["a", "b", "c"], ["20", "10"]),), "test")
    assert fare_data.find_view_fare_entry(data, view(["A", "C", "B"], ["a", "c", "b"], "O")) is None


def test_equally_plausible_feed_variants_remain_unresolved():
    first = entry(["a", "b", "c"], ["20", "10"])
    second = entry(["d", "e", "f"], ["30", "15"])
    names = dict(a="ORIGIN", b="MIDDLE", c="TERMINAL", d="ORIGIN", e="MIDDLE", f="TERMINAL")
    assert fare_data.find_view_fare_entry(feed([first, second], names), view(["ORIGIN", "MIDDLE", "TERMINAL"])) is None


def test_zero_fare_and_missing_terminal_are_not_filled_or_shifted():
    data = feed([entry(["a", "b", "c"], ["16.9", "0"])], dict(a="ORIGIN", b="MIDDLE", c="TERMINAL"))
    assert _supplemental_fares(view(["ORIGIN", "MIDDLE", "TERMINAL"]), data)[0] == {("W0", 1): 16.9, ("W1", 2): 0}


def test_non_adjacent_repeated_names_stay_separate():
    data = feed([entry(["a", "b", "c", "d"], ["20", "15", "10"])], dict(a="LOOP", b="MIDDLE", c="LOOP", d="TERMINAL"))
    fares = _supplemental_fares(view(["LOOP", "MIDDLE", "LOOP", "TERMINAL"]), data)[0]
    assert fares == {("W0", 1): 20, ("W1", 2): 15, ("W2", 3): 10}


def test_metadata_unavailable_keeps_unambiguous_count_legacy():
    data = RouteFareList((entry(["a", "b", "c"], ["20", "10"]),), "test")
    assert _supplemental_fares(view(["A", "B", "C"], bound="O"), data)[0] == {("W0", 1): 20, ("W1", 2): 10}

def test_fetch_attaches_official_names_and_uses_last_good_cache(tmp_path, monkeypatch):
    import json
    from urllib.error import URLError
    payload = json.dumps({'data': [{'stop': 'official', 'name_en': 'CENTRAL', 'name_tc': '中環'}]}).encode()
    monkeypatch.setattr(fare_data, '_fetch_url', lambda url, timeout: payload)
    assert fare_data.fetch_stop_metadata(cache_dir=tmp_path)['official'].name_tc == '中環'
    def offline(url, timeout):
        raise URLError('offline')
    monkeypatch.setattr(fare_data, '_fetch_url', offline)
    assert fare_data.fetch_stop_metadata(cache_dir=tmp_path)['official'].name_en == 'CENTRAL'
    monkeypatch.setattr(fare_data, '_fetch_url', lambda url, timeout: b'{"data": []}')
    assert fare_data.fetch_stop_metadata(cache_dir=tmp_path)['official'].name_en == 'CENTRAL'


def test_route_feed_survives_missing_metadata(monkeypatch):
    import json
    from urllib.error import URLError
    payload = json.dumps({'routeList': {'x': {'route': '680', 'co': ['kmb'], 'bound': {'kmb': 'O'},
        'orig': {'en': 'LEE ON'}, 'dest': {'en': 'ADMIRALTY'},
        'stops': {'kmb': ['a', 'b']}, 'fares': ['20']}}}).encode()
    def fetch(url, timeout):
        if url == fare_data.DEFAULT_ROUTE_FARE_LIST_URL:
            return payload
        raise URLError('offline')
    monkeypatch.setattr(fare_data, '_fetch_url', fetch)
    data = fare_data.fetch_route_fare_list()
    assert data.entries[0].fares == ('20',)


def test_manifest_and_route_boundary_share_later_platform_fare():
    from app.kmb_hof.route_data import _build_section_boundaries
    route = view(['ORIGIN', 'TAI LAM BBI', 'TERMINAL'])
    section = SequenceRecord('680', '金鐘東', '正常', 998, 'SECT1', record_kind='section')
    route = replace(route, sequences=(route.sequences[0], section, *route.sequences[1:]))
    data = feed([entry(['a', 'b', 'c', 'd'], ['24', '20.6', '11.7'])],
                dict(a='ORIGIN', b='TAI LAM BBI (YL232)', c='TAI LAM BBI (YL235)', d='TERMINAL'))
    full, resolved, unresolved = generation._fare_summary(route, FareDataset(), data)
    assert full == '24' and not unresolved
    assert [r['price'] for r in resolved] == ['11.7']
    boundaries = _build_section_boundaries(list(route.sequences), list(route.sequences),
                                          route.selection, route_fare_list=data, stops=route.stops)
    assert boundaries[0].fare_amount == '$11.7'


def test_missing_metadata_does_not_choose_arbitrary_variant():
    data = RouteFareList((entry(['a', 'b', 'c'], ['20', '10']),
                         entry(['d', 'e', 'f'], ['30', '15'])), 'test')
    assert fare_data.find_view_fare_entry(data, view(['A', 'B', 'C'], bound='O')) is None


def test_complete_metadata_rejects_reversed_names():
    data = feed([entry(['a', 'b', 'c'], ['20', '10'])], dict(a='ORIGIN', b='MIDDLE', c='TERMINAL'))
    assert fare_data.find_view_fare_entry(data, view(['TERMINAL', 'MIDDLE', 'ORIGIN'])) is None

def test_fetch_route_feed_attaches_official_metadata(tmp_path, monkeypatch):
    import json
    route = {'routeList': {'x': {'route': '680', 'co': ['kmb'], 'bound': {'kmb': 'O'},
             'orig': {'en': 'LEE ON'}, 'dest': {'en': 'ADMIRALTY'},
             'stops': {'kmb': ['a', 'b']}, 'fares': ['20']}}}
    metadata = {'data': [{'stop': 'a', 'name_en': 'LEE ON', 'name_tc': '利安'},
                         {'stop': 'b', 'name_en': 'ADMIRALTY', 'name_tc': '金鐘'}]}
    monkeypatch.setattr(fare_data, '_fetch_url', lambda url, timeout: json.dumps(
        metadata if url == fare_data.DEFAULT_KMB_STOP_URL else route).encode())
    result = fare_data.fetch_route_fare_list(cache_dir=tmp_path)
    assert result.stop_metadata['a'].name_tc == '利安'
    assert result.entries[0].fares == ('20',)


def test_scrambled_ids_cannot_be_rescued_by_names():
    data = feed([entry(['a', 'b', 'c'], ['20', '10'])], dict(a='ORIGIN', b='MIDDLE', c='TERMINAL'))
    assert fare_data.find_view_fare_entry(data, view(['ORIGIN', 'MIDDLE', 'TERMINAL'], ['a', 'c', 'b'])) is None


def test_fuzzy_ambiguity_preserves_government_fares():
    from app.kmb_hof.hof_builder import build_hof_from_route
    from app.kmb_hof.models import FareRecord, RouteFareRecord
    first = entry(['a', 'b', 'c'], ['20', '10'])
    second = entry(['d', 'e', 'f'], ['30', '15'])
    data = feed([first, second], dict(a='ORIGIN', b='MIDDLE', c='TERMINAL',
                                    d='ORIGIN', e='MIDDLE', f='TERMINAL'))
    government = FareDataset(routes=(RouteFareRecord('680', 'KMB', '680', '22', 1,
        section_fares=(FareRecord('680', 1, 1, 2, 3, '8.2'),)),))
    result = build_hof_from_route(view(['ORIGIN', 'MIDDLE', 'TERMINAL'], bound='O'),
                                  fare_dataset=government, route_fare_list=data)
    middle = next(row for row in result.hof.stopreporter if row.name == 'MIDDLE')
    assert middle.Outbound_sectionfare == 8.2
    assert result.hof.ddu[0].Outbound_price == 22

def test_opposite_direction_is_never_selected_by_names():
    inbound = replace(entry(['a', 'b', 'c'], ['20', '10']), bound='I')
    data = feed([inbound], dict(a='ORIGIN', b='MIDDLE', c='TERMINAL'))
    assert fare_data.find_view_fare_entry(data, view(['ORIGIN', 'MIDDLE', 'TERMINAL'], bound='O')) is None


def test_corrupt_metadata_cache_is_optional(tmp_path, monkeypatch):
    from urllib.error import URLError
    cache = fare_data._get_cache_path(tmp_path, fare_data.DEFAULT_KMB_STOP_URL)
    cache.write_bytes(b'[]\ninvalid')
    def offline(url, timeout):
        raise URLError('offline')
    monkeypatch.setattr(fare_data, '_fetch_url', offline)
    import pytest
    with pytest.raises(fare_data.FareDataError):
        fare_data.fetch_stop_metadata(cache_dir=tmp_path)
