"""Route selection, interleaved controls, section fares, and terminal identities."""

import pytest

from app.kmb_hof.models import (
    Dataset,
    FareDataset,
    FareRecord,
    RouteFareList,
    RouteFareListEntry,
    RouteFareRecord,
    RouteSelection,
    SectionBoundary,
    SequenceRecord,
    StopRecord,
)
from app.kmb_hof.route_data import RouteDataService, RouteDataValidationError


SEL = RouteSelection("606", "Bound", "normal")


def _seqs(*rows):
    return tuple(
        SequenceRecord("606", "Bound", "normal", seq, stop_id, start=start)
        for seq, stop_id, start in rows
    )


def test_exact_selection_sorts_sequences_but_preserves_revisits_unknowns_and_start_fields():
    stops = tuple(StopRecord(f"S{i:03d}", name_en=f"Stop{i}") for i in range(1, 4))
    sequences = _seqs(
        (10, "S003", None), (2, "S002", None), (1, "S001", "S001"),
        (3, "S001", None), (4, "UNKNOWN", None), (5, "S001", None),
    ) + (
        SequenceRecord("606", "Other", "normal", 1, "S001"),
        SequenceRecord("607", "Bound", "normal", 1, "S001"),
        SequenceRecord("606", "Bound", "tram", 1, "S001"),
    )
    service = RouteDataService(Dataset(stops=stops, sequences=sequences))
    view = service.select(SEL)
    assert view.selection == SEL
    assert [(row.route, row.bound, row.route_type, row.sequence, row.stop_id, row.start, row.record_kind)
            for row in view.sequences] == [
        ("606", "Bound", "normal", 1, "S001", "S001", "stop"),
        ("606", "Bound", "normal", 2, "S002", None, "stop"),
        ("606", "Bound", "normal", 3, "S001", None, "stop"),
        ("606", "Bound", "normal", 4, "UNKNOWN", None, "stop"),
        ("606", "Bound", "normal", 5, "S001", None, "stop"),
        ("606", "Bound", "normal", 10, "S003", None, "stop"),
    ]
    # The served records retain source order and repeated occurrences, but not unknown IDs.
    assert view.stops == (stops[2], stops[1], stops[0], stops[0], stops[0])
    unmatched = RouteSelection("999", "Z", "train")
    empty = service.select(unmatched)
    assert empty.selection == unmatched
    assert empty.sequences == empty.stops == empty.termini == empty.section_boundaries == empty.control_stops == ()


def test_interleaved_annotations_preserve_source_order_and_stay_apart_from_served_stops():
    stops = (
        StopRecord("S001", name_en="Central"), StopRecord("S002", name_en="Admiralty"),
        StopRecord("S003", name_en="Wan Chai"), StopRecord("S998", name_en="Stop998"),
        StopRecord("S999", name_en="Stop999"), StopRecord("BLANK00001"),
        StopRecord("ATTEN10010", name_en="Attention"),
    )
    sequences = _seqs(
        (1, "S001", "S001"), (2, "S002", None),
        (999, "ATTEN10010", None), (24, "NOTEEH0003", None), (999, "BLANK00001", None),
        (25, "S003", None), (999, "NOTE_CONSTRUCTION", None),
        (998, "S998", None), (999, "S999", None),
    )
    view = RouteDataService(Dataset(stops=stops, sequences=sequences)).select(SEL)
    assert [(row.sequence, row.stop_id, row.record_kind) for row in view.sequences] == [
        (1, "S001", "stop"), (2, "S002", "stop"),
        (999, "ATTEN10010", "annotation"), (24, "NOTEEH0003", "annotation"),
        (999, "BLANK00001", "annotation"), (25, "S003", "stop"),
        (999, "NOTE_CONSTRUCTION", "annotation"), (998, "S998", "stop"), (999, "S999", "stop"),
    ]
    assert view.sequences[0].start == "S001"
    assert all(row.start is None for row in view.sequences[1:])
    assert view.stops == stops[:5]
    assert view.control_stops == (stops[6], stops[5])
    assert view.section_boundaries == ()


@pytest.mark.parametrize("stop_id", ["", "   "], ids=["empty", "whitespace"])
def test_ordinary_stop_requires_a_nonblank_id(stop_id):
    service = RouteDataService(Dataset(sequences=_seqs((1, stop_id, None))))
    with pytest.raises(RouteDataValidationError, match="missing or blank stop_id"):
        service.select(SEL)


