"""Real reviewed-fare consumers: HOF, SQLite, boundaries and manifests agree."""
from dataclasses import replace
import json
import sqlite3

import pytest

from HOF import HOF_Hanover
from app.kmb_hof.generation import run_generation, run_generation_multi, _write_manifest_multi
from app.kmb_hof.hof_builder import build_hof_from_route
from app.kmb_hof.human_review import (
    ReviewDocument, RouteReview, apply_reviews, entry_key, stop_key,
)
from app.kmb_hof.models import (
    FareDataset, FareRecord, GenerationOptions, RouteFareList, RouteFareListEntry,
    RouteFareRecord, RouteSelection, RouteView, SectionBoundary, SequenceRecord, StopRecord,
)


def view(bound="O", duplicate=False):
    selection = RouteSelection("31M", bound, "normal")
    ids = ("a", "a", "z") if duplicate else ("a", "b", "z")
    ordinary = tuple(SequenceRecord("31M", bound, "normal", 1 if duplicate and i < 2 else i + 1, sid)
                     for i, sid in enumerate(ids))
    marker = SequenceRecord("31M", bound, "normal", 998, "SECT1", record_kind="section")
    return RouteView(selection, tuple(StopRecord(sid, name_en=sid.upper()) for sid in dict.fromkeys(ids)),
        (ordinary[0], marker, *ordinary[1:]),
        section_boundaries=(SectionBoundary("SECT1", 998, ordinary[1].sequence, "$5", "31M", 1),))


def government():
    return FareDataset(tuple(RouteFareRecord("31M", full_fare=full, route_seq=direction,
        section_fares=(FareRecord("31M", direction, 1, 1, 3, full),
                       FareRecord("31M", direction, 1, 2, 3, "5")))
        for direction, full in ((1, "10"), (2, "12"))), source_url="government")


def supplemental():
    return RouteFareList((RouteFareListEntry("31P", "I", "X", "Z", "kmb",
                                            ("x", "y", "z"), ("16", "7")),), "supplemental")


def options(path, document=None, legacy=None, families=frozenset({"hof"})):
    return GenerationOptions("Hanover", families, path / "audio", path / "assets", path,
                             legacy or {}, document)


def output(report):
    items = [item for item in report.items if item.family == "hof" and item.output_paths]
    assert items, report.items
    paths = [path for item in items for path in item.output_paths]
    database = next(path for path in paths if path.suffix == ".db")
    with sqlite3.connect(database) as connection:
        prices = connection.execute("SELECT Outbound_price, Inbound_price FROM ddu").fetchall()
    loaded = []
    for path in paths:
        hof = HOF_Hanover()
        if path.suffix == ".db":
            hof.load_from_db(str(path))
        else:
            hof.load_from_hof(str(path))
        loaded.append(hof)
    return prices, loaded, json.loads(report.manifest_path.read_text())


@pytest.mark.parametrize("single", [True, False])
def test_generation_uses_reviewed_full_section_zero_and_provenance(tmp_path, single):
    raw = view()
    record = RouteReview(raw.selection, {"full_fare": "9", stop_key(raw, 1): "0"}, note="Archive")
    doc = ReviewDocument("book", (record,))
    run = run_generation if single else run_generation_multi
    report = run(raw if single else (raw,), government(), options(tmp_path, doc), {"sha256": "book"})
    prices, hofs, manifest = output(report)
    assert prices == [(9.0, -1.0)]
    for hof in hofs:
        assert hof.ddu[0].Outbound_price == 9
        assert any(stop._raw_Outbound_sectionfare == 0 for stop in hof.stopreporter)
    row = manifest if single else manifest["routes"][0]
    assert row["full_fare"] == "9"
    assert row["resolved_section_fares"][0]["price"] == "0"
    assert row["resolved_section_fares"][0]["stop_key"] == 'stop:[1,2,"b"]'
    assert row["human_review"]["review"]["note"] == "Archive"
    assert row["human_review"]["automatic"]["full_fare"] == "10"
    assert row["human_review"]["effective"]["boarding_fares"]['stop:[1,2,"b"]'] == "0"
    assert len(manifest["output_items"]) == 1
    preview = apply_reviews((raw,), doc, "book", government(), None)[0]
    assert preview.section_boundaries[0].fare_amount == "$0"


