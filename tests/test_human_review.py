"""Local human fare corrections: scoped, exact and safe to persist."""
from dataclasses import replace
import json

import pytest

from app.kmb_hof import human_review as review
from app.kmb_hof.models import (FareDataset, FareRecord, GenerationOptions, RouteFareList,
    RouteFareListEntry, RouteFareRecord, RouteSelection, RouteView, SectionBoundary,
    SequenceRecord, StopRecord)


def test_saved_zero_and_unknown_remain_distinct_and_selection_scoped(tmp_path):
    selection = RouteSelection("31M", "O", "express")
    record = review.RouteReview(selection, {"full_fare": "0"})
    path = tmp_path / "human-review.json"
    review.save_reviews(path, review.ReviewDocument("book", (record,)))
    loaded = review.load_reviews(path)
    assert review.review_for_selection(loaded, selection).fares == {"full_fare": "0"}
    assert review.review_for_selection(loaded, replace(selection, bound="I")) is None
    review.save_reviews(path, review.ReviewDocument("book", (
        replace(record, fares={"full_fare": None}),)))
    assert review.load_reviews(path).routes[0].fares == {"full_fare": None}


@pytest.mark.parametrize("value", ["-1", "NaN", "Infinity", "-Infinity", "no fare", "", 0, False])
def test_invalid_fare_is_rejected_without_overwriting_saved_file(tmp_path, value):
    path = tmp_path / "human-review.json"
    selection = RouteSelection("31M", "O", "normal")
    review.save_reviews(path, review.ReviewDocument("book", (
        review.RouteReview(selection, {"full_fare": "12.30"}),)))
    before = path.read_bytes()
    with pytest.raises(review.ReviewError):
        review.save_reviews(path, review.ReviewDocument("book", (
            review.RouteReview(selection, {"full_fare": value}),)))
    assert path.read_bytes() == before


@pytest.mark.parametrize("payload", ["{", "[]", '{"version":2,"routes":[]}',
    '{"version":1,"workbook_sha256":"book","routes":[],"typo":true}',
    '{"version":1,"version":1,"routes":[]}',
    '{"version":true,"routes":[]}'])
def test_corrupt_or_unsupported_json_is_preserved(tmp_path, payload):
    path = tmp_path / "human-review.json"
    path.write_text(payload)
    with pytest.raises(review.ReviewError):
        review.load_reviews(path)
    with pytest.raises(review.ReviewError):
        review.save_reviews(path, review.ReviewDocument())
    assert path.read_text() == payload


def test_duplicate_selections_are_rejected(tmp_path):
    record = review.RouteReview(RouteSelection("31M", "O", "normal"))
    with pytest.raises(review.ReviewError):
        review.save_reviews(tmp_path / "review.json", review.ReviewDocument(routes=(record, record)))


def route(ids=("a", "b", "z"), bound="O", variant="normal"):
    selection = RouteSelection("31M", bound, variant)
    return RouteView(selection,
        tuple(StopRecord(sid, name_en=sid.upper()) for sid in dict.fromkeys(ids)),
        tuple(SequenceRecord("31M", bound, variant, i + 1, sid) for i, sid in enumerate(ids)))


def source(ids=("a", "b", "z"), fares=("12.30", "5.5"), route_id="31M", bound="O"):
    return RouteFareListEntry(route_id, bound, "A", "Z", "kmb", tuple(ids), tuple(fares))


def feed(*entries):
    return RouteFareList(tuple(entries), "fixture")


def apply(view, record, data=None, government=None, workbook="book", saved="book"):
    return review.apply_reviews((view,), review.ReviewDocument(saved, (record,)), workbook,
                                government, data)[0]


def test_no_record_preserves_original_view_and_model_defaults(tmp_path):
    view = route()
    assert view.fare_review is None
    options = GenerationOptions("Hanover", frozenset(), tmp_path, tmp_path, tmp_path)
    assert options.human_review is None
    result = review.apply_reviews((view,), review.ReviewDocument(), "book", None, None)
    assert result[0] is view
    assert review.review_manifest(view) == {}