def test_control_prefix_variants_are_classified_without_stop_records():
    sections = ("SECT", "SECT1", "SECT_ZONE_A", "SECTION")
    annotations = ("ATTEN", "ATTEN1", "ATTENTION", "NOTE", "NOTE1", "NOTES")
    sequences = _seqs(*[(998, name, None) for name in sections],
                      *[(999, name, None) for name in annotations])
    view = RouteDataService(Dataset(sequences=sequences)).select(SEL)
    assert [(row.stop_id, row.record_kind) for row in view.sequences] == [
        ("SECT", "section"), ("SECT1", "section"), ("SECT_ZONE_A", "section"), ("SECTION", "section"),
        ("ATTEN", "annotation"), ("ATTEN1", "annotation"), ("ATTENTION", "annotation"),
        ("NOTE", "annotation"), ("NOTE1", "annotation"), ("NOTES", "annotation"),
    ]
    assert view.stops == view.control_stops == ()


def test_section_boundaries_follow_source_order_and_handle_the_end_of_route():
    stops = tuple(StopRecord(f"S{i:03d}", name_en=f"Stop{i}") for i in range(1, 6))
    sequences = _seqs(
        (1, "S001", None), (2, "S002", None), (998, "SECT100010", None), (3, "S003", None),
        (998, "SECT2", None), (4, "S004", None), (5, "S005", None), (998, "SECT_END", None),
    )
    view = RouteDataService(Dataset(stops=stops, sequences=sequences)).select(SEL)
    assert [(row.sequence, row.stop_id) for row in view.sequences] == [
        (1, "S001"), (2, "S002"), (998, "SECT100010"), (3, "S003"),
        (998, "SECT2"), (4, "S004"), (5, "S005"), (998, "SECT_END"),
    ]
    assert view.stops == stops
    assert view.section_boundaries == (
        SectionBoundary("SECT100010", 998, 3, "N/A", "606", 2),
        SectionBoundary("SECT2", 998, 4, "N/A", "606", 3),
        SectionBoundary("SECT_END", 998, None, "N/A", "606"),
    )


def test_section_fare_resolves_from_either_feed_and_is_na_without_one():
    stops = tuple(StopRecord(f"S{i:03d}", name_en=f"Stop{i}") for i in range(1, 4))
    service = RouteDataService(Dataset(stops=stops, sequences=_seqs(
        (1, "S001", None), (998, "SECT100010", None), (2, "S002", None), (3, "S003", None),
    )))
    assert service.select(SEL).section_boundaries == (
        SectionBoundary("SECT100010", 998, 2, "N/A", "606", 1),
    )
    fare_dataset = FareDataset(routes=(RouteFareRecord(
        route_id="606", full_fare="10.0", section_fares=(
            FareRecord(route_id="606", route_seq=1, day_code=1, on_seq=998, off_seq=10, price="5.5"),
        ),
    ),))
    crawler = RouteFareList((RouteFareListEntry(
        "606", "Bound", "Stop1", "Stop3", "kmb",
        stop_ids=("S001", "S002", "S003"), fares=("10.0", "5.5"),
    ),), "test")
    expected = (SectionBoundary("SECT100010", 998, 2, "$5.5", "606", 1),)
    assert service.select(SEL, fare_dataset=fare_dataset).section_boundaries == expected
    assert service.select(SEL, route_fare_list=crawler).section_boundaries == expected


def test_announcement_records_are_classified_but_the_terminal_supplies_terminus_displays():
    stops = (
        StopRecord("ORIGIN", name_tc="起點", name_en="Origin"),
        StopRecord("TERMINAL", name_tc="終點", name_en="Terminal"),
        StopRecord("ORIGIN101W", name_tc="歡迎", name_en="WELCOME ONBOARD"),
        StopRecord("TERMINAL101G", name_tc="多謝", name_en="THANK YOU"),
    )
    sequences = (
        SequenceRecord("101", "Terminal", "正常", 0, "ORIGIN101W", start="ORIGIN"),
        SequenceRecord("101", "Terminal", "正常", 1, "ORIGIN"),
        SequenceRecord("101", "Terminal", "正常", 2, "TERMINAL"),
        SequenceRecord("101", "Terminal", "正常", 3, "TERMINAL101G", start="TERMINAL"),
    )
    view = RouteDataService(Dataset(stops=stops, sequences=sequences)).select(
        RouteSelection("101", "Terminal", "正常")
    )
    assert [row.record_kind for row in view.sequences] == ["announcement", "stop", "stop", "announcement"]
    (terminus,) = view.termini
    assert (terminus.code, terminus.destination, terminus.welcome_display, terminus.thank_you_display,
            terminus.bound) == ("101-TER", "Terminal", "Terminal", "Terminal", "Terminal")


