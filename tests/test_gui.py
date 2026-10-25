"""Tests for PySide6 GUI components.

Tests form loading, workflow wiring, background workers, and dialogs
using Qt's offscreen platform.
"""

import sys
import tempfile
from pathlib import Path
from unittest.mock import Mock, patch

import pytest
from PySide6.QtCore import QCoreApplication, Qt
from PySide6.QtWidgets import QApplication

from app.gui.main_window import MainWindow
from app.gui.review_dialog import UnresolvedReviewDialog
from app.gui.workers import (
    FetchFareWorker,
    FetchWorkbookWorker,
    GenerationWorker,
)
from app.kmb_hof.hof_builder import UnresolvedField
from app.kmb_hof.models import (
    Dataset,
    FareDataset,
    GenerationOptions,
    RouteSelection,
    RouteView,
    SequenceRecord,
    StopRecord,
)


@pytest.fixture(scope="module")
def qapp():
    """Create QApplication instance for tests."""
    # Use offscreen platform for headless testing
    if not QCoreApplication.instance():
        app = QApplication.instance() or QApplication(
            sys.argv + ['-platform', 'offscreen']
        )
    else:
        app = QCoreApplication.instance()
    
    yield app
    
    # Note: Don't quit app in fixture as other tests may need it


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
    window = MainWindow()
    
    # Verify window created
    assert window is not None
    assert window.windowTitle() == "KMB HOF Creator"
    
    # Verify key widgets exist
    assert hasattr(window, 'comboBox_type')
    assert hasattr(window, 'pushButton_new')
    
    # Verify comboBox has correct items
    if window.comboBox_type:
        assert window.comboBox_type.count() == 2
        assert window.comboBox_type.itemText(0) == "Hanover"
        assert window.comboBox_type.itemText(1) == "Gorba"
    
    window.close()


def test_hof_view_ui_loads(qapp):
    """Test that HOFView.ui loads without errors."""
    window = MainWindow()
    
    # Simulate loading HOF view
    window._load_hof_view_ui()
    
    # Verify window updated
    assert "HOF View" in window.windowTitle()
    
    # Verify key widgets exist
    assert hasattr(window, 'listWidget_routes')
    
    window.close()


def test_add_termini_ui_loads(qapp):
    """Test that AddTermini.ui loads without errors."""
    from PySide6.QtUiTools import QUiLoader
    from PySide6.QtWidgets import QMainWindow
    
    ui_file = Path(__file__).parent.parent / "AddTermini.ui"
    assert ui_file.exists()
    
    loader = QUiLoader()
    widget = loader.load(str(ui_file))
    
    assert widget is not None
    assert widget.windowTitle() == "Add Bus Stop"
    
    # Verify key widgets by object name
    assert widget.findChild(None, "lineEdit") is not None
    assert widget.findChild(None, "lineEdit_2") is not None
    assert widget.findChild(None, "tableWidget") is not None


def test_add_route_entry_ui_loads(qapp):
    """Test that AddRouteEntry.ui loads without errors."""
    from PySide6.QtUiTools import QUiLoader
    
    ui_file = Path(__file__).parent.parent / "AddRouteEntry.ui"
    assert ui_file.exists()
    
    loader = QUiLoader()
    widget = loader.load(str(ui_file))
    
    assert widget is not None
    assert widget.windowTitle() == "Add Bus Stop"
    
    # Verify key widgets
    assert widget.findChild(None, "lineEdit") is not None
    assert widget.findChild(None, "checkBox") is not None


def test_add_ddu_ui_loads(qapp):
    """Test that AddDDU.ui loads without errors."""
    from PySide6.QtUiTools import QUiLoader
    
    ui_file = Path(__file__).parent.parent / "AddDDU.ui"
    assert ui_file.exists()
    
    loader = QUiLoader()
    widget = loader.load(str(ui_file))
    
    assert widget is not None
    assert widget.windowTitle() == "Add Bus Stop"
    
    # Verify key widgets
    assert widget.findChild(None, "lineEdit") is not None
    assert widget.findChild(None, "spinBox") is not None
    assert widget.findChild(None, "doubleSpinBox") is not None


def test_add_bus_stop_ui_loads(qapp):
    """Test that AddBusStop.ui loads without errors."""
    from PySide6.QtUiTools import QUiLoader
    
    ui_file = Path(__file__).parent.parent / "AddBusStop.ui"
    assert ui_file.exists()
    
    loader = QUiLoader()
    widget = loader.load(str(ui_file))
    
    assert widget is not None
    assert widget.windowTitle() == "Add Bus Stop"
    
    # Verify key widgets
    assert widget.findChild(None, "lineEdit") is not None
    assert widget.findChild(None, "spinBox") is not None
    assert widget.findChild(None, "checkBox") is not None