def test_manual_values_replace_populated_automatic_values_exactly():
    view = route()
    record = review.RouteReview(view.selection,
        {"full_fare": "0", review.stop_key(view, 1): "4.85"})
    result = apply(view, record, feed(source()))
    effective = result.fare_review
    assert effective.applied and not effective.stale
    assert effective.full_fare == "0"
    assert effective.boarding_fares == {("a", 1): "12.30", ("b", 2): "4.85"}
    assert effective.automatic_full_fare == "12.30"
    assert effective.automatic_boarding_fares == {("a", 1): "12.30", ("b", 2): "5.5"}
    assert effective.provenance == {"full_fare": "manual", review.stop_key(view, 0): "automatic",
                                    review.stop_key(view, 1): "manual"}
    assert result.selection is view.selection and result.sequences is view.sequences
    assert result.stops is view.stops


def test_opposite_directions_and_variants_keep_distinct_corrections():
    outbound, inbound, sibling = route(), route(bound="I"), route(variant="express")
    document = review.ReviewDocument("book", (
        review.RouteReview(outbound.selection, {"full_fare": "10"}),
        review.RouteReview(inbound.selection, {"full_fare": "20"})))
    results = review.apply_reviews((outbound, inbound, sibling), document, "book", None, None)
    assert [v.fare_review.full_fare for v in results[:2]] == ["10", "20"]
    assert results[2] is sibling


def test_repeated_stop_ids_have_distinct_occurrence_corrections():
    view = route(("a", "b", "a", "z"))
    assert review.stop_key(view, 0) == 'stop:[0,1,"a"]'
    assert review.stop_key(view, 2) == 'stop:[2,3,"a"]'
    record = review.RouteReview(view.selection,
        {review.stop_key(view, 0): "8", review.stop_key(view, 2): "3"})
    effective = apply(view, record).fare_review
    assert effective.boarding_fares[("a", 1)] == "8"
    assert effective.boarding_fares[("a", 3)] == "3"


def test_explicit_unknown_remains_present_and_suppresses_the_automatic_value():
    view = route()
    record = review.RouteReview(view.selection,
        {"full_fare": None, review.stop_key(view, 1): None})
    effective = apply(view, record, feed(source())).fare_review
    assert effective.applied and effective.full_fare is None
    assert ("b", 2) in effective.boarding_fares and effective.boarding_fares[("b", 2)] is None
    assert effective.provenance[review.stop_key(view, 1)] == "manual"


def test_notes_only_and_stale_records_do_not_apply_or_refresh_boundaries():
    view = replace(route(), section_boundaries=(SectionBoundary("SECT1", 998, 2, "$5.5", "31M"),))
    for record, saved in ((review.RouteReview(view.selection, note="Cancelled"), "book"),
            (review.RouteReview(view.selection, {"full_fare": "1"}), "old book")):
        result = apply(view, record, feed(source()), saved=saved)
        assert not result.fare_review.applied
        assert result.fare_review.stale == (saved != "book")
        assert result.section_boundaries is view.section_boundaries
        assert result.fare_review.review is record


def test_explicit_source_changes_fares_and_effective_bound_without_renaming_selection():
    view = route(bound="town")
    selected = source(route_id="31P", bound="I", fares=("16.9", "7.4"))
    record = review.RouteReview(view.selection, source_key=review.entry_key(selected))
    effective_view = apply(view, record, feed(source(), selected))
    effective = effective_view.fare_review
    assert effective_view.selection == view.selection
    assert effective.full_fare == "16.9" and effective.bound == "I"
    assert effective.source_key == review.entry_key(selected)
    assert effective.boarding_fares == {("a", 1): "16.9", ("b", 2): "7.4"}
    assert effective.provenance[review.stop_key(view, 1)] == "source"


def test_explicit_source_authorizes_full_fare_when_stops_cannot_be_matched():
    view = route()
    selected = source(("unrelated", "other", "terminal"), ("19.9", "6.1"), route_id="31P")
    data = RouteFareList((selected,), "fixture", {
        sid: StopRecord(sid, name_en="Unrelated name " + sid) for sid in selected.stop_ids})
    effective = apply(view, review.RouteReview(view.selection,
        source_key=review.entry_key(selected)), data).fare_review
    assert effective.applied and effective.full_fare == "19.9"
    assert effective.boarding_fares == {}


