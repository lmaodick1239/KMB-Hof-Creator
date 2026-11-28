from dataclasses import replace

import pytest

from app.kmb_hof.hof_builder import build_hof_from_route
from app.kmb_hof.models import RouteSelection, RouteView, SequenceRecord, StopRecord


def make_view(route, names=("Central", "Central")):
    return RouteView(
        selection=RouteSelection(route, "O", "bus"),
        stops=tuple(StopRecord(f"S{i}", name_en=name) for i, name in enumerate(names)),
        sequences=tuple(SequenceRecord(route, "O", "bus", i + 1, f"S{i}", record_kind="stop") for i in range(len(names))),
    )


@pytest.mark.parametrize("display_system", ["Hanover", "Gorba"])
def test_generated_duplicates_share_entry_and_route_reference(display_system):
    hof = build_hof_from_route(make_view("1"), display_system=display_system).hof
    assert len(hof.stopreporter) == 1
    stops = hof.infosystem[0].busstop_list1_class
    assert stops.db_export == ["Central", "Central"]
    assert stops.bustops_withid == [hof.stopreporter[0].busstopID] * 2


@pytest.mark.parametrize("field", ["ChiSeconds", "EngSeconds", "ManSeconds"])
def test_duration_variants_are_numbered_and_reused(monkeypatch, field):
    monkeypatch.setattr(
        "app.kmb_hof.hof_builder._audio_seconds",
        lambda stop, root, unresolved, audio_timings=None: tuple(
            4 if name == field and stop.stop_id == "S1" else 3
            for name in ("ChiSeconds", "EngSeconds", "ManSeconds")
        ),
    )
    hof = build_hof_from_route(make_view("1", ("Central", "Central", "Central2"))).hof
    assert [s.name for s in hof.stopreporter] == ["Central", "Central3", "Central2"]
    assert [s.EngDisplay for s in hof.stopreporter] == ["Central", "Central", "Central2"]
    second = build_hof_from_route(make_view("2"), hof=hof).hof
    assert len(second.stopreporter) == 3
    route = second.infosystem[-1].busstop_list1_class
    assert route.db_export == ["Central", "Central3"]
    assert route.bustops_withid == [s.busstopID for s in second.stopreporter[:2]]


def test_autoskip_and_arrival_remain_separate():
    view = make_view("1")
    view = replace(view, stops=tuple(replace(s, autoskip=True) for s in view.stops))
    hof = build_hof_from_route(view).hof
    assert [s.name for s in hof.stopreporter] == ["_Central", "Central"]
    assert hof.infosystem[0].busstop_list1_class.db_export == ["_Central", "Central"] * 2
