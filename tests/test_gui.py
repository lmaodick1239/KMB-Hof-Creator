"""Tests for PySide6 GUI components.

Tests form loading, workflow wiring, background workers, and dialogs
using Qt's offscreen platform.
"""

import sys
import tempfile
from pathlib import Path
from unittest.mock import Mock, patch, MagicMock
from urllib.error import URLError

import pytest
from PySide6.QtCore import QCoreApplication, Qt
from PySide6.QtWidgets import QApplication, QListWidgetItem, QComboBox

# Ensure QApplication exists before imports
if not QCoreApplication.instance():
    app = QApplication(sys.argv + ['-platform', 'offscreen'])

from app.gui.add_dialogs import AddBusStopDialog, AddDDUDialog, AddRouteEntryDialog, AddTerminiDialog
from app.gui.review_dialog import UnresolvedReviewDialog
from app.gui.workers import FetchFareWorker, FetchWorkbookWorker, GenerationMultiWorker, GenerationWorker
from app.kmb_hof.fare_data import FareDataError
from app.kmb_hof.hof_builder import UnresolvedField
from app.kmb_hof.models import (
    Dataset,
    FareDataset,
    GenerationOptions,
    RouteFareList,
    RouteSelection,
    RouteView,
    SequenceRecord,
    StopRecord,
)


@pytest.fixture(scope="module")
def qapp():
    """Get or create QApplication instance for tests."""
    app = QCoreApplication.instance()
    if not app:
        app = QApplication(sys.argv + ['-platform', 'offscreen'])
    yield app


@pytest.fixture
def temp_project_dir():
    """Create temporary project directory."""
    with tempfile.TemporaryDirectory() as tmpdir:
        project_root = Path(tmpdir)
        audio_root = project_root / "audio"
        asset_root = project_root / "assets"
        
        audio_root.mkdir()
        asset_root.mkdir()
        
        yield project_root


def test_welc_ui_loads(qapp):
    """Test that Welc.ui loads without errors."""
    from PySide6.QtUiTools import QUiLoader
    
    ui_file = Path(__file__).parent.parent / "Welc.ui"
    assert ui_file.exists()
    
    loader = QUiLoader()
    widget = loader.load(str(ui_file))
    
    assert widget is not None
    assert widget.windowTitle() == "GX Hof Creator Menu"
    
    # Verify comboBox has correct items
    from PySide6.QtWidgets import QComboBox
    comboBox_type = widget.findChild(QComboBox, "comboBox_type")
    assert comboBox_type is not None
    assert comboBox_type.count() == 2
    assert comboBox_type.itemText(0) == "Hanover"
    assert comboBox_type.itemText(1) == "Gorba"


def test_generation_ui_loads(qapp):
    """Test that Generation.ui loads without errors."""
    from PySide6.QtUiTools import QUiLoader
    from PySide6.QtWidgets import QCheckBox, QLineEdit, QListWidget, QPushButton
    
    ui_file = Path(__file__).parent.parent / "Generation.ui"
    assert ui_file.exists()
    
    loader = QUiLoader()
    widget = loader.load(str(ui_file))
    
    assert widget is not None
    assert widget.windowTitle() == "Generation Control"
    
    # Verify key widgets exist
    assert widget.findChild(QLineEdit, "lineEdit_project_root") is not None
    assert widget.findChild(QLineEdit, "lineEdit_route_search") is not None
    assert widget.findChild(QListWidget, "listWidget_routes") is not None
    assert widget.findChild(QCheckBox, "checkBox_audio") is not None
    assert widget.findChild(QCheckBox, "checkBox_hof") is not None
    assert widget.findChild(QPushButton, "pushButton_generate") is not None
    assert widget.findChild(QPushButton, "pushButton_cancel") is not None
    assert widget.findChild(QComboBox, "comboBox_bound") is not None
    assert widget.findChild(QComboBox, "comboBox_route_type") is not None