def test_selected_source_partial_alignment_uses_order_to_disambiguate_repeated_names():
    view = replace(route(("a", "b", "c", "d", "e")), stops=(
        StopRecord("a", name_en="ALPHA"), StopRecord("b", name_en="LOOP STOP"),
        StopRecord("c", name_en="MIDDLE"), StopRecord("d", name_en="LOOP STOP"),
        StopRecord("e", name_en="UNRELATED")))
    selected = source(("v", "w", "x", "y", "z"), ("20", "12", "8", "0"))
    data = replace(feed(selected), stop_metadata={sid: StopRecord(sid, name_en=name)
        for sid, name in zip(selected.stop_ids, ("ALPHA", "LOOP STOP", "MIDDLE", "LOOP STOP", "OMEGA"))})
    effective = apply(view, review.RouteReview(view.selection,
        source_key=review.entry_key(selected)), data).fare_review
    assert effective.occurrence_fares == {
        review.stop_key(view, 0): "20", review.stop_key(view, 1): "12",
        review.stop_key(view, 2): "8", review.stop_key(view, 3): "0"}


def test_selected_source_partial_alignment_uses_human_anchors_without_guessing_ties():
    view = replace(route(("a", "b", "c")), stops=(
        StopRecord("a", name_en="UNRELATED"), StopRecord("b", name_en="LOOP STOP"),
        StopRecord("c", name_en="UNKNOWN")))
    selected = source(("w", "x", "y", "z"), ("20", "12", "5"))
    data = replace(feed(selected), stop_metadata={sid: StopRecord(sid, name_en=name)
        for sid, name in zip(selected.stop_ids, ("LOOP STOP", "MIDDLE", "LOOP STOP", "OMEGA"))})
    record = review.RouteReview(view.selection, source_key=review.entry_key(selected))
    assert apply(view, record, data).fare_review.occurrence_fares == {}
    anchored = replace(record, stop_indices={review.stop_key(view, 0): 1})
    effective = apply(view, anchored, data).fare_review
    assert effective.occurrence_fares == {review.stop_key(view, 0): "12", review.stop_key(view, 1): "5"}


def test_selected_source_partial_alignment_does_not_reuse_one_source_for_duplicate_targets():
    view = replace(route(("a", "b", "c")), stops=(
        StopRecord("a", name_en="LOOP STOP"), StopRecord("b", name_en="LOOP STOP"),
        StopRecord("c", name_en="UNRELATED")))
    selected = source(("w", "x", "y"), ("20", "12"))
    data = replace(feed(selected), stop_metadata={sid: StopRecord(sid, name_en=name)
        for sid, name in zip(selected.stop_ids, ("LOOP STOP", "MIDDLE", "OMEGA"))})
    effective = apply(view, review.RouteReview(view.selection,
        source_key=review.entry_key(selected)), data).fare_review
    assert effective.occurrence_fares == {}


def test_selected_source_partial_alignment_keeps_supported_order_when_loop_endpoint_is_missing():
    view = replace(route(), stops=(StopRecord("a", name_en="ALPHA"),
        StopRecord("b", name_en="BETA"), StopRecord("z", name_en="ALPHA")))
    selected = source(("x", "y", "q"), ("20", "12"))
    data = replace(feed(selected), stop_metadata={sid: StopRecord(sid, name_en=name)
        for sid, name in zip(selected.stop_ids, ("ALPHA", "BETA", "OMEGA"))})
    record = review.RouteReview(view.selection, source_key=review.entry_key(selected))
    assert apply(view, record, data).fare_review.occurrence_fares == {
        review.stop_key(view, 0): "20", review.stop_key(view, 1): "12"}


def test_selected_source_partial_alignment_does_not_choose_between_equal_crossing_matches():
    view = replace(route(), stops=(StopRecord("a", name_en="ALPHA"),
        StopRecord("b", name_en="BETA"), StopRecord("z", name_en="UNRELATED")))
    selected = source(("x", "y", "q"), ("20", "12"))
    data = replace(feed(selected), stop_metadata={sid: StopRecord(sid, name_en=name)
        for sid, name in zip(selected.stop_ids, ("BETA", "ALPHA", "OMEGA"))})
    record = review.RouteReview(view.selection, source_key=review.entry_key(selected))
    assert apply(view, record, data).fare_review.occurrence_fares == {}
    anchored = replace(record, stop_indices={review.stop_key(view, 1): 0})
    assert apply(view, anchored, data).fare_review.occurrence_fares == {review.stop_key(view, 1): "20"}


