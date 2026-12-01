"""Offscreen Qt form, workflow, worker, and review contracts."""

import sys
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.error import URLError

import pytest
from PySide6.QtUiTools import QUiLoader
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDoubleSpinBox, QLineEdit, QSpinBox, QTableWidget,
)

APP = QApplication.instance() or QApplication(sys.argv + ["-platform", "offscreen"])

from app.gui.add_dialogs import AddBusStopDialog, AddDDUDialog, AddRouteEntryDialog, AddTerminiDialog
from app.gui.main_window import MainWindow
from app.gui.review_dialog import UnresolvedReviewDialog
from app.gui.workers import FetchFareWorker, FetchWorkbookWorker, GenerationMultiWorker, GenerationWorker
from app.kmb_hof.fare_data import FareDataError
from app.kmb_hof.hof_builder import UnresolvedField
from app.kmb_hof.models import (
    Dataset, FareDataset, GenerationItemResult, GenerationOptions, GenerationReport,
    RouteFareList, RouteSelection, RouteView, SequenceRecord,
)
from app.kmb_hof.route_data import RouteDataService


@pytest.fixture
def window():
    window = MainWindow()
    yield window
    window.close()


@pytest.fixture
def options(tmp_path):
    return GenerationOptions(
        display_system="Gorba", families=frozenset(), audio_root=tmp_path,
        asset_root=tmp_path, project_root=tmp_path,
    )


def test_welcome_form_display_systems():
    widget = QUiLoader().load(str(Path(__file__).parent.parent / "Welc.ui"))
    assert widget.windowTitle() == "GX Hof Creator Menu"
    combo = widget.findChild(QComboBox, "comboBox_type")
    assert [combo.itemText(i) for i in range(combo.count())] == ["Hanover", "Gorba"]
    widget.close()


def test_generation_panel_controls_and_readonly_displays(window, tmp_path):
    window.project_root = window.audio_root = window.asset_root = tmp_path
    window.fare_dataset = FareDataset(
        source_url="https://data.etabus.gov.hk/v1/transport/kmb/fare-all", cache_status="fresh",
    )
    window._load_generation_panel()
    assert window.generation_panel.windowTitle() == "Generation Control"
    assert window.lineEdit_route_search is not None
    assert window.listWidget_routes is not None
    assert window.comboBox_bound is not None
    assert window.comboBox_route_type is not None
    assert window.pushButton_generate is not None
    assert window.pushButton_cancel is not None
    assert window.textEdit_route_preview.isReadOnly()
    for field in (window.lineEdit_project_root, window.lineEdit_audio_root, window.lineEdit_asset_root):
        assert field.isReadOnly() and field.text() == str(tmp_path)
    assert window.label_fare_source.text() == f"{window.fare_dataset.source_url} (fresh)"

    families = {
        "audio", "led8", "led6", "dpip_8word", "dpip_3stop", "dpip_5stop",
        "dpip_long_route", "dpip_long_color", "dpip_long_dot", "dpip_long_stop_list", "hof",
    }
    assert window._get_enabled_families() == families
    window.checkBox_hof.setChecked(False)
    assert window._get_enabled_families() == families - {"hof"}


def test_route_variant_selectors_include_all_directions_and_types(window):
    window.dataset = Dataset(
        routes=("101",),
        sequences=tuple(SequenceRecord("101", bound, kind, 1, "S1")
                        for bound in ("O", "I") for kind in ("bus", "express")),
    )
    window.route_data_service = RouteDataService(window.dataset)
    window._load_generation_panel()
    window.listWidget_routes.setCurrentRow(0)
    assert [window.comboBox_bound.itemText(i) for i in range(window.comboBox_bound.count())] == ["I", "O"]
    assert [window.comboBox_route_type.itemText(i) for i in range(window.comboBox_route_type.count())] == ["bus", "express"]


def test_route_variant_defaults_to_normal_service(window):
    window.dataset = Dataset(
        routes=("101",),
        sequences=(SequenceRecord("101", "Short turn", "中環", 1, "S1"),
                   SequenceRecord("101", "Full route", "正常", 1, "S1")),
    )
    window.route_data_service = RouteDataService(window.dataset)
    window._load_generation_panel()
    window.listWidget_routes.setCurrentRow(0)
    assert window.comboBox_route_type.currentText() == "正常"