def test_hof_checkbox_controls_enabled_family(qapp):
    from app.gui.main_window import MainWindow

    window = MainWindow()
    window._load_generation_panel()
    assert window.checkBox_hof is not None
    assert "hof" in window._get_enabled_families()
    window.checkBox_hof.setChecked(False)
    assert "hof" not in window._get_enabled_families()
    window.close()


def test_route_variant_selectors_include_all_directions_and_types(qapp):
    """The generation panel exposes every workbook route variant."""
    from app.gui.main_window import MainWindow
    from app.kmb_hof.route_data import RouteDataService

    window = MainWindow()
    window.dataset = Dataset(
        routes=("101",),
        sequences=(
            SequenceRecord("101", "O", "bus", 1, "S1"),
            SequenceRecord("101", "O", "express", 1, "S1"),
            SequenceRecord("101", "I", "bus", 1, "S1"),
            SequenceRecord("101", "I", "express", 1, "S1"),
        ),
    )
    window.route_data_service = RouteDataService(window.dataset)
    window._load_generation_panel()

    item = window.listWidget_routes.item(0)
    window.listWidget_routes.setCurrentItem(item)

    assert [window.comboBox_bound.itemText(i) for i in range(window.comboBox_bound.count())] == ["I", "O"]
    assert [window.comboBox_route_type.itemText(i) for i in range(window.comboBox_route_type.count())] == ["bus", "express"]
    window.close()


def test_route_variant_defaults_to_normal_service(qapp):
    """Selecting a route prefers the normal service over short-turn variants."""
    from app.gui.main_window import MainWindow
    from app.kmb_hof.route_data import RouteDataService

    window = MainWindow()
    window.dataset = Dataset(
        routes=("101",),
        sequences=(
            SequenceRecord("101", "Short turn", "中環", 1, "S1"),
            SequenceRecord("101", "Full route", "正常", 1, "S1"),
        ),
    )
    window.route_data_service = RouteDataService(window.dataset)
    window._load_generation_panel()

    item = window.listWidget_routes.item(0)
    window.listWidget_routes.setCurrentItem(item)

    assert window.comboBox_route_type.currentText() == "正常"
    window.close()


def test_add_termini_ui_loads(qapp):
    """Test that AddTermini.ui loads without errors."""
    from PySide6.QtUiTools import QUiLoader
    from PySide6.QtWidgets import QLineEdit, QTableWidget
    
    ui_file = Path(__file__).parent.parent / "AddTermini.ui"
    assert ui_file.exists()
    
    loader = QUiLoader()
    widget = loader.load(str(ui_file))
    
    assert widget is not None
    assert widget.windowTitle() == "Add Bus Stop"
    
    # Verify key widgets by object name with proper types
    assert widget.findChild(QLineEdit, "lineEdit") is not None
    assert widget.findChild(QLineEdit, "lineEdit_2") is not None
    assert widget.findChild(QTableWidget, "tableWidget") is not None


def test_add_route_entry_ui_loads(qapp):
    """Test that AddRouteEntry.ui loads without errors."""
    from PySide6.QtUiTools import QUiLoader
    from PySide6.QtWidgets import QLineEdit, QCheckBox
    
    ui_file = Path(__file__).parent.parent / "AddRouteEntry.ui"
    assert ui_file.exists()
    
    loader = QUiLoader()
    widget = loader.load(str(ui_file))
    
    assert widget is not None
    assert widget.windowTitle() == "Add Bus Stop"
    
    # Verify key widgets with proper types
    assert widget.findChild(QLineEdit, "lineEdit") is not None
    assert widget.findChild(QCheckBox, "checkBox") is not None


