"""The real Qt fare editor persists values consumed by the real core."""
from dataclasses import replace
import json
import sys

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QComboBox, QLineEdit, QMessageBox

from app.kmb_hof import human_review as review
from app.kmb_hof.models import (FareDataset, GenerationOptions, RouteFareList, RouteFareListEntry,
    RouteSelection, RouteView, SequenceRecord, StopRecord)

APP = QApplication.instance() or QApplication(sys.argv + ["-platform", "offscreen"])


def route(bound="O"):
    return RouteView(RouteSelection("31M", bound, "normal"),
        tuple(StopRecord(s, name_en=s.upper()) for s in ("a", "b", "z")),
        tuple(SequenceRecord("31M", bound, "normal", i + 1, s)
              for i, s in enumerate(("a", "b", "z"))))


def sources():
    return RouteFareList((
        RouteFareListEntry("31M", "O", "A", "Z", "kmb", ("a", "b", "z"), ("10", "5")),
        RouteFareListEntry("31P", "I", "A", "Z", "kmb", ("a", "b", "z"), ("16", "7")),
    ), "fixture")


def editor(tmp_path, views=None, document=None, **kwargs):
    from app.gui.fare_review_dialog import FareReviewDialog
    return FareReviewDialog(tuple(views or (route(),)), document or review.ReviewDocument(),
                            "book", tmp_path, route_fare_list=kwargs.pop("data", sources()), **kwargs)


def enter(dialog, row, value):
    mode = dialog.table.cellWidget(row, 2)
    mode.setCurrentIndex(mode.findData("value"))
    dialog.table.cellWidget(row, 3).setText(value)


def test_edit_filled_save_reopen_and_effective_core_values(tmp_path):
    dialog = editor(tmp_path)
    assert dialog.table.rowCount() == 4
    assert dialog.table.item(0, 1).text() == "10"
    enter(dialog, 0, "9")
    enter(dialog, 2, "4.85")
    assert "Modified" in dialog.status_label.text()
    assert dialog.save_changes()
    document = review.load_reviews(tmp_path / "human-review.json")
    assert document.routes[0].fares == {"full_fare": "9", 'stop:[1,2,"b"]': "4.85"}
    assert dialog.reviewed_views[0].fare_review.full_fare == "9"
    assert dialog.reviewed_views[0].fare_review.occurrence_fares['stop:[1,2,"b"]'] == "4.85"
    reopened = editor(tmp_path, document=document)
    assert reopened.table.cellWidget(0, 3).text() == "9"
    assert reopened.table.item(2, 4).text() == "4.85"
    assert reopened.table.item(0, 1).text() == "10"
    assert route().fare_review is None


def test_cancel_does_not_persist_or_mutate_original_document(tmp_path):
    document = review.ReviewDocument("book", (review.RouteReview(route().selection, {"full_fare": "8"}),))
    dialog = editor(tmp_path, document=document)
    enter(dialog, 0, "3")
    dialog.reject()
    assert not (tmp_path / "human-review.json").exists()
    assert document.routes[0].fares["full_fare"] == "8"


def test_zero_unknown_restore_automatic_remain_distinct(tmp_path):
    dialog = editor(tmp_path)
    enter(dialog, 0, "0")
    dialog.table.setCurrentCell(2, 0)
    dialog.unknown_button.click()
    assert dialog.save_changes()
    saved = review.load_reviews(tmp_path / "human-review.json")
    assert saved.routes[0].fares == {"full_fare": "0", 'stop:[1,2,"b"]': None}
    reopened = editor(tmp_path, document=saved)
    assert reopened.table.item(0, 4).text() == "0"
    assert reopened.table.item(2, 4).text() == "Unknown"
    reopened.table.setCurrentCell(0, 0)
    reopened.restore_button.click()
    assert reopened.save_changes()
    assert review.load_reviews(tmp_path / "human-review.json").routes[0].fares == {'stop:[1,2,"b"]': None}
    assert reopened.table.item(0, 4).text() == "10"