@pytest.mark.parametrize("dialog_type, fields", [
    (AddTerminiDialog, (("lineEdit", QLineEdit), ("lineEdit_2", QLineEdit), ("tableWidget", QTableWidget))),
    (AddRouteEntryDialog, (("lineEdit", QLineEdit), ("checkBox", QCheckBox))),
    (AddDDUDialog, (("lineEdit", QLineEdit), ("spinBox", QSpinBox), ("doubleSpinBox", QDoubleSpinBox))),
    (AddBusStopDialog, (("lineEdit", QLineEdit), ("spinBox", QSpinBox), ("checkBox", QCheckBox))),
], ids=["termini", "route-entry", "ddu", "bus-stop"])
def test_add_dialog_forms_expose_typed_controls(dialog_type, fields):
    dialog = dialog_type()
    assert dialog._dialog.windowTitle() == "Add Bus Stop"
    for name, widget_type in fields:
        assert isinstance(getattr(dialog, name), widget_type), name
    dialog._dialog.close()


def test_unresolved_review_population_edits_and_empty_exclusion():
    fields = (
        UnresolvedField("eric_string", "stop S001", "Audio file not found", "289AY"),
        UnresolvedField("price", "route 101R", "Fare data unavailable", ""),
    )
    dialog = UnresolvedReviewDialog(fields)
    assert dialog.windowTitle() == "Review Unresolved HOF Fields"
    assert dialog.buttonBox is not None
    assert dialog.tableWidget_fields.rowCount() == 2
    assert [[dialog.tableWidget_fields.item(row, col).text() for col in range(4)]
            for row in range(2)] == [
        ["eric_string", "stop S001", "Audio file not found", "289AY"],
        ["price", "route 101R", "Fare data unavailable", ""],
    ]
    assert dialog.get_reviewed_values() == {"eric_string": "289AY"}
    dialog.tableWidget_fields.item(1, 3).setText("user_value")
    assert dialog.get_reviewed_values() == {"eric_string": "289AY", "price": "user_value"}
    dialog.tableWidget_fields.item(0, 3).setText("")
    dialog.tableWidget_fields.item(1, 3).setText("")
    assert dialog.get_reviewed_values() == {}
    dialog.close()


def test_fetch_workbook_worker_result_and_preflight_cancellation():
    from app.kmb_hof.workbook import CacheMetadata, WorkbookParseResult
    parsed = WorkbookParseResult(
        Dataset(routes=("101", "102")), "fresh", CacheMetadata("test_id", "2024-01-01T00:00:00Z", "abc123"),
    )
    with patch("app.gui.workers.fetch_workbook", return_value=parsed) as fetch:
        worker = FetchWorkbookWorker("test_id")
        finished, cancelled = Mock(), Mock()
        worker.signals.finished.connect(finished)
        worker.signals.cancelled.connect(cancelled)
        worker.run()
        fetch.assert_called_once_with("test_id")
        finished.assert_called_once()
        result = finished.call_args.args[0]
        assert result.dataset == parsed.dataset
        assert result.cache_status == "fresh"
        cancelled_worker = FetchWorkbookWorker("test_id")
        cancelled_worker.signals.cancelled.connect(cancelled)
        cancelled_worker.signals.finished.connect(finished)
        cancelled_worker.cancel()
        cancelled_worker.run()
        cancelled.assert_called_once()
        fetch.assert_called_once()
        finished.assert_called_once()


def test_fetch_fare_worker_returns_both_sources():
    fare_dataset = FareDataset()
    route_fare_list = RouteFareList(entries=(), source_url="test")
    with patch("app.gui.workers.fetch_json_bus", return_value=fare_dataset) as fetch, \
         patch("app.gui.workers.fetch_route_fare_list", return_value=route_fare_list) as supplement:
        worker = FetchFareWorker()
        finished = Mock()
        worker.signals.finished.connect(finished)
        worker.run()
    fetch.assert_called_once()
    supplement.assert_called_once()
    finished.assert_called_once()
    result = finished.call_args.args[0]
    assert result.fare_dataset is fare_dataset
    assert result.route_fare_list is route_fare_list


@pytest.mark.parametrize("error", [FareDataError("supplement unavailable"), URLError("temporary network failure")],
                         ids=["invalid-supplement", "transport-error"])
