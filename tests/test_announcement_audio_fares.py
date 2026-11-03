"""Announcement audio exports and endpoint-based fare resolution regressions."""

import wave
from pathlib import Path

from app.kmb_hof import generation
from app.kmb_hof.models import (FareDataset, RouteFareList, RouteFareListEntry,
                                RouteSelection, RouteView, SequenceRecord, StopRecord)
from app.kmb_hof.hof_builder import build_hof_from_route


def test_welcome_and_thankyou_audio_use_hof_trip_names(tmp_path):
    for filename, seconds in (("welcome.wav", 1), ("thanks.wav", 2)):
        with wave.open(str(tmp_path / filename), "wb") as output:
            output.setparams((1, 2, 8000, 0, "NONE", "not compressed"))
            output.writeframes(b"\0\0" * 8000 * seconds)
    welcome = StopRecord("START1W", audio_tc="welcome.wav")
    thanks = StopRecord("END1G", audio_tc="thanks.wav")
    terminal = StopRecord("END", name_en="Central", autoskip=True)
    view = RouteView(RouteSelection("1", "O", "normal"), stops=(welcome, terminal, thanks),
                     sequences=(SequenceRecord("1", "O", "normal", 0, welcome.stop_id, record_kind="announcement"),
                                SequenceRecord("1", "O", "normal", 1, terminal.stop_id),
                                SequenceRecord("1", "O", "normal", 2, thanks.stop_id, record_kind="announcement")))
    results = generation._run_audio_family(view, tmp_path, tmp_path)
    assert {p.name for r in results for p in r.output_paths} == {"_Central.wav", "~1_CEN.wav", "#1_CEN.wav"}
    assert all(r.status == "complete" for r in results)
    assert generation.check_asset_completeness(view, {"audio"}, tmp_path, tmp_path) == []
    welcome_path = next(p for r in results for p in r.output_paths if p.name == "~1_CEN.wav")
    welcome_path.unlink()
    missing = generation.check_asset_completeness(view, {"audio"}, tmp_path, tmp_path)
    assert len(missing) == 1 and "~1_CEN.wav" in missing[0].warnings[0]


def test_full_fare_resolves_actual_terminal_when_bound_is_a_destination_alias():
    stop = StopRecord("WORKBOOK", name_tc="博康巴士總站", name_en="POK HONG|BUS TERMINUS")
    view = RouteView(RouteSelection("249X", "沙田博康", "正常"), stops=(stop,),
                     sequences=(SequenceRecord("249X", "沙田博康", "正常", 1, stop.stop_id),))
    feed = RouteFareList((
        RouteFareListEntry("249X", "O", "POK HONG", "TSING YI STATION", "kmb", ("a", "b"), ("10.4",), destination_tc="青衣站"),
        RouteFareListEntry("249X", "I", "TSING YI STATION", "POK HONG", "kmb", ("c", "d", "e"), ("10.4", "6.7"), destination_tc="博康"),
        RouteFareListEntry("249X", "I", "TSING YI STATION", "TAI WAI STATION", "kmb", ("f", "g"), ("10.4",), destination_tc="大圍站"),
    ), "fixture")
    result = build_hof_from_route(view, fare_dataset=FareDataset(), route_fare_list=feed)
    assert result.hof.ddu[0].Inbound_price == 10.4
    assert result.hof.ddu[0].Outbound_price == -1.0
    assert not [u for u in result.unresolved if u.field_name == "full_fare"]
    assert generation._fare_summary(view, FareDataset(), feed)[0] == "10.4"
    from dataclasses import replace
    section = SequenceRecord("249X", "沙田博康", "正常", 998, "SECT", record_kind="section")
    section_view = replace(view, sequences=(section,) + view.sequences)
    full_fare, resolved, unresolved = generation._fare_summary(section_view, FareDataset(), feed)
    assert full_fare == "10.4"
    assert resolved == []
    assert len(unresolved) == 1 and "does not align" in unresolved[0]["reason"]


def test_endpoint_announcements_align_section_fares_and_thankyou_display():
    from app.kmb_hof.models import Dataset, TerminusRecord
    from app.kmb_hof.route_data import RouteDataService

    stops = (StopRecord("ORIGIN1W", name_en="WELCOME"),
             StopRecord("MID", name_en="Middle", autoskip=True),
             StopRecord("LAST", name_en="Last", autoskip=True),
             StopRecord("END1G", name_en="THANK YOU"))
    sequences = (SequenceRecord("1", "I", "normal", 0, "ORIGIN1W"),
                 SequenceRecord("1", "I", "normal", 1, "MID"),
                 SequenceRecord("1", "I", "normal", 998, "SECT"),
                 SequenceRecord("1", "I", "normal", 2, "LAST"),
                 SequenceRecord("1", "I", "normal", 3, "END1G"))
    feed = RouteFareList((RouteFareListEntry("1", "I", "Origin", "End", "kmb",
                                          ("a", "b", "c", "d"), ("10.4", "6.7", "5.1")),), "fixture")
    view = RouteDataService(Dataset(stops=stops, sequences=sequences)).select(
        RouteSelection("1", "I", "normal"), route_fare_list=feed)
    result = build_hof_from_route(view, route_fare_list=feed,
                                 termini=(TerminusRecord("1-LAST", "1", "Last",
                                                         welcome_display="Welcome", thank_you_display="Last"),))
    by_name = {r.name: r for r in result.hof.stopreporter}
    assert by_name["Middle"].Inbound_sectionfare == 6.7
    assert by_name["Last"].Inbound_sectionfare == 5.1
    assert by_name["_Middle"].Inbound_sectionfare == "_Middle"
    assert by_name["#1_LAST"].EngDisplay == "THANK YOU@FOR TRAVELLING"
    assert view.section_boundaries[0].fare_amount == "$5.1"
    full, resolved, unresolved = generation._fare_summary(view, FareDataset(), feed)
    assert full == "10.4" and unresolved == []
    assert [r["price"] for r in resolved] == ["5.1"]