@pytest.mark.parametrize("value", ["-1", "NaN", "Infinity", "bad", "", "1e1000"])
def test_invalid_value_has_field_error_and_preserves_saved_file(tmp_path, value):
    path = tmp_path / "human-review.json"
    review.save_reviews(path, review.ReviewDocument("book"))
    before = path.read_bytes()
    dialog = editor(tmp_path)
    enter(dialog, 0, value)
    assert not dialog.save_changes()
    assert dialog.error_label.text()
    assert dialog.table.cellWidget(0, 3).toolTip()
    assert path.read_bytes() == before
    assert dialog.document == review.ReviewDocument()


def test_historical_values_need_no_source_and_notes_do_not_resolve(tmp_path):
    dialog = editor(tmp_path, data=None)
    dialog.note_edit.setText("Discontinued historical service")
    assert dialog.save_changes()
    assert not dialog.reviewed_views[0].fare_review.applied
    assert dialog.table.item(0, 4).text() == "Unknown"
    enter(dialog, 0, "6")
    enter(dialog, 2, "0")
    assert dialog.save_changes()
    assert dialog.reviewed_views[0].fare_review.full_fare == "6"
    assert dialog.table.item(2, 4).text() == "0"


def test_exact_source_and_stop_choices_change_values_not_export_identity(tmp_path):
    dialog = editor(tmp_path)
    dialog.source_combo.setCurrentIndex(dialog.source_combo.findData(review.entry_key(sources().entries[1])))
    mapping = dialog.table.cellWidget(2, 6)
    mapping.setCurrentIndex(mapping.findData(1))
    assert dialog.save_changes()
    saved = review.load_reviews(tmp_path / "human-review.json").routes[0]
    assert saved.source_key == review.entry_key(sources().entries[1])
    assert saved.stop_indices == {'stop:[1,2,"b"]': 1}
    assert dialog.reviewed_views[0].selection == RouteSelection("31M", "O", "normal")
    assert dialog.table.item(0, 4).text() == "16"


def test_corrected_source_populates_matched_sections_despite_unmatched_stop(tmp_path):
    from app.kmb_hof.models import SectionBoundary
    from app.kmb_hof.generation import _fare_summary
    from app.kmb_hof.hof_builder import build_hof_from_route

    raw = replace(route(), stops=(StopRecord("a", name_en="ORIGIN"),
        StopRecord("b", name_en="SECTION STOP"), StopRecord("z", name_en="DISCONTINUED PIER")),
        section_boundaries=(SectionBoundary("SECT1", 998, 2, "N/A", "31M", 1),))
    selected = RouteFareListEntry("31P", "O", "ORIGIN", "NEW TERMINAL", "kmb",
                                 ("x", "y", "q"), ("16", "7"))
    data = RouteFareList((selected,), "fixture", {
        "x": StopRecord("x", name_en="ORIGIN"),
        "y": StopRecord("y", name_en="SECTION STOP"),
        "q": StopRecord("q", name_en="NEW TERMINAL")})
    dialog = editor(tmp_path, (raw,), data=data)
    assert dialog.table.item(2, 4).text() == "Unknown"
    dialog.source_combo.setCurrentIndex(1)
    assert dialog.table.item(2, 4).text() == "7"
    assert dialog.save_changes()
    reviewed = dialog.reviewed_views[0]
    assert reviewed.section_boundaries[0].fare_amount == "$7"
    assert _fare_summary(reviewed, FareDataset(), data)[1][0]["price"] == "7"
    hof = build_hof_from_route(reviewed, route_fare_list=data).hof
    assert any(stop._raw_Outbound_sectionfare == 7 for stop in hof.stopreporter)
    reopened = editor(tmp_path, (reviewed,), document=dialog.document, data=data)
    assert reopened.table.item(2, 4).text() == "7"
    assert raw.section_boundaries[0].fare_amount == "N/A"
    dialog.close()
    reopened.close()


def test_inverted_source_indices_are_rejected_before_saving(tmp_path):
    dialog = editor(tmp_path)
    dialog.source_combo.setCurrentIndex(1)
    for row, index in ((1, 2), (2, 0)):
        combo = dialog.table.cellWidget(row, 6)
        combo.setCurrentIndex(combo.findData(index))
    assert not dialog.save_changes()
    assert not (tmp_path / "human-review.json").exists()