@pytest.mark.parametrize("stop_id, expected", [("workbook", "12"), ("x", "20")])
def test_selected_source_partial_alignment_preserves_equivalent_platform_ownership(stop_id, expected):
    view = replace(route((stop_id, "unknown")), stops=(
        StopRecord(stop_id, name_en="LOOP STOP"), StopRecord("unknown", name_en="UNRELATED")))
    selected = source(("x", "y", "z"), ("20", "12"))
    data = replace(feed(selected), stop_metadata={sid: StopRecord(sid, name_en=name)
        for sid, name in zip(selected.stop_ids, ("LOOP STOP", "LOOP STOP", "OMEGA"))})
    record = review.RouteReview(view.selection, source_key=review.entry_key(selected))
    effective = apply(view, record, data).fare_review
    assert effective.occurrence_fares == {review.stop_key(view, 0): expected}
    unknown = replace(record, fares={review.stop_key(view, 0): None})
    assert apply(view, unknown, data).fare_review.occurrence_fares == {review.stop_key(view, 0): None}


def test_explicit_complete_indices_resolve_identity_even_without_fuzzy_support():
    view = route()
    selected = source(("x", "y", "p", "q"), ("22", "12", "5"), route_id="31P")
    record = review.RouteReview(view.selection, source_key=review.entry_key(selected),
        stop_indices={review.stop_key(view, 0): 0, review.stop_key(view, 1): 2,
                      review.stop_key(view, 2): 3})
    effective = apply(view, record, feed(selected)).fare_review
    assert effective.full_fare == "22"
    assert effective.boarding_fares == {("a", 1): "22", ("b", 2): "5"}
    assert effective.omitted_terminal_keys == frozenset({("z", 3)})


def test_partial_mapping_overrides_fuzzy_choices_without_requiring_every_stop():
    view = route()
    selected = source(("x", "y", "p", "q"), ("22", "12", "5"), route_id="31P")
    record = review.RouteReview(view.selection, source_key=review.entry_key(selected),
        stop_indices={review.stop_key(view, 1): 2})
    effective = apply(view, record, feed(selected)).fare_review
    assert effective.full_fare == "22"
    assert effective.boarding_fares[("b", 2)] == "5"


def test_supplied_index_overrides_an_existing_automatic_stop_choice():
    view = route()
    selected = source(("a", "b", "p", "z"), ("22", "12", "5"))
    record = review.RouteReview(view.selection, source_key=review.entry_key(selected),
        stop_indices={review.stop_key(view, 1): 2})
    effective = apply(view, record, feed(selected)).fare_review
    assert effective.boarding_fares[("b", 2)] == "5"


@pytest.mark.parametrize("indices", [(0, 7), (2, 1), (1, 1), (False, 2)])
def test_invalid_or_inverted_explicit_source_indices_are_rejected(indices):
    view = route()
    selected = source()
    record = review.RouteReview(view.selection, source_key=review.entry_key(selected),
        stop_indices={review.stop_key(view, 0): indices[0], review.stop_key(view, 1): indices[1]})
    with pytest.raises(review.ReviewError):
        apply(view, record, feed(selected))


def test_changed_source_prices_or_order_marks_review_stale_without_applying_manual_values():
    view = route()
    original = source()
    record = review.RouteReview(view.selection, {"full_fare": "1"}, review.entry_key(original))
    for changed in (replace(original, fares=("99", "5.5")),
                    replace(original, stop_ids=("b", "a", "z"))):
        effective = apply(view, record, feed(changed)).fare_review
        assert effective.stale and not effective.applied and effective.warnings
        assert effective.review is record


def test_missing_terminal_stays_absent_unless_human_supplies_it():
    view = route()
    selected = source()
    record = review.RouteReview(view.selection, source_key=review.entry_key(selected))
    government = FareDataset((RouteFareRecord("31M", full_fare="20", route_seq=1,
        section_fares=(FareRecord("31M", 1, 1, 3, 3, "0"),)),))
    effective = apply(view, record, feed(selected), government).fare_review
    assert ("z", 3) not in effective.boarding_fares
    assert effective.omitted_terminal_keys == frozenset({("z", 3)})
    explicit = replace(record, fares={review.stop_key(view, 2): "0"})
    effective = apply(view, explicit, feed(selected), government).fare_review
    assert effective.boarding_fares[("z", 3)] == "0"
    assert not effective.omitted_terminal_keys


