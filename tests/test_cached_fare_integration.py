"""Opt-in local workbook verification; never downloads audio or uploads workbooks.

KMB_FARE_WORKBOOK=... KMB_FARE_FEED=... KMB_STOP_METADATA=... python -m pytest tests/test_cached_fare_integration.py
The feed is a raw routeFareList JSON; metadata accepts official API or ID-keyed JSON.
"""
import json
import os
from dataclasses import replace
from pathlib import Path

import pytest

from app.kmb_hof.fare_data import (_normalize_route_fare_list, fetch_route_fare_list,
                                    resolve_view_fares)
from app.kmb_hof.generation import _fare_summary
from app.kmb_hof.hof_builder import _supplemental_fares, build_hof_from_route
from app.kmb_hof.models import FareDataset, RouteSelection, StopRecord
from app.kmb_hof.route_data import RouteDataService
from app.kmb_hof.workbook import _parse_workbook_bytes


def test_real_workbook_all_thirteen_variants():
    workbook = os.environ.get('KMB_FARE_WORKBOOK')
    if not workbook:
        pytest.skip('Set KMB_FARE_WORKBOOK for local integration verification')
    feed_path = os.environ.get('KMB_FARE_FEED')
    feed = (_normalize_route_fare_list(json.loads(Path(feed_path).read_text()), feed_path)
            if feed_path else fetch_route_fare_list())
    metadata_path = os.environ.get('KMB_STOP_METADATA')
    if metadata_path:
        rows = json.loads(Path(metadata_path).read_text())
        rows = rows['data'] if 'data' in rows else rows.values()
        feed = replace(feed, stop_metadata={r['stop']: StopRecord(r['stop'], name_en=r['name_en'],
                                                                name_tc=r['name_tc']) for r in rows})
    dataset = _parse_workbook_bytes(Path(workbook).read_bytes())
    dataset = replace(dataset, stops=tuple(replace(s, audio_tc='', audio_en='', audio_pth='')
                                           for s in dataset.stops))
    service = RouteDataService(dataset)
    selections = sorted({(s.route, s.bound, s.route_type) for s in dataset.sequences
                         if s.route in ('681', '680', '968', '263', '249X')})
    assert len(selections) == 13
    for selection in selections:
        view = service.select(RouteSelection(*selection), route_fare_list=feed)
        resolution = resolve_view_fares(feed, view)
        assert resolution is not None, selection
        assert resolution.stop_indices is not None, selection
        entry = resolution.entry
        served = [s for s in view.sequences if s.record_kind == 'stop']
        assert len(resolution.stop_indices) == len(served)
        mapped = dict(zip((s.stop_id for s in served), resolution.stop_indices))
        prices = [entry.fares[i] if i < len(entry.fares) else None for i in resolution.stop_indices]
        names = [feed.stop_metadata[entry.stop_ids[i]].name_en for i in resolution.stop_indices]
        if selection[0] == '680' and selection[1] == '金鐘東':
            assert any('CHUNG ON' in name for name in names) == (selection[2] == '經頌安')
        if selection[0] == '968':
            north = selection[1] == '元朗西'
            index = mapped['TA44N12000' if north else 'TA44S11500']
            assert ('YL235' if north else 'YL793') in feed.stop_metadata[entry.stop_ids[index]].name_en
            if north:
                assert float(entry.fares[index]) == 11.7
        if selection[0] == '263':
            expected = ([7.7, 9.6, 5.1, 5.1, 5.1, 5.1, None] if selection[1] == '屯門站'
                        else [16.9] * 5 + [0.0, None])
            assert [float(p) if p is not None else None for p in prices] == expected
        supplemental, _ = _supplemental_fares(view, feed)
        for seq, price in zip(served, prices):
            if price is None:
                assert (seq.stop_id, seq.sequence) not in supplemental
            else:
                assert supplemental[(seq.stop_id, seq.sequence)] == float(price)
        full, sections, unresolved = _fare_summary(view, FareDataset(), feed)
        assert float(full) == float(entry.fares[0])
        for boundary in view.section_boundaries:
            seq = next((s for s in served if s.sequence == boundary.next_stop_seq), None)
            price = supplemental.get((seq.stop_id, seq.sequence)) if seq else None
            assert boundary.fare_amount == (f'${price:.1f}' if price is not None else 'N/A')
            matching = [r for r in sections if r['off_seq'] == boundary.next_stop_seq]
            if price is not None and matching:
                assert all(float(r['price']) == price for r in matching)
        assert all(r['off_seq'] is None or r['on_seq'] is None
                   or not any(s.sequence == r['off_seq'] and (s.stop_id, s.sequence) in supplemental
                              for s in served) for r in unresolved), selection
        result = build_hof_from_route(view, route_fare_list=feed)
        ddu = result.hof.ddu[0]
        assert float(full) in (ddu.Outbound_price, ddu.Inbound_price)
        previous_price = float(full)
        for seq, price in zip(served, prices):
            if price is None:
                continue
            changed = float(price) != previous_price
            previous_price = float(price)
            from app.kmb_hof.naming import stop_identity
            stop = next(s for s in view.stops if s.stop_id == seq.stop_id)
            name = stop_identity(stop.name_en, stop.name_tc, fallback_id=stop.stop_id).name
            rows = [row for row in result.hof.stopreporter if row.name == name]
            assert rows, (selection, name, price)
            if changed:
                assert any(float(price) in (row.Outbound_sectionfare, row.Inbound_sectionfare)
                           for row in rows), (selection, name, price)