def test_add_ddu_ui_loads(qapp):
    """Test that AddDDU.ui loads without errors."""
    from PySide6.QtUiTools import QUiLoader
    from PySide6.QtWidgets import QLineEdit, QSpinBox, QDoubleSpinBox
    
    ui_file = Path(__file__).parent.parent / "AddDDU.ui"
    assert ui_file.exists()
    
    loader = QUiLoader()
    widget = loader.load(str(ui_file))
    
    assert widget is not None
    assert widget.windowTitle() == "Add Bus Stop"
    
    # Verify key widgets with proper types
    assert widget.findChild(QLineEdit, "lineEdit") is not None
    assert widget.findChild(QSpinBox, "spinBox") is not None
    assert widget.findChild(QDoubleSpinBox, "doubleSpinBox") is not None


def test_add_bus_stop_ui_loads(qapp):
    """Test that AddBusStop.ui loads without errors."""
    from PySide6.QtUiTools import QUiLoader
    from PySide6.QtWidgets import QLineEdit, QSpinBox, QCheckBox
    
    ui_file = Path(__file__).parent.parent / "AddBusStop.ui"
    assert ui_file.exists()
    
    loader = QUiLoader()
    widget = loader.load(str(ui_file))
    
    assert widget is not None
    assert widget.windowTitle() == "Add Bus Stop"
    
    # Verify key widgets with proper types
    assert widget.findChild(QLineEdit, "lineEdit") is not None
    assert widget.findChild(QSpinBox, "spinBox") is not None
    assert widget.findChild(QCheckBox, "checkBox") is not None


def test_review_unresolved_ui_loads(qapp):
    """Test that ReviewUnresolved.ui loads without errors."""
    from PySide6.QtUiTools import QUiLoader
    from PySide6.QtWidgets import QTableWidget, QDialogButtonBox
    
    ui_file = Path(__file__).parent.parent / "ReviewUnresolved.ui"
    assert ui_file.exists()
    
    loader = QUiLoader()
    widget = loader.load(str(ui_file))
    
    assert widget is not None
    assert widget.windowTitle() == "Review Unresolved HOF Fields"
    
    # Verify key widgets with proper types
    assert widget.findChild(QTableWidget, "tableWidget_fields") is not None
    assert widget.findChild(QDialogButtonBox, "buttonBox") is not None


def test_unresolved_review_dialog_population(qapp):
    """Test UnresolvedReviewDialog populates table correctly."""
    fields = (
        UnresolvedField(
            field_name="eric_string",
            context="stop S001",
            reason="Audio file not found",
            suggested_value="289AY"
        ),
        UnresolvedField(
            field_name="price",
            context="route 101R",
            reason="Fare data unavailable",
            suggested_value="4.5"
        ),
    )
    
    dialog = UnresolvedReviewDialog(fields)
    
    # Verify dialog created
    assert dialog._dialog is not None
    assert dialog.windowTitle() == "Review Unresolved HOF Fields"
    
    # Verify table populated
    assert dialog.tableWidget_fields.rowCount() == 2
    
    # Verify first row
    assert dialog.tableWidget_fields.item(0, 0).text() == "eric_string"
    assert dialog.tableWidget_fields.item(0, 1).text() == "stop S001"
    assert dialog.tableWidget_fields.item(0, 2).text() == "Audio file not found"
    assert dialog.tableWidget_fields.item(0, 3).text() == "289AY"
    
    # Verify second row
    assert dialog.tableWidget_fields.item(1, 0).text() == "price"
    assert dialog.tableWidget_fields.item(1, 1).text() == "route 101R"
    
    dialog.close()


def test_unresolved_review_dialog_get_values(qapp):
    """Test getting reviewed values from dialog."""
    fields = (
        UnresolvedField(
            field_name="field1",
            context="context1",
            reason="reason1",
            suggested_value="default1"
        ),
        UnresolvedField(
            field_name="field2",
            context="context2",
            reason="reason2",
            suggested_value=""
        ),
    )
    
    dialog = UnresolvedReviewDialog(fields)
    
    # Modify second field value
    dialog.tableWidget_fields.item(1, 3).setText("user_value")
    
    # Get values
    values = dialog.get_reviewed_values()
    
    # Verify both fields returned (one with default, one with user value)
    assert "field1" in values
    assert values["field1"] == "default1"
    assert "field2" in values
    assert values["field2"] == "user_value"
    
    dialog.close()