def test_manual_fares_need_no_feed_and_government_automatic_values_are_retained():
    view = route()
    government = FareDataset((RouteFareRecord("31M", full_fare="15.2", route_seq=1,
        section_fares=(FareRecord("31M", 1, 1, 2, 3, "5.2"),)),))
    record = review.RouteReview(view.selection, {"full_fare": "14.1"})
    effective = apply(view, record, government=government).fare_review
    assert effective.full_fare == "14.1" and effective.automatic_full_fare == "15.2"
    assert effective.boarding_fares[("b", 2)] == "5.2"


def test_repeated_section_markers_refresh_their_following_ordinary_stop():
    view = route(("a", "b", "c", "z"))
    sections = tuple(SequenceRecord("31M", "O", "normal", 998, "SECT", record_kind="section")
                     for _ in range(2))
    # RouteView uses sorted display order; next_stop_seq retains source-order association.
    view = replace(view, sequences=(*view.sequences, *sections), section_boundaries=(
        SectionBoundary("SECT", 998, 2, "N/A", "31M"),
        SectionBoundary("SECT", 998, 3, "N/A", "31M")))
    result = apply(view, review.RouteReview(view.selection,
        {review.stop_key(view, 1): "0", review.stop_key(view, 2): None}))
    assert [boundary.fare_amount for boundary in result.section_boundaries] == ["$0", "N/A"]
    assert result.sequences is view.sequences


def test_repeated_actual_pair_has_independent_canonical_fares_and_snapshots():
    view = route(("a", "a", "z"))
    view = replace(view, sequences=(view.sequences[0], replace(view.sequences[1], sequence=1), view.sequences[2]))
    first, second = review.stop_key(view, 0), review.stop_key(view, 1)
    selected = source(("a", "a", "z"), ("10", "5"))
    record = review.RouteReview(view.selection, {first: "8", second: "3"},
        review.entry_key(selected), {first: 0, second: 1, review.stop_key(view, 2): 2})
    result = apply(view, record, feed(selected))
    effective = result.fare_review
    assert effective.occurrence_fares == {first: "8", second: "3"}
    assert ("a", 1) not in effective.boarding_fares
    assert effective.source_occurrence_fares == {first: "10", second: "5"}
    assert effective.automatic_occurrence_fares == {first: "10", second: "5"}
    stale = apply(result, record, feed(selected), saved="old")
    assert review.review_manifest(stale)["automatic"]["boarding_fares"] == {first: "10", second: "5"}
    assert review.review_manifest(result)["effective"]["boarding_fares"] == {first: "8", second: "3"}
    assert apply(view, review.RouteReview(view.selection, {"full_fare": "9"})).fare_review.full_fare == "9"


@pytest.mark.parametrize("mode", ["removed", "notes", "stale", "changed"])
def test_reapplying_reviewed_output_starts_from_pristine_boundaries(mode):
    raw = replace(route(), section_boundaries=(SectionBoundary("SECT", 998, 2, "$5.5", "31M"),))
    edited = apply(raw, review.RouteReview(raw.selection,
        {"full_fare": "1", review.stop_key(raw, 1): "2"}), feed(source()))
    records = () if mode == "removed" else (review.RouteReview(raw.selection,
        {"full_fare": "3"} if mode in ("stale", "changed") else {}, note="context"),)
    result = review.apply_reviews((edited,), review.ReviewDocument("old" if mode == "stale" else "book", records),
                                  "book", None, feed(source()))[0]
    assert result.section_boundaries[0].fare_amount == "$5.5"
    assert result.fare_review is None if mode == "removed" else result.fare_review.original_view is raw
    if mode == "changed":
        assert result.fare_review.full_fare == "3"
        assert result.fare_review.occurrence_fares[review.stop_key(raw, 1)] == "5.5"