def test_stale_save_rebinds_only_edited_selection(tmp_path):
    views = (route(), route("I"))
    saved = review.ReviewDocument("old", tuple(review.RouteReview(v.selection, {"full_fare": "2"}) for v in views))
    dialog = editor(tmp_path, views, saved)
    assert "Stale" in dialog.status_label.text()
    enter(dialog, 0, "3")
    assert dialog.save_changes()
    loaded = review.load_reviews(tmp_path / "human-review.json")
    applied = review.apply_reviews(views, loaded, "book", None, sources())
    assert applied[0].fare_review.applied
    assert applied[0].fare_review.full_fare == "3"
    assert applied[1].fare_review.stale and not applied[1].fare_review.applied
    assert loaded.routes[1].workbook_sha256 == "old"


def test_save_and_regenerate_saves_before_request(tmp_path):
    dialog = editor(tmp_path)
    enter(dialog, 0, "8")
    dialog.regenerate_button.click()
    assert dialog.regenerate_requested
    assert dialog.result() == dialog.DialogCode.Accepted
    assert review.load_reviews(tmp_path / "human-review.json").routes[0].fares["full_fare"] == "8"


def test_main_window_review_button_and_document_reach_worker(tmp_path, monkeypatch):
    from app.gui.main_window import MainWindow
    window = MainWindow()
    window.project_root = window.audio_root = window.asset_root = tmp_path
    window.workbook_metadata = {"sha256": "book"}
    window.selected_route_views = [route()]
    window._load_generation_panel()
    assert window.pushButton_human_review is not None
    window.human_review = review.ReviewDocument("book", (review.RouteReview(route().selection, {"full_fare": "8"}),))
    workers = []
    monkeypatch.setattr(window.thread_pool, "start", workers.append)
    window._on_generate_clicked()
    assert len(workers) == 1
    assert workers[0].options.human_review.routes[0].fares["full_fare"] == "8"
    window.close()


def test_corrupt_project_review_is_preserved_and_reported(tmp_path, monkeypatch):
    from app.gui.main_window import MainWindow
    path = tmp_path / "human-review.json"
    path.write_text("{")
    window = MainWindow()
    window.project_root = tmp_path
    errors = []
    monkeypatch.setattr(QMessageBox, "critical", lambda *args: errors.append(args[-1]))
    assert not window._load_human_reviews()
    assert errors and "human-review.json" in errors[0]
    assert path.read_text() == "{"
    assert window.human_review is None
    window.close()


def test_typing_value_and_switching_routes_cancel_preserves_saved_maps(tmp_path):
    from PySide6.QtTest import QTest
    views = (route(), route("I"))
    saved = review.ReviewDocument("book", (review.RouteReview(views[0].selection, {"full_fare": "8"}),))
    dialog = editor(tmp_path, views, saved)
    field = dialog.table.cellWidget(0, 3)
    field.selectAll()
    QTest.keyClicks(field, "4")
    assert dialog.table.cellWidget(0, 2).currentData() == "value"
    assert dialog.table.item(0, 4).text() == "4"
    dialog.route_combo.setCurrentIndex(1)
    QTest.keyClicks(dialog.table.cellWidget(0, 3), "6")
    dialog.route_combo.setCurrentIndex(0)
    assert dialog.table.cellWidget(0, 3).text() == "4"
    dialog.reject()
    assert saved.routes[0].fares == {"full_fare": "8"}
    assert not (tmp_path / "human-review.json").exists()


def test_worker_preliminary_build_uses_reviewed_values(tmp_path):
    from app.gui.workers import GenerationWorker
    document = review.ReviewDocument("book", (review.RouteReview(route().selection, {"full_fare": "8"}),))
    options = GenerationOptions("Hanover", frozenset({"hof"}), tmp_path, tmp_path, tmp_path, human_review=document)
    worker = GenerationWorker(route(), FareDataset(()), options, {"sha256": "book"}, build_hof=True)
    finished, errors = [], []
    worker.signals.finished.connect(finished.append)
    worker.signals.error.connect(errors.append)
    worker.run()
    assert not errors
    assert len(finished) == 1
    assert "full_fare" not in {f.field_name for f in finished[0].unresolved_hof.unresolved}
    assert finished[0].route_view.fare_review.full_fare == "8"