def test_unresolved_review_dialog_empty_values_excluded(qapp):
    """Test that empty values are excluded from results."""
    fields = (
        UnresolvedField(
            field_name="field1",
            context="context1",
            reason="reason1",
            suggested_value="value1"
        ),
        UnresolvedField(
            field_name="field2",
            context="context2",
            reason="reason2",
            suggested_value=""
        ),
    )
    
    dialog = UnresolvedReviewDialog(fields)
    
    # Clear first field, leave second empty
    dialog.tableWidget_fields.item(0, 3).setText("")
    
    # Get values
    values = dialog.get_reviewed_values()
    
    # Verify only non-empty values returned
    assert "field1" not in values
    assert "field2" not in values
    assert len(values) == 0
    
    dialog.close()


def test_add_dialogs_instantiate(qapp):
    """Test that Add dialog wrappers instantiate correctly."""
    termini_dialog = AddTerminiDialog()
    assert termini_dialog._dialog is not None
    assert termini_dialog.lineEdit is not None
    
    route_dialog = AddRouteEntryDialog()
    assert route_dialog._dialog is not None
    assert route_dialog.checkBox is not None
    
    ddu_dialog = AddDDUDialog()
    assert ddu_dialog._dialog is not None
    assert ddu_dialog.spinBox is not None
    
    busstop_dialog = AddBusStopDialog()
    assert busstop_dialog._dialog is not None
    assert busstop_dialog.checkBox is not None


@patch('app.gui.workers.fetch_workbook')
def test_fetch_workbook_worker(mock_fetch, qapp):
    """Test FetchWorkbookWorker executes and emits signals."""
    # Mock return value
    from app.kmb_hof.workbook import CacheMetadata, WorkbookParseResult
    
    mock_dataset = Dataset(routes=("101", "102"))
    mock_metadata = CacheMetadata(
        source_id="test_id",
        timestamp="2024-01-01T00:00:00Z",
        sha256="abc123"
    )
    mock_result = WorkbookParseResult(
        dataset=mock_dataset,
        cache_status="fresh",
        metadata=mock_metadata
    )
    mock_fetch.return_value = mock_result
    
    worker = FetchWorkbookWorker("test_id")
    
    # Connect signal spy
    finished_spy = Mock()
    worker.signals.finished.connect(finished_spy)
    
    # Run worker
    worker.run()
    
    # Verify fetch called
    mock_fetch.assert_called_once_with("test_id")
    
    # Verify finished signal emitted
    finished_spy.assert_called_once()
    result = finished_spy.call_args[0][0]
    assert result.dataset == mock_dataset
    assert result.cache_status == "fresh"


@patch('app.gui.workers.fetch_route_fare_list')
@patch('app.gui.workers.fetch_json_bus')
def test_fetch_fare_worker(mock_fetch, mock_route_fares, qapp):
    """Test FetchFareWorker executes and emits signals."""
    # Mock return value
    mock_fare_dataset = FareDataset(routes=())
    route_fare_list = RouteFareList(entries=(), source_url="test")
    mock_fetch.return_value = mock_fare_dataset
    mock_route_fares.return_value = route_fare_list
    
    worker = FetchFareWorker()
    
    # Connect signal spy
    finished_spy = Mock()
    worker.signals.finished.connect(finished_spy)
    
    # Run worker
    worker.run()
    
    # Verify fetch called
    mock_fetch.assert_called_once()
    
    # Verify finished signal emitted
    finished_spy.assert_called_once()
    result = finished_spy.call_args[0][0]
    assert result.fare_dataset == mock_fare_dataset
    assert result.route_fare_list is route_fare_list