def test_review_unresolved_ui_loads(qapp):
    """Test that ReviewUnresolved.ui loads without errors."""
    from PySide6.QtUiTools import QUiLoader
    
    ui_file = Path(__file__).parent.parent / "ReviewUnresolved.ui"
    assert ui_file.exists()
    
    loader = QUiLoader()
    widget = loader.load(str(ui_file))
    
    assert widget is not None
    assert widget.windowTitle() == "Review Unresolved HOF Fields"
    
    # Verify key widgets
    assert widget.findChild(None, "tableWidget_fields") is not None
    assert widget.findChild(None, "buttonBox") is not None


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
    assert dialog is not None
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


@patch('app.gui.workers.fetch_json_bus')
def test_fetch_fare_worker(mock_fetch, qapp):
    """Test FetchFareWorker executes and emits signals."""
    # Mock return value
    mock_fare_dataset = FareDataset(routes=())
    mock_fetch.return_value = mock_fare_dataset
    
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
        selection=RouteSelection(route="101", bound="O", route_type="1"),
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


def test_main_window_project_setup(qapp, temp_project_dir, monkeypatch):
    """Test main window project directory setup."""
    window = MainWindow()
    
    # Mock file dialog to return temp directory
    monkeypatch.setattr(
        'PySide6.QtWidgets.QFileDialog.getExistingDirectory',
        lambda *args, **kwargs: str(temp_project_dir)
    )
    
    # Trigger new project
    window._on_new_project()
    
    # Verify project paths set
    assert window.project_root == temp_project_dir
    assert window.audio_root == temp_project_dir / "audio"
    assert window.asset_root == temp_project_dir / "assets"
    
    # Verify directories created
    assert window.audio_root.exists()
    assert window.asset_root.exists()
    
    window.close()


def test_main_window_workbook_status_display(qapp):
    """Test main window displays workbook cache status."""
    window = MainWindow()
    
    # Simulate workbook fetch result
    from app.gui.workers import FetchWorkbookResult
    from app.kmb_hof.workbook import CacheMetadata
    
    mock_dataset = Dataset(routes=("101", "102", "103"))
    mock_metadata = CacheMetadata(
        source_id="test_id",
        timestamp="2024-01-01T00:00:00Z",
        sha256="abc123"
    )
    
    result = FetchWorkbookResult(
        dataset=mock_dataset,
        metadata=mock_metadata,
        cache_status="cached"
    )
    
    window._on_workbook_fetched(result)
    
    # Verify state updated
    assert window.dataset == mock_dataset
    assert window.workbook_cache_status == "cached"
    
    # Verify status bar shows info
    assert "3 routes" in window.statusBar().currentMessage()
    assert "cached" in window.statusBar().currentMessage()
    
    window.close()


def test_main_window_fare_status_display(qapp):
    """Test main window displays fare cache status."""
    window = MainWindow()
    
    # Simulate fare fetch result
    from app.gui.workers import FetchFareResult
    
    mock_fare_dataset = FareDataset(
        routes=(),
        cache_status="cached"
    )
    
    result = FetchFareResult(fare_dataset=mock_fare_dataset)
    
    window._on_fare_fetched(result)
    
    # Verify state updated
    assert window.fare_dataset == mock_fare_dataset
    assert window.fare_cache_status == "cached"
    
    # Verify status bar shows cache status
    assert "cached" in window.statusBar().currentMessage()
    
    window.close()


def test_main_window_cancel_workers(qapp):
    """Test cancelling all workers."""
    window = MainWindow()
    
    # Create mock workers
    mock_worker1 = Mock()
    mock_worker1.cancel = Mock()
    mock_worker2 = Mock()
    mock_worker2.cancel = Mock()
    
    window.active_workers = [mock_worker1, mock_worker2]
    
    # Cancel all
    window.cancel_all_workers()
    
    # Verify all cancelled
    mock_worker1.cancel.assert_called_once()
    mock_worker2.cancel.assert_called_once()
    assert len(window.active_workers) == 0
    
    window.close()


def test_generation_error_display(qapp):
    """Test generation error is displayed to user."""
    window = MainWindow()
    
    # Simulate error
    error = RuntimeError("Test generation error")
    
    with patch('PySide6.QtWidgets.QMessageBox.critical') as mock_critical:
        window._on_generation_error(error)
        
        # Verify error dialog shown
        mock_critical.assert_called_once()
        args = mock_critical.call_args[0]
        assert "Generation Error" in args[1]
        assert "Test generation error" in args[2]
    
    # Verify status bar updated
    assert "error" in window.statusBar().currentMessage().lower()
    
    window.close()