def test_legacy_full_fare_rerun_uses_existing_worker_values(tmp_path):
    from app.gui.workers import GenerationWorker
    options = GenerationOptions("Hanover", frozenset({"hof"}), tmp_path, tmp_path, tmp_path,
                                reviewed_hof_values={"full_fare": "7"})
    worker = GenerationWorker(route(), FareDataset(()), options, {}, build_hof=True)
    finished, errors = [], []
    worker.signals.finished.connect(finished.append)
    worker.signals.error.connect(errors.append)
    worker.run()
    assert not errors
    assert "full_fare" not in {f.field_name for f in finished[0].unresolved_hof.unresolved}


@pytest.mark.parametrize("reviewed_field, fares", [("full_fare", {"full_fare": None}),
                                                  ("section_fare", {"full_fare": "8"})])
def test_legacy_review_rerun_dispatches_once_and_preserves_explicit_unknown(tmp_path, monkeypatch, reviewed_field, fares):
    from app.gui.main_window import MainWindow
    from app.gui.workers import GenerationWorkerResult
    from app.gui.review_dialog import UnresolvedReviewDialog
    from app.kmb_hof.hof_builder import UnresolvedField, UnresolvedHOFResult
    from app.kmb_hof.models import GenerationReport
    from HOF import HOF_Hanover
    window = MainWindow()
    window.project_root = window.audio_root = window.asset_root = tmp_path
    window._load_generation_panel()
    unknown = review.ReviewDocument("book", (review.RouteReview(route().selection, fares),))
    reviewed_view = review.apply_reviews((route(),), unknown, "book", None, None)[0]
    options = GenerationOptions("Hanover", frozenset({"hof"}), tmp_path, tmp_path, tmp_path, human_review=unknown)
    report = GenerationReport("test", (route().selection,), (), tmp_path / "manifest.json")
    unresolved = UnresolvedHOFResult(HOF_Hanover(), (
        UnresolvedField(reviewed_field, "route 31M", "Unknown", "0.0"),
        UnresolvedField("eric_string", "stop a", "Audio missing", "abc")))
    result = GenerationWorkerResult(report, unresolved, reviewed_view, options=options, workbook_metadata={"sha256": "book"})
    seen = []
    def accept(dialog):
        seen.extend(f.field_name for f in dialog.unresolved_fields)
        return True
    # Only the modal decision is supplied; the actual legacy Qt dialog is built.
    monkeypatch.setattr(UnresolvedReviewDialog, "exec", accept)
    monkeypatch.setattr(QMessageBox, "information", lambda *args: None)
    workers = []
    monkeypatch.setattr(window.thread_pool, "start", workers.append)
    window._on_generation_finished(result)
    assert seen == ["eric_string"]
    assert len(workers) == 1
    assert "full_fare" not in workers[0].options.reviewed_hof_values
    retry_result = replace(result, legacy_retry=True)
    window._on_generation_finished(retry_result)
    assert len(workers) == 1
    assert seen == ["eric_string"]
    window.close()


def test_missing_stale_stop_target_can_be_explicitly_restored_to_automatic(tmp_path):
    old = review.ReviewDocument("old", (review.RouteReview(route().selection,
        {"full_fare": "8", 'stop:[1,2,"removed"]': "4"}),))
    dialog = editor(tmp_path, document=old)
    assert "removed" in dialog.error_label.text()
    enter(dialog, 0, "7")
    assert not dialog.save_changes()
    dialog.discard_unmatched_button.click()
    assert dialog.save_changes()
    assert review.load_reviews(tmp_path / "human-review.json").routes[0].fares == {"full_fare": "7"}
    assert old.routes[0].fares['stop:[1,2,"removed"]'] == "4"