def test_replace_review_rebinds_only_edited_record_and_roundtrips_hashes(tmp_path):
    outbound, inbound, sibling = route(), route(bound="I"), route(variant="express")
    old = review.ReviewDocument("old", (
        review.RouteReview(outbound.selection, {"full_fare": "1"}),
        review.RouteReview(inbound.selection, {"full_fare": "2"}),
        review.RouteReview(sibling.selection, {"full_fare": "3"}, workbook_sha256="")))
    current = review.replace_review(old, review.RouteReview(outbound.selection, {"full_fare": "4"}), "book")
    path = tmp_path / "review.json"
    review.save_reviews(path, current)
    loaded = review.load_reviews(path)
    assert [record.workbook_sha256 for record in loaded.routes] == ["book", "old", ""]
    results = review.apply_reviews((outbound, inbound, sibling), loaded, "book", None, None)
    assert [v.fare_review.applied for v in results] == [True, False, False]
    assert [v.fare_review.workbook_sha256 for v in results] == ["book", "old", ""]


@pytest.mark.parametrize("amount", ["1e309", "1e-400", "2.34567890123456789"])
def test_float_native_hof_unrepresentable_amounts_are_rejected(tmp_path, amount):
    with pytest.raises(review.ReviewError):
        review.save_reviews(tmp_path / "review.json", review.ReviewDocument("book", (
            review.RouteReview(route().selection, {"full_fare": amount}),)))


def test_boundary_uses_exact_following_ordinary_ordinal_when_sequences_repeat():
    from app.kmb_hof.models import Dataset
    from app.kmb_hof.route_data import RouteDataService
    raw = route(("a", "a", "z"))
    sequences = (raw.sequences[0], SequenceRecord("31M", "O", "normal", 998, "SECT"),
                 replace(raw.sequences[1], sequence=1), raw.sequences[2])
    view = RouteDataService(Dataset(raw.stops, ("31M",), sequences)).select(raw.selection)
    assert view.section_boundaries[0].next_stop_index == 1
    result = apply(view, review.RouteReview(view.selection,
        {review.stop_key(view, 0): "8", review.stop_key(view, 1): "3"}))
    assert result.section_boundaries[0].fare_amount == "$3"


def test_wrong_stop_target_is_rejected_even_when_original_fare_was_missing():
    view = route()
    record = review.RouteReview(view.selection, {'stop:[1,2,"not-b"]': "3"})
    with pytest.raises(review.ReviewError):
        apply(view, record)


def test_manifest_records_automatic_effective_source_and_manual_context():
    view = route()
    record = review.RouteReview(view.selection, {"full_fare": None, review.stop_key(view, 1): "0"},
        note="Historic service", reference="Archive", valid_from="2020", valid_to="2021")
    manifest = review.review_manifest(apply(view, record, feed(source())))
    assert manifest["workbook_sha256"] == "book"
    assert manifest["automatic"]["full_fare"] == "12.30"
    assert manifest["effective"]["full_fare"] is None
    assert manifest["effective"]["boarding_fares"][review.stop_key(view, 1)] == "0"
    assert manifest["provenance"]["full_fare"] == "manual"
    assert manifest["review"]["note"] == "Historic service"
    assert manifest["review"]["reference"] == "Archive"
    assert manifest["review"]["valid_from"] == "2020"
    assert manifest["review"]["valid_to"] == "2021"
    assert manifest["applied"] and not manifest["stale"]
    json.dumps(manifest, allow_nan=False)


def test_atomic_save_failure_keeps_original_and_cleans_temporary_file(tmp_path, monkeypatch):
    view = route()
    path = tmp_path / "review.json"
    review.save_reviews(path, review.ReviewDocument("book"))
    before = path.read_bytes()
    def fail_replace(src, dst):
        raise OSError("disk full")
    monkeypatch.setattr(review.os, "replace", fail_replace)
    with pytest.raises(review.ReviewError):
        review.save_reviews(path, review.ReviewDocument("book", (
            review.RouteReview(view.selection, {"full_fare": "1"}),)))
    assert path.read_bytes() == before
    assert list(tmp_path.iterdir()) == [path]


@pytest.mark.parametrize("field,value", [("fares", []), ("stop_indices", []),
    ("source_key", 1), ("note", 3), ("reference", None), ("valid_from", False),
    ("valid_to", {}), ("workbook_sha256", 3), ("selection", {"route": "31M", "bound": "O", "route_type": "normal", "typo": 1}),
    ("unused", "not allowed")])
def test_all_json_fields_are_validated_including_unused_routes(tmp_path, field, value):
    payload = {"version": 1, "workbook_sha256": "book", "routes": [{
        "selection": {"route": "unused", "bound": "O", "route_type": "normal"}, field: value}]}
    path = tmp_path / "review.json"
    path.write_text(json.dumps(payload))
    with pytest.raises(review.ReviewError):
        review.load_reviews(path)