def test_paired_direction_overrides_are_independent_and_legacy_cannot_fill_unknown(tmp_path):
    outbound, inbound = view(), view("I")
    doc = ReviewDocument("book", (RouteReview(outbound.selection, {"full_fare": "0"}),
                                    RouteReview(inbound.selection, {"full_fare": None})))
    report = run_generation_multi((inbound, outbound), government(), options(tmp_path, doc,
        {"full_fare@31M_normal_I_O": "99"}), {"sha256": "book"})
    prices, hofs, manifest = output(report)
    assert prices == [(0.0, -1.0)]
    for hof in hofs:
        assert (hof.ddu[0].Outbound_price, hof.ddu[0].Inbound_price) == (0, -1)
    assert {row["bound"]: row["full_fare"] for row in manifest["routes"]} == {"O": "0", "I": ""}
    assert any("full_fare" in warning for item in report.items for warning in item.warnings)


@pytest.mark.parametrize("single", [True, False])
def test_explicit_unknown_section_is_unresolved_and_never_falls_back(tmp_path, single):
    raw = view()
    doc = ReviewDocument("book", (RouteReview(raw.selection, {stop_key(raw, 1): None}),))
    run = run_generation if single else run_generation_multi
    report = run(raw if single else (raw,), government(), options(tmp_path, doc), {"sha256": "book"})
    _, hofs, manifest = output(report)
    for hof in hofs:
        assert not any(stop._raw_Outbound_sectionfare == 5 for stop in hof.stopreporter)
    row = manifest if single else manifest["routes"][0]
    assert not row["resolved_section_fares"]
    assert row["unresolved_section_fares"][0]["stop_key"] == 'stop:[1,2,"b"]'
    assert any("section_fare" in warning for item in report.items for warning in item.warnings)
    assert next(item for item in report.items if item.family == "hof").status == "partial"


def test_duplicate_original_pairs_remain_independently_editable_in_real_outputs(tmp_path):
    raw = view(duplicate=True)
    doc = ReviewDocument("book", (RouteReview(raw.selection, {"full_fare": "10",
        stop_key(raw, 0): "8", stop_key(raw, 1): "3"}),))
    report = run_generation(raw, government(), options(tmp_path, doc), {"sha256": "book"})
    _, hofs, manifest = output(report)
    for hof in hofs:
        amounts = [stop._raw_Outbound_sectionfare for stop in hof.stopreporter]
        assert 8 in amounts and 3 in amounts
        info = hof.infosystem[0].busstop_list1_class
        assert len(info.bustops_withid) == len(set(info.bustops_withid))
    assert manifest["human_review"]["effective"]["boarding_fares"] == {
        'stop:[0,1,"a"]': "8", 'stop:[1,1,"a"]': "3"}
    assert manifest["resolved_section_fares"][0]["price"] == "3"
    assert raw.sequences[0].sequence == raw.sequences[2].sequence == 1


@pytest.mark.parametrize("single", [True, False])
def test_source_then_manual_fares_use_original_service_and_keep_source_metadata(tmp_path, single):
    raw = view()
    data = supplemental()
    record = RouteReview(raw.selection, {stop_key(raw, 1): "4.85"}, entry_key(data.entries[0]),
                         {stop_key(raw, i): i for i in range(3)})
    run = run_generation if single else run_generation_multi
    report = run(raw if single else (raw,), government(), options(tmp_path,
        ReviewDocument("book", (record,))), {"sha256": "book"}, data)
    prices, hofs, manifest = output(report)
    assert prices == [(16.0, -1.0)]
    for hof in hofs:
        assert hof.ddu[0].RTNO == "31M"
        assert any(stop._raw_Outbound_sectionfare == 4.85 for stop in hof.stopreporter)
    row = manifest if single else manifest["routes"][0]
    assert row["route"] == "31M" and row["bound"] == "O"
    assert row["human_review"]["source"]["boarding_fares"]['stop:[1,2,"b"]'] == "7"
    assert row["resolved_section_fares"][0]["price"] == "4.85"
    assert manifest["route_fare_source_url"] == "supplemental"
    assert len(manifest["output_items"]) == 1


@pytest.mark.parametrize("single", [True, False])
@pytest.mark.parametrize("document_kind", ["none", "empty", "notes", "stale"])
def test_generation_reapplies_or_preserves_low_level_reviews_as_requested(tmp_path, single, document_kind):
    raw = view()
    edited = apply_reviews((raw,), ReviewDocument("book", (RouteReview(raw.selection,
        {"full_fare": "9", stop_key(raw, 1): "0"}),)), "book", government(), None)[0]
    documents = {"none": None, "empty": ReviewDocument("book"),
        "notes": ReviewDocument("book", (RouteReview(raw.selection, note="Cancelled"),)),
        "stale": ReviewDocument("old", (RouteReview(raw.selection, {"full_fare": "1"}),))}
    run = run_generation if single else run_generation_multi
    report = run(edited if single else (edited,), government(), options(tmp_path, documents[document_kind]),
                 {"sha256": "book"})
    prices, _, manifest = output(report)
    assert prices == [(9.0 if document_kind == "none" else 10.0, -1.0)]
    row = manifest if single else manifest["routes"][0]
    if document_kind == "stale":
        assert row["human_review"]["stale"]
        assert any("Workbook identity" in warning for warning in manifest["warnings"])
    if document_kind == "notes":
        assert not row["human_review"]["applied"]