def _terminal_stops():
    return (
        StopRecord("ORIGIN0001", name_en="Origin"),
        StopRecord("MIDDLE0001", name_en="Middle"),
        StopRecord("LAST000001", name_en="Last Stop"),
    )


def test_terminal_skips_trailing_controls_and_thank_you_announcement():
    sequences = _seqs(
        (0, "ORIGIN0001606W", "ORIGIN0001"),
        (1, "ORIGIN0001", "ORIGIN0001"),
        (998, "SECT100010", "ORIGIN0001"),
        (2, "MIDDLE0001", "ORIGIN0001"),
        (3, "LAST000001", "ORIGIN0001"),
        (4, "LAST000001606G", "ORIGIN0001"),
        (998, "SECT100020", "ORIGIN0001"),
        (999, "BLANK00001", "ORIGIN0001"),
        (999, "ATTEN10010", "ORIGIN0001"),
    )
    view = RouteDataService(Dataset(stops=_terminal_stops(), sequences=sequences)).select(SEL)
    assert len(view.termini) == 1
    assert view.termini[0].welcome_display == view.termini[0].thank_you_display == "Last Stop"


def test_terminal_unresolved_when_only_announcements_and_controls():
    sequences = _seqs(
        (0, "ORIGIN0001606W", "ORIGIN0001"),
        (1, "LAST000001606G", "ORIGIN0001"),
        (998, "SECT100010", None),
        (999, "BLANK00001", None),
    )
    view = RouteDataService(Dataset(stops=_terminal_stops(), sequences=sequences)).select(SEL)
    assert view.termini == ()


def test_unsuffixed_row_with_start_after_last_stop_is_the_terminal():
    stops = (
        StopRecord("ORIGIN0001", name_en="Origin"),
        StopRecord("LAST000001", name_en="Last Stop"),
    )
    sequences = _seqs((1, "ORIGIN0001", "ORIGIN0001"), (2, "LAST000001", "ORIGIN0001"))
    view = RouteDataService(Dataset(stops=stops, sequences=sequences)).select(SEL)
    assert [row.record_kind for row in view.sequences] == ["stop", "stop"]
    assert view.termini[0].thank_you_display == "Last Stop"


@pytest.mark.parametrize("terminal_stop", [None, StopRecord("LAST000001", name_en="")])
def test_terminal_unresolved_when_terminal_stop_unknown_or_unnamed(terminal_stop):
    stops = (StopRecord("ORIGIN0001", name_en="Origin"),)
    if terminal_stop is not None:
        stops += (terminal_stop,)
    sequences = _seqs((1, "ORIGIN0001", None), (2, "LAST000001", None), (3, "LAST000001606G", None))
    view = RouteDataService(Dataset(stops=stops, sequences=sequences)).select(SEL)
    assert view.termini == ()


def test_terminus_fields_are_english_and_use_route_code():
    """The terminal's English name supplies identity and display, never its bound or Chinese name."""
    stops = (
        StopRecord("ORIGIN", name_tc="起點", name_en="Origin"),
        StopRecord("TERMINAL", name_tc="坪田", name_en="PING TIN|BUS TERMINUS"),
    )
    sequences = (
        SequenceRecord("38", "O", "1", 1, "ORIGIN"),
        SequenceRecord("38", "O", "1", 2, "TERMINAL"),
    )
    view = RouteDataService(Dataset(stops=stops, sequences=sequences)).select(RouteSelection("38", "O", "1"))
    (terminus,) = view.termini
    assert terminus.code == "38-PIT"
    assert terminus.destination == "PING TIN|BUS TERMINUS"
    assert terminus.welcome_display == terminus.thank_you_display == "PING TIN|BUS TERMINUS"
    assert terminus.bound == "O"