@pytest.mark.parametrize("queued", [True, False])
def test_main_window_real_editor_save_regenerate_reaches_hof_and_manifest(tmp_path, monkeypatch, queued):
    import sqlite3
    from app.gui.main_window import MainWindow
    from app.gui.fare_review_dialog import FareReviewDialog
    from app.gui.review_dialog import UnresolvedReviewDialog
    from app.kmb_hof.models import SectionBoundary
    from PySide6.QtWidgets import QCheckBox
    from HOF import HOF_Hanover
    raw = replace(route(), section_boundaries=(SectionBoundary("SECT1", 998, 2, "$5", "31M", 1),))
    window = MainWindow()
    window.project_root = window.audio_root = window.asset_root = tmp_path
    window.workbook_metadata = {"sha256": "book"}
    window.fare_dataset = FareDataset(())
    window.route_fare_list = sources()
    window.current_route_view = raw
    window.selected_route_views = [raw] if queued else []
    window._load_generation_panel()
    for checkbox in window.generation_panel.findChildren(QCheckBox):
        checkbox.setChecked(checkbox is window.checkBox_hof)
    workers = []
    monkeypatch.setattr(window.thread_pool, "start", workers.append)
    def edit_and_regenerate(dialog):
        enter(dialog, 0, "9")
        enter(dialog, 2, "4.85")
        dialog.regenerate_button.click()
        return dialog.result()
    monkeypatch.setattr(FareReviewDialog, "exec", edit_and_regenerate)
    monkeypatch.setattr(UnresolvedReviewDialog, "exec", lambda self: 0)
    window.pushButton_human_review.click()
    assert len(workers) == 1
    assert window.current_route_view.section_boundaries[0].fare_amount == "$4.85"
    assert "Effective full fare: 9" in window.textEdit_route_preview.toPlainText()
    finished, errors = [], []
    workers[0].signals.finished.connect(finished.append)
    workers[0].signals.error.connect(errors.append)
    workers[0].run()
    assert not errors
    assert len(finished) == 1
    manifest = json.loads(finished[0].report.manifest_path.read_text())
    assert manifest["full_fare"] == "9"
    assert manifest["resolved_section_fares"][0]["price"] == "4.85"
    assert manifest["human_review"]["automatic"]["full_fare"] == "10"
    paths = [p for item in finished[0].report.items for p in item.output_paths]
    database = next(p for p in paths if p.suffix == ".db")
    with sqlite3.connect(database) as db:
        assert db.execute("SELECT Outbound_price FROM ddu").fetchall() == [(9.0,)]
    hof = HOF_Hanover()
    hof.load_from_db(str(database))
    assert any(s._raw_Outbound_sectionfare == 4.85 for s in hof.stopreporter)
    assert raw.fare_review is None and raw.section_boundaries[0].fare_amount == "$5"
    assert window.pushButton_human_review.isEnabled()
    window.close()


def test_corrupt_reload_retains_existing_in_memory_document(tmp_path, monkeypatch):
    from app.gui.main_window import MainWindow
    window = MainWindow()
    window.project_root = tmp_path
    saved = review.ReviewDocument("book", (review.RouteReview(route().selection, {"full_fare": "8"}),))
    window.human_review = saved
    (tmp_path / "human-review.json").write_text("{")
    monkeypatch.setattr(QMessageBox, "critical", lambda *args: None)
    assert not window._load_human_reviews()
    assert window.human_review is saved
    window.close()


def test_unchanged_stale_save_does_not_rebind_any_selection(tmp_path):
    saved = review.ReviewDocument("old", (review.RouteReview(route().selection, {"full_fare": "8"}),))
    dialog = editor(tmp_path, document=saved)
    assert dialog.save_changes()
    assert review.load_reviews(tmp_path / "human-review.json") == saved


def test_reconfirm_binds_only_current_selection_without_changing_amount(tmp_path):
    views = (route(), route("I"))
    saved = review.ReviewDocument("old", tuple(review.RouteReview(v.selection, {"full_fare": "8"}) for v in views))
    dialog = editor(tmp_path, views, saved)
    dialog.reconfirm_button.click()
    assert dialog.save_changes()
    effective = review.apply_reviews(views, dialog.document, "book", None, sources())
    assert effective[0].fare_review.applied and effective[0].fare_review.full_fare == "8"
    assert effective[1].fare_review.stale