def test_empty_multi_manifest_preserves_feed_metadata_without_stray_item(tmp_path):
    path = tmp_path / "manifest.json"
    _write_manifest_multi(path, "run", (view(),), government(), options(tmp_path), {}, (), supplemental())
    manifest = json.loads(path.read_text())
    assert manifest["route_fare_source_url"] == "supplemental"
    assert manifest["output_items"] == []


@pytest.mark.parametrize("single", [True, False])
@pytest.mark.parametrize("terminal_override", ["omitted", None, "0"])
def test_source_terminal_omission_is_distinct_from_explicit_unknown(tmp_path, single, terminal_override):
    raw = view()
    raw = replace(raw, section_boundaries=(*raw.section_boundaries,
        SectionBoundary("SECT2", 998, 3, "$0", "31M", 2)))
    data = supplemental()
    fares = {} if terminal_override == "omitted" else {stop_key(raw, 2): terminal_override}
    record = RouteReview(raw.selection, fares, entry_key(data.entries[0]),
        {stop_key(raw, i): i for i in range(3)})
    run = run_generation if single else run_generation_multi
    report = run(raw if single else (raw,), government(), options(tmp_path,
        ReviewDocument("book", (record,))), {"sha256": "book"}, data)
    _, hofs, manifest = output(report)
    row = manifest if single else manifest["routes"][0]
    assert [fare["price"] for fare in row["resolved_section_fares"]] == (["7", "0"] if terminal_override == "0" else ["7"])
    assert bool(row["unresolved_section_fares"]) == (terminal_override is None)
    assert bool(row["human_review"]["omitted_terminal_keys"]) == (terminal_override == "omitted")
    for hof in hofs:
        assert any(stop._raw_Outbound_sectionfare == 0 for stop in hof.stopreporter) == (terminal_override == "0")


def test_opposite_directions_retain_distinct_positive_full_fares(tmp_path):
    outbound, inbound = view(), view("I")
    doc = ReviewDocument("book", (RouteReview(outbound.selection, {"full_fare": "9"}),
                                    RouteReview(inbound.selection, {"full_fare": "11"})))
    report = run_generation_multi((inbound, outbound), government(), options(tmp_path, doc), {"sha256": "book"})
    prices, hofs, manifest = output(report)
    assert prices == [(9.0, 11.0)]
    assert all((hof.ddu[0].Outbound_price, hof.ddu[0].Inbound_price) == (9, 11) for hof in hofs)
    assert {row["bound"]: row["full_fare"] for row in manifest["routes"]} == {"O": "9", "I": "11"}


@pytest.mark.parametrize("single", [True, False])
def test_direct_human_fares_need_no_available_source(tmp_path, single):
    raw = view()
    doc = ReviewDocument("book", (RouteReview(raw.selection,
        {"full_fare": "4.85", stop_key(raw, 1): "0"}, note="Historic service"),))
    run = run_generation if single else run_generation_multi
    report = run(raw if single else (raw,), FareDataset(), options(tmp_path, doc), {"sha256": "book"})
    prices, hofs, manifest = output(report)
    assert prices == [(4.85, -1.0)]
    assert all(hof.ddu[0].Outbound_price == 4.85 for hof in hofs)
    row = manifest if single else manifest["routes"][0]
    assert row["human_review"]["automatic"]["full_fare"] is None
    assert row["human_review"]["provenance"]["full_fare"] == "manual"
    assert row["resolved_section_fares"][0]["price"] == "0"


def test_unmapped_source_boarding_price_never_uses_original_government_fare(tmp_path):
    raw = view()
    data = supplemental()
    doc = ReviewDocument("book", (RouteReview(raw.selection, source_key=entry_key(data.entries[0])),))
    report = run_generation(raw, government(), options(tmp_path, doc), {"sha256": "book"}, data)
    prices, hofs, manifest = output(report)
    assert prices == [(16.0, -1.0)]
    assert all(not any(stop._raw_Outbound_sectionfare == 5 for stop in hof.stopreporter) for hof in hofs)
    assert not manifest["resolved_section_fares"]
    assert manifest["unresolved_section_fares"][0]["stop_key"] == 'stop:[1,2,"b"]'