@patch('app.gui.workers.fetch_route_fare_list', side_effect=FareDataError("supplement unavailable"))
@patch('app.gui.workers.fetch_json_bus')
def test_fetch_fare_worker_keeps_json_bus_when_supplement_fails(mock_fetch, mock_route_fares, qapp):
    fare_dataset = FareDataset(routes=())
    mock_fetch.return_value = fare_dataset
    worker = FetchFareWorker()
    finished = Mock()
    errors = Mock()
    worker.signals.finished.connect(finished)
    worker.signals.error.connect(errors)

    worker.run()

    mock_fetch.assert_called_once()
    mock_route_fares.assert_called_once()
    errors.assert_not_called()
    finished.assert_called_once()
    result = finished.call_args[0][0]
    assert result.fare_dataset is fare_dataset
    assert result.route_fare_list is None


@patch('app.gui.workers.fetch_route_fare_list', side_effect=URLError("temporary network failure"))
@patch('app.gui.workers.fetch_json_bus')
def test_fetch_fare_worker_keeps_json_bus_on_supplement_transport_error(mock_fetch, mock_route_fares, qapp):
    fare_dataset = FareDataset(routes=())
    mock_fetch.return_value = fare_dataset
    worker = FetchFareWorker()
    finished = Mock()
    errors = Mock()
    worker.signals.finished.connect(finished)
    worker.signals.error.connect(errors)

    worker.run()

    errors.assert_not_called()
    finished.assert_called_once()
    result = finished.call_args[0][0]
    assert result.fare_dataset is fare_dataset
    assert result.route_fare_list is None


def test_worker_cancellation(qapp):
    """Test worker cancellation stops execution."""
    worker = FetchWorkbookWorker("test_id")
    
    # Cancel immediately
    worker.cancel()
    
    # Connect signal spy
    cancelled_spy = Mock()
    worker.signals.cancelled.connect(cancelled_spy)
    
    # Run worker
    worker.run()

    # Verify cancelled signal emitted
    cancelled_spy.assert_called_once()


def test_generation_worker_passes_hof_arguments_by_name(qapp, tmp_path):
    """HOF generation receives the correct builder arguments."""
    from unittest.mock import patch
    from app.gui.workers import GenerationWorker, GenerationWorkerResult
    from app.kmb_hof.models import RouteFareList

    route_view = RouteView(selection=RouteSelection("101", "I", "express"))
    options = GenerationOptions(
        display_system="Gorba",
        families=frozenset(),
        audio_root=tmp_path,
        asset_root=tmp_path,
        project_root=tmp_path,
    )
    hof_result = object()
    route_fare_list = RouteFareList(entries=(), source_url="test")
    report = Mock(items=())

    with patch("app.gui.workers.build_hof_from_route", return_value=hof_result) as build, \
         patch("app.gui.workers.run_generation", return_value=report):
        worker = GenerationWorker(route_view, None, options, {}, build_hof=True, route_fare_list=route_fare_list)
        finished = []
        worker.signals.finished.connect(finished.append)
        worker.run()

    build.assert_called_once_with(
        route_view=route_view,
        fare_dataset=None,
        display_system="Gorba",
        audio_root=tmp_path,
        route_fare_list=route_fare_list,
    )
    assert isinstance(finished[0], GenerationWorkerResult)
    assert finished[0].unresolved_hof is hof_result


def test_generation_multi_worker_passes_route_fare_list(qapp, tmp_path):
    from app.kmb_hof.models import RouteFareList

    route_view = RouteView(selection=RouteSelection("101", "O", "bus"))
    options = GenerationOptions(
        display_system="Hanover", families=frozenset(), audio_root=tmp_path,
        asset_root=tmp_path, project_root=tmp_path,
    )
    route_fare_list = RouteFareList(entries=(), source_url="test")
    with patch("app.gui.workers.run_generation_multi", return_value=Mock(items=())) as run_multi:
        worker = GenerationMultiWorker(
            (route_view,), None, options, {}, route_fare_list=route_fare_list,
        )
        worker.run()

    assert run_multi.call_args.kwargs["route_fare_list"] is route_fare_list


