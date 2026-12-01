from dataclasses import replace

import pytest

from app.kmb_hof.hof_builder import build_hof_from_route
from app.kmb_hof.models import (
    RouteFareList, RouteFareListEntry, RouteSelection, RouteView, SequenceRecord, StopRecord,
)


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


def test_equal_audio_timings_share_despite_different_source_files(monkeypatch):
    monkeypatch.setattr(
        "app.kmb_hof.hof_builder._audio_seconds",
        lambda *args: (4, 5, 3),
    )
    view = make_view("1")
    view = replace(view, stops=tuple(
        replace(stop, audio_tc=f"{stop.stop_id}.wav") for stop in view.stops
    ))
    result = build_hof_from_route(view)
    assert len(result.hof.stopreporter) == 1
    assert result.hof.infosystem[0].busstop_list1_class.db_export == ["Central"] * 2


def test_variant_number_precedes_trailing_display_marker(monkeypatch):
    monkeypatch.setattr(
        "app.kmb_hof.hof_builder._audio_seconds",
        lambda stop, *args: (4 if stop.stop_id == "S1" else 3, 2, 0),
    )
    hof = build_hof_from_route(make_view("1", ("Central|Station>North",) * 2)).hof
    assert [stop.name for stop in hof.stopreporter] == [
        "Central Station North!", "Central Station North2!",
    ]
    assert hof.infosystem[0].busstop_list1_class.db_export == [
        "Central Station North!", "Central Station North2!",
    ]


def fare_view(bound, stop_id):
    stops = (StopRecord(f"START_{bound}", name_en=f"Start {bound}"),
             StopRecord(stop_id, name_en="Central", name_tc="中環"))
    return RouteView(
        RouteSelection("1", bound, "bus"), stops,
        tuple(SequenceRecord("1", bound, "bus", i, stop.stop_id)
              for i, stop in enumerate(stops, 1)),
    )


def fare_list(*views, prices=("5", "6")):
    return RouteFareList(tuple(
        RouteFareListEntry("1", view.selection.bound, "", "", "kmb",
                           tuple(stop.stop_id for stop in view.stops), ("10", price))
        for view, price in zip(views, prices)
    ), "test")


@pytest.mark.parametrize("accumulate", [False, True])
def test_opposite_directions_can_share_one_stop_with_both_fares(accumulate):
    outbound, inbound = fare_view("O", "OUT"), fare_view("I", "IN")
    fares = fare_list(outbound, inbound)
    if accumulate:
        hof = build_hof_from_route(outbound, route_fare_list=fares).hof
        hof = build_hof_from_route(inbound, route_fare_list=fares, hof=hof).hof
        out_list = hof.infosystem[0].busstop_list1_class
        in_list = hof.infosystem[1].busstop_list2_class
    else:
        hof = build_hof_from_route(outbound, opposite_view=inbound, route_fare_list=fares).hof
        out_list = hof.infosystem[0].busstop_list1_class
        in_list = hof.infosystem[0].busstop_list2_class
    central = [stop for stop in hof.stopreporter if stop.EngDisplay == "Central"]
    assert len(central) == 1
    assert (central[0].Outbound_sectionfare, central[0].Inbound_sectionfare) == (5.0, 6.0)
    assert out_list.db_export[-1] == in_list.db_export[-1] == "Central"
    assert out_list.bustops_withid[-1] == in_list.bustops_withid[-1] == central[0].busstopID


@pytest.mark.parametrize("second_fare", ["6", "10"])
def test_used_direction_with_conflicting_or_absent_section_fare_stays_separate(second_fare):
    first, second = fare_view("O", "OUT"), fare_view("O", "OTHER")
    second = replace(second, selection=replace(second.selection, route_type="special"))
    hof = build_hof_from_route(first, route_fare_list=fare_list(first)).hof
    hof = build_hof_from_route(second, route_fare_list=fare_list(second, prices=(second_fare,)), hof=hof).hof
    assert [stop.name for stop in hof.stopreporter if stop.EngDisplay == "Central"] == ["Central", "Central2"]


@pytest.mark.parametrize("display_system", ["Hanover", "Gorba"])
def test_section_control_defaults_to_sectionfare_and_allows_numeric_override(display_system):
    view = make_view("1", ("Central",))
    view = replace(view, control_stops=(StopRecord("SECT01"),), sequences=(
        SequenceRecord("1", "O", "bus", 998, "SECT01", record_kind="section"),
    ) + view.sequences)
    hof = build_hof_from_route(view, display_system=display_system).hof
    section = next(stop for stop in hof.stopreporter if stop.name == "_SECT01")
    assert (section.Outbound_sectionfare, section.Inbound_sectionfare) == ("SectionFare", "SectionFare")
    assert "\nSectionFare\nSectionFare\n" in str(section)
    section.Outbound_sectionfare = 4.5
    section.Inbound_sectionfare = 6.0
    assert (section.Outbound_sectionfare, section.Inbound_sectionfare) == (4.5, 6.0)