def test_inverted_mapping_in_an_unused_record_is_rejected_during_load(tmp_path):
    view = route()
    record = review.RouteReview(view.selection, source_key=review.entry_key(source()),
        stop_indices={review.stop_key(view, 0): 2, review.stop_key(view, 2): 0})
    path = tmp_path / "review.json"
    payload = {"version": 1, "workbook_sha256": "book", "routes": [{
        "selection": {"route": "unused", "bound": "O", "route_type": "normal"},
        "source_key": record.source_key, "stop_indices": dict(record.stop_indices)}]}
    path.write_text(json.dumps(payload))
    with pytest.raises(review.ReviewError):
        review.load_reviews(path)


def test_source_snapshot_keeps_raw_source_fares_before_manual_override():
    view = route()
    selected = source(fares=("16.9", "7.4"))
    record = review.RouteReview(view.selection, {"full_fare": "1", review.stop_key(view, 1): "0"},
        review.entry_key(selected), note="Source then manual")
    effective_view = apply(view, record, feed(selected))
    manifest = review.review_manifest(effective_view)
    assert manifest["source"]["full_fare"] == "16.9"
    assert manifest["source"]["boarding_fares"][review.stop_key(view, 1)] == "7.4"
    assert manifest["effective"]["full_fare"] == "1"
    assert manifest["effective"]["boarding_fares"][review.stop_key(view, 1)] == "0"


def test_workbook_change_retains_unmatched_old_target_without_reattaching_it():
    view = route()
    record = review.RouteReview(view.selection, {'stop:[1,20,"old-b"]': "3"})
    effective = apply(view, record, saved="old").fare_review
    assert effective.stale and not effective.applied
    assert effective.review.fares == {'stop:[1,20,"old-b"]': "3"}
    assert ("b", 2) not in effective.boarding_fares


def test_source_snapshot_is_available_for_automatic_source_under_manual_full_fare():
    view = route()
    government = FareDataset((RouteFareRecord("31M", full_fare="15.2", route_seq=1),))
    result = apply(view, review.RouteReview(view.selection, {"full_fare": "1"}),
                   feed(source()), government)
    manifest = review.review_manifest(result)
    assert manifest["automatic"]["full_fare"] == "15.2"
    assert manifest["source"]["full_fare"] == "12.30"
    assert manifest["source"]["boarding_fares"] == {
        review.stop_key(view, 0): "12.30", review.stop_key(view, 1): "5.5"}


def test_restore_automatic_removes_only_the_target_override(tmp_path):
    view = route()
    record = review.RouteReview(view.selection, {"full_fare": "1", review.stop_key(view, 1): "0"})
    path = tmp_path / "review.json"
    review.save_reviews(path, review.ReviewDocument("book", (record,)))
    restored = replace(review.load_reviews(path).routes[0], fares={review.stop_key(view, 1): "0"})
    effective = apply(view, restored, feed(source())).fare_review
    assert effective.full_fare == "12.30"
    assert effective.provenance["full_fare"] == "automatic"
    assert effective.boarding_fares[("b", 2)] == "0"


@pytest.mark.parametrize("index", [-1, 3, True, "0"])
def test_nonexistent_or_noninteger_ordinary_indices_are_rejected(index):
    with pytest.raises(review.ReviewError):
        review.stop_key(route(), index)


def test_exact_explicit_indices_win_even_with_ambiguous_fuzzy_endpoints():
    view = route(("workbook-start", "workbook-end"))
    view = replace(view, stops=(StopRecord("workbook-start", name_en="LOOP"),
                                StopRecord("workbook-end", name_en="LOOP")))
    selected = source(("a", "b", "c"), ("20", "10"))
    data = RouteFareList((selected,), "fixture", {
        sid: StopRecord(sid, name_en="LOOP") for sid in selected.stop_ids})
    record = review.RouteReview(view.selection, source_key=review.entry_key(selected),
        stop_indices={review.stop_key(view, 0): 1, review.stop_key(view, 1): 2})
    effective = apply(view, record, data).fare_review
    assert effective.boarding_fares == {("workbook-start", 1): "10"}
    assert effective.omitted_terminal_keys == frozenset({("workbook-end", 2)})