def test_source_search_requires_explicit_matching_entry_and_names_occurrences(tmp_path):
    metadata = {"b": StopRecord("b", name_tc="藍田站", name_en="LAM TIN STATION")}
    data = replace(sources(), stop_metadata=metadata)
    dialog = editor(tmp_path, data=data)
    dialog.source_combo.setCurrentIndex(1)
    dialog.source_search.setText("31P")
    assert dialog.source_combo.currentData() == review.entry_key(data.entries[0])
    assert not dialog.save_changes()
    assert "source" in dialog.error_label.text().lower()
    dialog.source_combo.setCurrentIndex(dialog.source_combo.findData(review.entry_key(data.entries[1])))
    combo = dialog.table.cellWidget(2, 6)
    label = combo.itemText(combo.findData(1))
    assert "LAM TIN STATION" in label and "藍田站" in label
    tooltip = combo.itemData(combo.findData(1), Qt.ItemDataRole.ToolTipRole)
    assert "LAM TIN STATION" in tooltip and "藍田站" in tooltip
    assert "7" in tooltip and tooltip.endswith("ID: b")
    assert combo.findData(0) != combo.findData(None)
    assert dialog.save_changes()
    assert dialog.document.routes[0].source_key == review.entry_key(data.entries[1])


def test_unmatched_source_search_cannot_save_old_source(tmp_path):
    dialog = editor(tmp_path)
    dialog.source_combo.setCurrentIndex(1)
    dialog.source_search.setText("NO SUCH SOURCE")
    enter(dialog, 0, "7")
    assert not dialog.save_changes()
    assert not (tmp_path / "human-review.json").exists()


@pytest.mark.parametrize("edit_first", [False, True])
def test_unmatched_search_then_route_switch_preserves_saved_source_and_mapping(tmp_path, edit_first):
    views = (route(), route("I"))
    source_key = review.entry_key(sources().entries[1])
    first = review.RouteReview(views[0].selection, {"full_fare": "8"}, source_key,
                              {'stop:[0,1,"a"]': 0})
    saved = review.ReviewDocument("old", (first,))
    dialog = editor(tmp_path, views, saved)
    if edit_first:
        enter(dialog, 0, "9")
    dialog.source_search.setText("NO SUCH SOURCE")
    dialog.route_combo.setCurrentIndex(1)
    enter(dialog, 0, "11")
    assert dialog.save_changes()
    loaded = review.load_reviews(tmp_path / "human-review.json")
    persisted = review.review_for_selection(loaded, views[0].selection)
    assert persisted.source_key == source_key
    assert persisted.stop_indices == {'stop:[0,1,"a"]': 0}
    assert persisted.fares == {"full_fare": "9" if edit_first else "8"}
    assert persisted.workbook_sha256 == ("book" if edit_first else "old")
    assert first.fares == {"full_fare": "8"}
    assert first.stop_indices == {'stop:[0,1,"a"]': 0}
    dialog.route_combo.setCurrentIndex(0)
    assert dialog.source_combo.currentData() == source_key
    assert dialog.table.cellWidget(1, 6).currentData() == 0


def test_selected_workbook_loads_saved_document_and_effective_preview(tmp_path, monkeypatch):
    from app.gui.main_window import MainWindow
    from app.gui.workers import FetchWorkbookResult
    from app.kmb_hof.models import Dataset
    from app.kmb_hof.workbook import CacheMetadata
    saved = review.ReviewDocument("book", (review.RouteReview(route().selection, {"full_fare": "8"}),))
    review.save_reviews(tmp_path / "human-review.json", saved)
    window = MainWindow()
    window.project_root = tmp_path
    monkeypatch.setattr(window, "_start_fare_fetch", lambda: None)
    data = Dataset(routes=("31M",), stops=route().stops, sequences=route().sequences)
    window._on_workbook_fetched(FetchWorkbookResult(data, CacheMetadata("fixture", "", "book"), "cached"))
    assert window.human_review == saved
    window._load_generation_panel()
    window.listWidget_routes.setCurrentRow(0)
    assert window.current_route_view.fare_review.full_fare == "8"
    assert "Effective full fare: 8" in window.textEdit_route_preview.toPlainText()
    window.close()