def test_fetch_fare_worker_keeps_json_bus_when_supplement_fails(error):
    fare_dataset = FareDataset()
    with patch("app.gui.workers.fetch_json_bus", return_value=fare_dataset) as fetch, \
         patch("app.gui.workers.fetch_route_fare_list", side_effect=error) as supplement:
        worker = FetchFareWorker()
        finished, errors = Mock(), Mock()
        worker.signals.finished.connect(finished)
        worker.signals.error.connect(errors)
        worker.run()
    fetch.assert_called_once()
    supplement.assert_called_once()
    errors.assert_not_called()
    finished.assert_called_once()
    result = finished.call_args.args[0]
    assert result.fare_dataset is fare_dataset
    assert result.route_fare_list is None


def test_generation_worker_build_arguments_and_review_result(options):
    route_view = RouteView(selection=RouteSelection("101", "I", "express"))
    route_fare_list = RouteFareList(entries=(), source_url="test")
    hof_result, report = object(), Mock(items=())
    with patch("app.gui.workers.build_hof_from_route", return_value=hof_result) as build, \
         patch("app.gui.workers.run_generation", return_value=report) as generate:
        worker = GenerationWorker(route_view, None, options, {}, build_hof=True, route_fare_list=route_fare_list)
        finished = Mock()
        worker.signals.finished.connect(finished)
        worker.run()
    build.assert_called_once_with(
        route_view=route_view, fare_dataset=None, display_system="Gorba",
        audio_root=options.audio_root, route_fare_list=route_fare_list,
    )
    generate.assert_called_once()
    assert generate.call_args.kwargs["route_fare_list"] is route_fare_list
    finished.assert_called_once()
    result = finished.call_args.args[0]
    assert result.report is report
    assert result.unresolved_hof is hof_result
    assert result.route_fare_list is route_fare_list


def test_generation_multi_worker_forwards_fares_and_retains_review_context(options):
    route_views = (RouteView(selection=RouteSelection("101", "O", "bus")),
                   RouteView(selection=RouteSelection("102", "I", "express")))
    route_fare_list = RouteFareList(entries=(), source_url="test")
    with patch("app.gui.workers.run_generation_multi", return_value=Mock(items=())) as generate:
        worker = GenerationMultiWorker(route_views, None, options, {"source_id": "test"}, route_fare_list=route_fare_list)
        finished = Mock()
        worker.signals.finished.connect(finished)
        worker.run()
    generate.assert_called_once()
    assert generate.call_args.kwargs["route_fare_list"] is route_fare_list
    finished.assert_called_once()
    result = finished.call_args.args[0]
    assert result.route_views == route_views
    assert result.options is options
    assert result.workbook_metadata == {"source_id": "test"}


def test_generation_worker_progress_signals(options):
    route_view = RouteView(selection=RouteSelection("101", "O", "bus"))
    worker = GenerationWorker(route_view, None, options, {}, build_hof=False)
    progress = Mock()
    worker.signals.progress.connect(progress)

    def generate(*args, progress_callback, **kwargs):
        progress_callback(0, 7, "Generating assets: 0/4 jobs completed")
        progress_callback(7, 7, "Generation complete: manifest written")
        return Mock(items=())

    with patch("app.gui.workers.run_generation", side_effect=generate):
        worker.run()
    assert progress.call_args.args == (7, 7, "Generation complete: manifest written")
    assert [call.args[:2] for call in progress.call_args_list] == [(0, 0), (0, 7), (7, 7)]


def test_completion_summary_reports_warnings_and_project_outputs(window, tmp_path):
    from app.gui.workers import GenerationWorkerResult
    window.project_root = tmp_path
    window._load_generation_panel()
    (tmp_path / "101_O_bus.hof").write_text("HOF content")
    (tmp_path / "stops.db").write_bytes(b"DB content")
    report = GenerationReport(
        run_id="test", selections=(RouteSelection("101", "O", "bus"),),
        items=(GenerationItemResult(
            family="audio", item_key="S001", status="complete",
            output_paths=(tmp_path / "audio" / "test.mp3",),
            warnings=("Section fare SECT002 unresolved",),
        ),),
        manifest_path=tmp_path / "manifest.json",
    )
    with patch("app.gui.main_window.QMessageBox.information") as information:
        window._on_generation_finished(GenerationWorkerResult(report=report, unresolved_hof=None))
    status = window.textEdit_status.toPlainText()
    assert "Total warnings: 1" in status
    assert "HOF files: 101_O_bus.hof" in status
    assert "Database files: stops.db" in status
    assert f"Project root: {tmp_path}" in status
    information.assert_called_once()
    assert "Warnings: 1" in information.call_args.args[2]