def test_notes_about_missing_service_leave_fare_unresolved(tmp_path):
    raw = view()
    doc = ReviewDocument("book", (RouteReview(raw.selection, note="Historical, cancelled"),))
    report = run_generation(raw, FareDataset(), options(tmp_path, doc), {"sha256": "book"})
    prices, _, manifest = output(report)
    assert prices == [(-1.0, -1.0)]
    assert not manifest["human_review"]["applied"]
    assert manifest["full_fare"] == ""
    assert manifest["unresolved_section_fares"]
    assert any("full_fare" in warning for item in report.items for warning in item.warnings)


@pytest.mark.parametrize("single", [True, False])
@pytest.mark.parametrize("case", ["manual", "source_changed_outbound", "source_only_inbound"])
def test_named_inbound_keeps_original_resolved_output_slot(tmp_path, single, case):
    raw = view("RETURN TERMINUS")
    automatic = RouteFareListEntry("31M", "I", "A", "Z", "kmb", ("a", "b", "z"), ("10", "5"))
    chosen = RouteFareListEntry("31P", "O" if case == "source_changed_outbound" else "I",
                               "A", "Z", "kmb", ("a", "b", "z"), ("20", "7"))
    entries = (chosen,) if case == "source_only_inbound" else (automatic, chosen)
    data = RouteFareList(entries, "named-bound-source")
    record = RouteReview(raw.selection, {"full_fare": "4.85"},
                        source_key=entry_key(chosen) if case != "manual" else None)
    document = ReviewDocument("book", (record,))
    reviewed = apply_reviews((raw,), document, "book", None, data)[0]
    assert reviewed.selection is raw.selection
    assert reviewed.fare_review.automatic_bound == ("RETURN TERMINUS" if case == "source_only_inbound" else "I")
    assert reviewed.fare_review.bound == ("O" if case == "source_changed_outbound" else "I")
    effective_ddu = build_hof_from_route(reviewed, route_fare_list=data).hof.ddu[0]
    assert (effective_ddu.Outbound_price, effective_ddu.Inbound_price) == (-1, 4.85)
    assert (effective_ddu.sectiontimes_Y, effective_ddu.sectiontimes_Z) == (-1, 3)
    if case == "manual":
        original = build_hof_from_route(raw, route_fare_list=data).hof.ddu[0]
        assert (original.Outbound_price, original.Inbound_price) == (-1, 10)
        assert (original.sectiontimes_Y, original.sectiontimes_Z) == (-1, 2)
    run = run_generation if single else run_generation_multi
    report = run(raw if single else (raw,), FareDataset(), options(tmp_path, document),
                 {"sha256": "book"}, data)
    prices, hofs, manifest = output(report)
    assert prices == [(-1.0, 4.85)]
    database = next(path for item in report.items for path in item.output_paths if path.suffix == ".db")
    with sqlite3.connect(database) as connection:
        assert connection.execute("SELECT sectiontimes_Y, sectiontimes_Z FROM ddu").fetchall() == [(-1, 3)]
    for hof in hofs:
        ddu = hof.ddu[0]
        assert (ddu.Outbound_price, ddu.Inbound_price) == (-1, 4.85)
        assert (ddu.sectiontimes_Y, ddu.sectiontimes_Z) == (-1, 3)
        expected_section = 5 if case == "manual" else 7
        assert any(stop._raw_Inbound_sectionfare == expected_section for stop in hof.stopreporter)
        assert any(stop._Inbound_sectionfare == ("$5.0" if case == "manual" else "$7.0")
                   for stop in hof.stopreporter)
        assert all(not stop._Outbound_sectionfare.startswith("$") for stop in hof.stopreporter)
        assert not hof.infosystem[0].busstop_list1_class.bustops_withid
        assert hof.infosystem[0].busstop_list2_class.bustops_withid
    row = manifest if single else manifest["routes"][0]
    assert row["bound"] == "RETURN TERMINUS"
    assert row["human_review"]["selection"]["bound"] == "RETURN TERMINUS"
    assert row["human_review"]["effective"]["bound"] == reviewed.fare_review.bound
    assert row["human_review"]["automatic"]["bound"] == reviewed.fare_review.automatic_bound
    assert row["full_fare"] == "4.85"


def test_legacy_review_still_fills_only_missing_without_new_review():
    raw = view()
    missing = build_hof_from_route(raw, reviewed_hof_values={"full_fare": "8"})
    populated = build_hof_from_route(raw, fare_dataset=government(), reviewed_hof_values={"full_fare": "8"})
    assert missing.hof.ddu[0].Outbound_price == 8
    assert populated.hof.ddu[0].Outbound_price == 10