def test_failed_fare_fetch_still_opens_local_editor_workflow(tmp_path, monkeypatch):
    from app.gui.main_window import MainWindow
    from app.kmb_hof.models import Dataset
    from app.kmb_hof.route_data import RouteDataService
    window = MainWindow()
    window.project_root = tmp_path
    window.dataset = Dataset(routes=("31M",), stops=route().stops, sequences=route().sequences)
    window.route_data_service = RouteDataService(window.dataset)
    monkeypatch.setattr(QMessageBox, "critical", lambda *args: None)
    window._on_fetch_error(ConnectionError("offline"))
    assert window.generation_panel is not None
    window.listWidget_routes.setCurrentRow(0)
    assert window.current_route_view is not None
    assert window.pushButton_human_review.isEnabled()
    assert window.fare_dataset.routes == ()
    window.close()


def test_zero_source_index_and_repeated_workbook_occurrences_are_distinct(tmp_path):
    raw = route()
    repeated = replace(raw, sequences=(raw.sequences[0], raw.sequences[0], raw.sequences[-1]))
    dialog = editor(tmp_path, (repeated,))
    dialog.source_combo.setCurrentIndex(1)
    combo = dialog.table.cellWidget(1, 6)
    combo.setCurrentIndex(combo.findData(0))
    enter(dialog, 1, "8")
    enter(dialog, 2, "3")
    assert dialog.save_changes()
    record = dialog.document.routes[0]
    assert record.stop_indices == {'stop:[0,1,"a"]': 0}
    assert record.fares == {'stop:[0,1,"a"]': "8", 'stop:[1,1,"a"]': "3"}
    assert dialog.reviewed_views[0].fare_review.occurrence_fares['stop:[1,1,"a"]'] == "3"


def test_long_source_names_do_not_expand_native_editor_beyond_initial_width(tmp_path):
    metadata = {"b": StopRecord("b", name_tc="很長的車站名稱" * 8, name_en="LONG STATION NAME " * 12)}
    dialog = editor(tmp_path, data=replace(sources(), stop_metadata=metadata))
    dialog.source_combo.setCurrentIndex(1)
    dialog.show()
    APP.processEvents()
    assert dialog.width() <= 1100
    assert dialog.table.horizontalScrollBar().maximum() == 0
    assert dialog.table.columnWidth(0) >= 200
    dialog.close()


def test_source_search_also_finds_english_endpoint_when_chinese_is_displayed(tmp_path):
    entry = replace(sources().entries[1], origin="LAM TIN STATION", origin_tc="藍田站")
    dialog = editor(tmp_path, data=replace(sources(), entries=(entry,)))
    dialog.source_search.setText("LAM TIN")
    assert not dialog.source_combo.view().isRowHidden(1)
    dialog.source_combo.setCurrentIndex(1)
    assert dialog.save_changes()


def test_generation_dispatch_runs_real_qt_thread_pool_with_saved_review(tmp_path, monkeypatch):
    from PySide6.QtCore import QEventLoop, QTimer
    from PySide6.QtWidgets import QCheckBox
    from app.gui.main_window import MainWindow
    from app.gui.review_dialog import UnresolvedReviewDialog
    review.save_reviews(tmp_path / "human-review.json", review.ReviewDocument("book",
        (review.RouteReview(route().selection, {"full_fare": "8"}),)))
    window = MainWindow()
    window.project_root = window.audio_root = window.asset_root = tmp_path
    window.workbook_metadata = {"sha256": "book"}
    window.fare_dataset = FareDataset(())
    window.selected_route_views = [route()]
    window._load_generation_panel()
    for checkbox in window.generation_panel.findChildren(QCheckBox):
        checkbox.setChecked(checkbox is window.checkBox_hof)
    monkeypatch.setattr(UnresolvedReviewDialog, "exec", lambda self: 0)
    loop = QEventLoop()
    finished, errors = [], []
    native_start = window.thread_pool.start
    def start(worker):
        worker.signals.finished.connect(lambda result: (finished.append(result), loop.quit()))
        worker.signals.error.connect(lambda error: (errors.append(error), loop.quit()))
        native_start(worker)
    monkeypatch.setattr(window.thread_pool, "start", start)
    window._on_generate_clicked()
    QTimer.singleShot(5000, loop.quit)
    loop.exec()
    assert not errors
    assert len(finished) == 1
    assert json.loads(finished[0].report.manifest_path.read_text())["full_fare"] == "8"
    assert window.pushButton_human_review.isEnabled()
    window.close()