def test_generation_multi_worker_retains_routes_for_review_rerun(qapp, tmp_path):
    route_views = (
        RouteView(selection=RouteSelection("101", "O", "bus")),
        RouteView(selection=RouteSelection("102", "I", "express")),
    )
    options = GenerationOptions(
        display_system="Hanover", families=frozenset(), audio_root=tmp_path,
        asset_root=tmp_path, project_root=tmp_path,
    )
    with patch("app.gui.workers.run_generation_multi", return_value=Mock(items=())):
        worker = GenerationMultiWorker(
            route_views, None, options, {"source_id": "test"},
        )
        finished = []
        worker.signals.finished.connect(finished.append)
        worker.run()

    assert finished[0].route_views == route_views
    assert finished[0].options is options
    assert finished[0].workbook_metadata == {"source_id": "test"}


def test_generation_worker_result_retains_route_fare_list(qapp, tmp_path):
    from app.kmb_hof.models import RouteFareList

    route_view = RouteView(selection=RouteSelection("101", "O", "bus"))
    options = GenerationOptions(
        display_system="Hanover", families=frozenset(), audio_root=tmp_path,
        asset_root=tmp_path, project_root=tmp_path,
    )
    route_fare_list = RouteFareList(entries=(), source_url="test")
    with patch("app.gui.workers.run_generation", return_value=Mock(items=())):
        worker = GenerationWorker(route_view, None, options, {}, route_fare_list=route_fare_list)
        finished = []
        worker.signals.finished.connect(finished.append)
        worker.run()

    assert finished[0].route_fare_list is route_fare_list


@patch('app.gui.workers.run_generation')
@patch('app.gui.workers.build_hof_from_route')
def test_generation_worker_with_hof(mock_build_hof, mock_run_gen, qapp, temp_project_dir):
    """Test GenerationWorker with HOF building."""
    # Mock return values
    from app.kmb_hof.hof_builder import UnresolvedHOFResult
    from app.kmb_hof.models import GenerationReport
    from HOF import HOF_Hanover
    
    mock_hof = HOF_Hanover()
    mock_unresolved = UnresolvedHOFResult(
        hof=mock_hof,
        unresolved=()
    )
    mock_build_hof.return_value = mock_unresolved
    
    mock_report = GenerationReport(
        run_id="test123",
        selections=(RouteSelection(route="101", bound="O", route_type="1"),),
        items=(),
        manifest_path=temp_project_dir / "manifest.json"
    )
    mock_run_gen.return_value = mock_report
    
    # Create worker
    route_view = RouteView(
        selection=RouteSelection(route="101", bound="O", route_type="1"),
        stops=()
    )
    options = GenerationOptions(
        display_system="Hanover",
        families=frozenset(["audio"]),
        audio_root=temp_project_dir / "audio",
        asset_root=temp_project_dir / "assets",
        project_root=temp_project_dir
    )
    
    worker = GenerationWorker(
        route_view,
        None,
        options,
        {},
        build_hof=True
    )
    
    # Connect signal spy
    finished_spy = Mock()
    worker.signals.finished.connect(finished_spy)
    
    # Run worker
    worker.run()
    
    # Verify both build_hof_from_route and run_generation called
    mock_build_hof.assert_called_once()
    mock_run_gen.assert_called_once()
    
    # Verify finished signal emitted with both results
    finished_spy.assert_called_once()
    result = finished_spy.call_args[0][0]
    assert result.report == mock_report
    assert result.unresolved_hof == mock_unresolved


def test_generation_worker_progress_signals(qapp, temp_project_dir):
    """Test GenerationWorker emits progress signals."""
    from app.kmb_hof.models import GenerationReport
    
    route_view = RouteView(
        selection=RouteSelection(route="101", bound="O", route_type="1"),
        stops=()
    )
    options = GenerationOptions(
        display_system="Hanover",
        families=frozenset(["audio"]),
        audio_root=temp_project_dir / "audio",
        asset_root=temp_project_dir / "assets",
        project_root=temp_project_dir
    )
    
    worker = GenerationWorker(route_view, None, options, {}, build_hof=False)
    
    # Connect progress spy
    progress_spy = Mock()
    worker.signals.progress.connect(progress_spy)
    
    # Mock run_generation to avoid actual generation
    with patch('app.gui.workers.run_generation') as mock_gen:
        report = GenerationReport(
            run_id="test",
            selections=(route_view.selection,),
            items=(),
            manifest_path=temp_project_dir / "manifest.json"
        )

        def generate(*args, progress_callback, **kwargs):
            progress_callback(0, 7, "Generating assets: 0/4 jobs completed")
            progress_callback(7, 7, "Generation complete: manifest written")
            return report

        mock_gen.side_effect = generate
        worker.run()

        assert progress_spy.call_args.args == (7, 7, "Generation complete: manifest written")
        assert [call.args[:2] for call in progress_spy.call_args_list] == [(0, 0), (0, 7), (7, 7)]


def test_family_checkbox_mapping(qapp):
    """Test that all family checkboxes are present in Generation.ui."""
    from PySide6.QtUiTools import QUiLoader
    from PySide6.QtWidgets import QCheckBox
    
    ui_file = Path(__file__).parent.parent / "Generation.ui"
    loader = QUiLoader()
    widget = loader.load(str(ui_file))
    
    expected_families = [
        "checkBox_audio",
        "checkBox_led8",
        "checkBox_led6",
        "checkBox_dpip_8word",
        "checkBox_dpip_3stop",
        "checkBox_dpip_5stop",
        "checkBox_dpip_long_route",
        "checkBox_dpip_long_color",
        "checkBox_dpip_long_dot",
        "checkBox_dpip_long_stop_list",
    ]
    
    for checkbox_name in expected_families:
        checkbox = widget.findChild(QCheckBox, checkbox_name)
        assert checkbox is not None, f"Missing {checkbox_name}"
        assert checkbox.isChecked()  # All default to checked


def test_route_preview_readonly(qapp):
    """Test that route preview text edit is read-only."""
    from PySide6.QtUiTools import QUiLoader
    from PySide6.QtWidgets import QTextEdit
    
    ui_file = Path(__file__).parent.parent / "Generation.ui"
    loader = QUiLoader()
    widget = loader.load(str(ui_file))
    
    preview = widget.findChild(QTextEdit, "textEdit_route_preview")
    assert preview is not None
    assert preview.isReadOnly()


def test_project_paths_readonly(qapp):
    """Test that project path line edits are read-only."""
    from PySide6.QtUiTools import QUiLoader
    from PySide6.QtWidgets import QLineEdit
    
    ui_file = Path(__file__).parent.parent / "Generation.ui"
    loader = QUiLoader()
    widget = loader.load(str(ui_file))
    
    project_root = widget.findChild(QLineEdit, "lineEdit_project_root")
    audio_root = widget.findChild(QLineEdit, "lineEdit_audio_root")
    asset_root = widget.findChild(QLineEdit, "lineEdit_asset_root")
    
    assert project_root is not None and project_root.isReadOnly()
    assert audio_root is not None and audio_root.isReadOnly()
    assert asset_root is not None and asset_root.isReadOnly()


def test_fare_source_displayed_in_status(qapp):
    """Test that fare data source URL/path is visible in UI status."""
    from app.gui.main_window import MainWindow
    from app.kmb_hof.route_data import RouteDataService
    from PySide6.QtWidgets import QLabel
    
    window = MainWindow()
    window.dataset = Dataset(routes=("101",), sequences=(), stops=())
    window.route_data_service = RouteDataService(window.dataset)
    window.fare_dataset = FareDataset(
        routes=(),
        source_url="https://data.etabus.gov.hk/v1/transport/kmb/fare-all",
        source_sha256="abc123",
        cache_status="fresh"
    )
    window._load_generation_panel()
    
    # Find fare source label in UI
    fare_source_label = window.generation_panel.findChild(QLabel, "label_fare_source")
    assert fare_source_label is not None, "Missing label_fare_source widget"
    assert "fare-all" in fare_source_label.text().lower() or "fare" in fare_source_label.text().lower()
    window.close()


def test_unresolved_fare_count_shown(qapp, tmp_path):
    """Test that unresolved fare count is displayed in completion message."""
    from app.gui.main_window import MainWindow
    from app.kmb_hof.models import GenerationReport, GenerationItemResult, SectionBoundary
    from app.kmb_hof.route_data import RouteDataService
    from unittest.mock import Mock, patch
    
    window = MainWindow()
    window.project_root = tmp_path
    window.audio_root = tmp_path / "audio"
    window.asset_root = tmp_path / "assets"
    window.dataset = Dataset(routes=("101",), sequences=(), stops=())
    window.route_data_service = RouteDataService(window.dataset)
    window._load_generation_panel()
    
    # Create route view with unresolved section fares
    route_view = RouteView(
        selection=RouteSelection("101", "O", "bus"),
        stops=(StopRecord(stop_id="S001", name_en="Test Stop"),),
        section_boundaries=(
            SectionBoundary("SECT001", 998, 2, "$5.5", "101"),
            SectionBoundary("SECT002", 999, 3, "", "101"),  # Unresolved
        )
    )
    
    # Mock GenerationWorker result with unresolved fare warnings
    report = GenerationReport(
        run_id="test",
        selections=(route_view.selection,),
        items=(
            GenerationItemResult(
                family="audio",
                item_key="S001",
                status="complete",
                output_paths=(tmp_path / "audio" / "test.mp3",),
                warnings=("Section fare SECT002 unresolved",)
            ),
        ),
        manifest_path=tmp_path / "manifest.json"
    )
    
    from app.gui.workers import GenerationWorkerResult
    result = GenerationWorkerResult(report=report, unresolved_hof=None)
    
    # Patch QMessageBox to avoid event loop blocking
    with patch('app.gui.main_window.QMessageBox.information'):
        window._on_generation_finished(result)
    
    # Check status text contains unresolved fare information
    status_text = window.textEdit_status.toPlainText()
    assert "unresolved" in status_text.lower() or "warning" in status_text.lower()
    window.close()


def test_completion_shows_hof_database_paths(qapp, tmp_path):
    """Test that completion message references .hof and .db output paths."""
    from app.gui.main_window import MainWindow
    from app.kmb_hof.models import GenerationReport, GenerationItemResult
    from app.kmb_hof.route_data import RouteDataService
    from unittest.mock import patch
    
    window = MainWindow()
    window.project_root = tmp_path
    window.audio_root = tmp_path / "audio"
    window.asset_root = tmp_path / "assets"
    window.dataset = Dataset(routes=("101",), sequences=(), stops=())
    window.route_data_service = RouteDataService(window.dataset)
    window._load_generation_panel()
    
    # Create HOF and DB files in project root
    hof_file = tmp_path / "101_O_bus.hof"
    db_file = tmp_path / "stops.db"
    hof_file.write_text("HOF content")
    db_file.write_bytes(b"DB content")
    
    report = GenerationReport(
        run_id="test",
        selections=(RouteSelection("101", "O", "bus"),),
        items=(
            GenerationItemResult(
                family="audio",
                item_key="S001",
                status="complete",
                output_paths=(tmp_path / "audio" / "test.mp3",),
                warnings=()
            ),
        ),
        manifest_path=tmp_path / "manifest.json"
    )
    
    from app.gui.workers import GenerationWorkerResult
    result = GenerationWorkerResult(report=report, unresolved_hof=None)
    
    # Patch QMessageBox to avoid event loop blocking
    with patch('app.gui.main_window.QMessageBox.information'):
        window._on_generation_finished(result)
    
    # Check status text contains HOF and database references
    status_text = window.textEdit_status.toPlainText()
    assert ".hof" in status_text.lower() or "hof" in status_text
    assert "project" in status_text.lower() or str(tmp_path) in status_text
    window.close()
