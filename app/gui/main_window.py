"""Main window for KMB HOF Creator GUI application.

Loads existing .ui forms and wires them to the generation workflow with
background workers, progress tracking, and unresolved field review.
"""

from pathlib import Path
from typing import Any

from PySide6.QtCore import QThreadPool, Slot
from PySide6.QtUiTools import QUiLoader
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QStatusBar,
)

from ..kmb_hof.fare_data import FareDataset
from ..kmb_hof.models import Dataset, GenerationOptions, RouteSelection, RouteView
from ..kmb_hof.route_data import RouteDataService
from .review_dialog import UnresolvedReviewDialog
from .workers import (
    FetchFareResult,
    FetchFareWorker,
    FetchWorkbookResult,
    FetchWorkbookWorker,
    GenerationWorker,
    GenerationWorkerResult,
)


class MainWindow(QMainWindow):
    """Main application window."""
    
    def __init__(self):
        super().__init__()
        
        # State
        self.dataset: Dataset | None = None
        self.workbook_metadata: dict[str, str] | None = None
        self.fare_dataset: FareDataset | None = None
        self.current_route_view: RouteView | None = None
        self.project_root: Path | None = None
        self.audio_root: Path | None = None
        self.asset_root: Path | None = None
        
        # Cache status
        self.workbook_cache_status: str = ""
        self.fare_cache_status: str = ""
        
        # Workers
        self.thread_pool = QThreadPool()
        self.active_workers: list[Any] = []
        
        # Load UI
        self._load_welcome_ui()
        
    def _load_welcome_ui(self):
        """Load Welc.ui as the initial welcome screen."""
        ui_file = Path(__file__).parent.parent.parent / "Welc.ui"
        
        loader = QUiLoader()
        loader.registerCustomWidget(QMainWindow)
        
        # Load UI
        widget = loader.load(str(ui_file), self)
        
        # Get widgets from welcome screen
        self.comboBox_type: QComboBox = widget.findChild(QComboBox, "comboBox_type")
        self.pushButton_new: QPushButton = widget.findChild(QPushButton, "pushButton_4")
        self.pushButton_import: QPushButton = widget.findChild(QPushButton, "pushButton_3")
        self.pushButton_open_db: QPushButton = widget.findChild(QPushButton, "pushButton_2")
        self.pushButton_open_hof: QPushButton = widget.findChild(QPushButton, "pushButton")
        
        # Set central widget
        if widget.centralWidget():
            self.setCentralWidget(widget.centralWidget())
        
        # Connect signals
        if self.pushButton_new:
            self.pushButton_new.clicked.connect(self._on_new_project)
        if self.pushButton_import:
            self.pushButton_import.clicked.connect(self._on_import_map)
        if self.pushButton_open_db:
            self.pushButton_open_db.clicked.connect(self._on_open_database)
        if self.pushButton_open_hof:
            self.pushButton_open_hof.clicked.connect(self._on_open_hof)
        
        # Set window properties
        self.setWindowTitle("KMB HOF Creator")
        
        # Initialize status bar
        if not self.statusBar():
            self.setStatusBar(QStatusBar())
        self.statusBar().showMessage("Ready")
    
    @Slot()
    def _on_new_project(self):
        """Handle new project creation."""
        # Select project folder
        folder = QFileDialog.getExistingDirectory(
            self,
            "Select Project Folder",
            str(Path.home())
        )
        
        if not folder:
            return
        
        self.project_root = Path(folder)
        self.audio_root = self.project_root / "audio"
        self.asset_root = self.project_root / "assets"
        
        # Create directories if they don't exist
        self.audio_root.mkdir(parents=True, exist_ok=True)
        self.asset_root.mkdir(parents=True, exist_ok=True)
        
        self.statusBar().showMessage(f"Project: {self.project_root}")
        
        # Prompt for workbook
        self._prompt_fetch_workbook()
    
    @Slot()
    def _on_import_map(self):
        """Handle import from map - not yet implemented."""
        QMessageBox.information(
            self,
            "Not Implemented",
            "Map import is not yet implemented in this version."
        )
    
    @Slot()
    def _on_open_database(self):
        """Handle open database."""
        db_file, _ = QFileDialog.getOpenFileName(
            self,
            "Open Database",
            str(Path.home()),
            "Database Files (*.db *.sqlite);;All Files (*)"
        )
        
        if not db_file:
            return
        
        # For now, just show message
        QMessageBox.information(
            self,
            "Not Implemented",
            f"Database loading from {db_file} is not yet implemented."
        )
    
    @Slot()
    def _on_open_hof(self):
        """Handle open HOF file."""
        hof_file, _ = QFileDialog.getOpenFileName(
            self,
            "Open HOF File",
            str(Path.home()),
            "HOF Files (*.hof);;All Files (*)"
        )
        
        if not hof_file:
            return
        
        # For now, just show message
        QMessageBox.information(
            self,
            "Not Implemented",
            f"HOF loading from {hof_file} is not yet implemented."
        )
    
    def _prompt_fetch_workbook(self):
        """Prompt for workbook ID and start fetch."""
        from PySide6.QtWidgets import QInputDialog
        
        workbook_id, ok = QInputDialog.getText(
            self,
            "Fetch Workbook",
            "Enter Workbook ID (URL or local path):",
            text="https://res.data.gov.hk/api/get-download-file?name=..."
        )
        
        if not ok or not workbook_id:
            return
        
        self._start_workbook_fetch(workbook_id)
    
    def _start_workbook_fetch(self, workbook_id: str):
        """Start background workbook fetch."""
        self.statusBar().showMessage("Fetching workbook...")
        
        worker = FetchWorkbookWorker(workbook_id)
        worker.signals.progress.connect(self._on_fetch_progress)
        worker.signals.finished.connect(self._on_workbook_fetched)
        worker.signals.error.connect(self._on_fetch_error)
        
        self.active_workers.append(worker)
        self.thread_pool.start(worker)
    
    @Slot(int, int, str)
    def _on_fetch_progress(self, current: int, total: int, message: str):
        """Handle fetch progress update."""
        self.statusBar().showMessage(f"{message} ({current}/{total})")
    
    @Slot(object)
    def _on_workbook_fetched(self, result: FetchWorkbookResult):
        """Handle workbook fetch completion."""
        self.dataset = result.dataset
        self.workbook_metadata = {
            "source_id": result.metadata.source_id,
            "sha256": result.metadata.sha256,
            "timestamp": result.metadata.timestamp
        }
        self.workbook_cache_status = result.cache_status
        
        self.statusBar().showMessage(
            f"Workbook loaded: {len(self.dataset.routes)} routes ({result.cache_status})"
        )
        
        # Auto-fetch fare data
        self._start_fare_fetch()
    
    def _start_fare_fetch(self):
        """Start background fare data fetch."""
        self.statusBar().showMessage("Fetching fare data...")
        
        worker = FetchFareWorker()
        worker.signals.progress.connect(self._on_fetch_progress)
        worker.signals.finished.connect(self._on_fare_fetched)
        worker.signals.error.connect(self._on_fetch_error)
        
        self.active_workers.append(worker)
        self.thread_pool.start(worker)
    
    @Slot(object)
    def _on_fare_fetched(self, result: FetchFareResult):
        """Handle fare fetch completion."""
        self.fare_dataset = result.fare_dataset
        self.fare_cache_status = result.fare_dataset.cache_status
        
        self.statusBar().showMessage(
            f"Fare data loaded: {len(self.fare_dataset.routes)} routes ({self.fare_cache_status})"
        )
        
        # Switch to HOF view
        self._load_hof_view_ui()
    
    @Slot(Exception)
    def _on_fetch_error(self, error: Exception):
        """Handle fetch error."""
        self.statusBar().showMessage(f"Error: {str(error)}")
        QMessageBox.critical(
            self,
            "Fetch Error",
            f"Failed to fetch data:\n\n{str(error)}"
        )
    
    def _load_hof_view_ui(self):
        """Load HOFView.ui as the main editing interface."""
        ui_file = Path(__file__).parent.parent.parent / "HOFView.ui"
        
        loader = QUiLoader()
        loader.registerCustomWidget(QMainWindow)
        
        # Load UI
        widget = loader.load(str(ui_file), self)
        
        # Get key widgets (simplified - would need full wiring in production)
        self.listWidget_routes = widget.findChild("QListWidget", "listWidget_2")
        
        # Set central widget
        if widget.centralWidget():
            self.setCentralWidget(widget.centralWidget())
        
        # Update window title
        self.setWindowTitle("KMB HOF Creator - HOF View")
        
        # Populate route list if we have data
        if self.dataset:
            self._populate_route_list()
    
    def _populate_route_list(self):
        """Populate route list with available routes."""
        if not self.listWidget_routes or not self.dataset:
            return
        
        self.listWidget_routes.clear()
        for route in self.dataset.routes:
            self.listWidget_routes.addItem(route)
    
    def start_generation(
        self,
        route_view: RouteView,
        families: frozenset[str],
        build_hof: bool = False
    ):
        """Start background generation for a route.
        
        Args:
            route_view: Route view to generate
            families: Set of family names to enable
            build_hof: Whether to build HOF structure
        """
        if not self.project_root or not self.audio_root or not self.asset_root:
            QMessageBox.warning(
                self,
                "No Project",
                "Please create or open a project first."
            )
            return
        
        # Get display system
        display_system = "Hanover"
        if self.comboBox_type:
            display_system = self.comboBox_type.currentText()
        
        # Create generation options
        options = GenerationOptions(
            display_system=display_system,  # type: ignore
            families=families,
            audio_root=self.audio_root,
            asset_root=self.asset_root,
            project_root=self.project_root,
            reviewed_hof_values={}
        )
        
        # Create workbook metadata dict
        workbook_metadata = self.workbook_metadata or {
            "source_id": "local",
            "sha256": "",
            "cache_status": self.workbook_cache_status
        }
        
        # Start generation worker
        self.statusBar().showMessage("Starting generation...")
        
        worker = GenerationWorker(
            route_view,
            self.fare_dataset,
            options,
            workbook_metadata,
            build_hof=build_hof
        )
        worker.signals.progress.connect(self._on_generation_progress)
        worker.signals.finished.connect(self._on_generation_finished)
        worker.signals.error.connect(self._on_generation_error)
        
        self.active_workers.append(worker)
        self.thread_pool.start(worker)
    
    @Slot(int, int, str)
    def _on_generation_progress(self, current: int, total: int, message: str):
        """Handle generation progress update."""
        self.statusBar().showMessage(f"{message} ({current}/{total})")
    
    @Slot(object)
    def _on_generation_finished(self, result: GenerationWorkerResult):
        """Handle generation completion."""
        report = result.report
        
        # Show unresolved fields dialog if needed
        if result.unresolved_hof and result.unresolved_hof.unresolved:
            dialog = UnresolvedReviewDialog(result.unresolved_hof.unresolved, self)
            
            if dialog.exec():
                reviewed_values = dialog.get_reviewed_values()
                # Note: values are only for this run, not saved
                self.statusBar().showMessage(
                    f"Generation complete: {len(report.items)} items, "
                    f"{len(reviewed_values)} fields resolved"
                )
            else:
                self.statusBar().showMessage("Generation cancelled by user")
                return
        
        # Show completion message
        complete_count = sum(1 for item in report.items if item.status == "complete")
        warning_count = sum(len(item.warnings) for item in report.items)
        
        QMessageBox.information(
            self,
            "Generation Complete",
            f"Generation finished:\n\n"
            f"Total items: {len(report.items)}\n"
            f"Complete: {complete_count}\n"
            f"Warnings: {warning_count}\n\n"
            f"Manifest: {report.manifest_path}"
        )
        
        self.statusBar().showMessage(f"Generation complete: {report.manifest_path}")
    
    @Slot(Exception)
    def _on_generation_error(self, error: Exception):
        """Handle generation error."""
        self.statusBar().showMessage(f"Generation error: {str(error)}")
        QMessageBox.critical(
            self,
            "Generation Error",
            f"Generation failed:\n\n{str(error)}"
        )
    
    def cancel_all_workers(self):
        """Cancel all active background workers."""
        for worker in self.active_workers:
            if hasattr(worker, 'cancel'):
                worker.cancel()
        
        self.active_workers.clear()
        self.statusBar().showMessage("All operations cancelled")
    
    def closeEvent(self, event):
        """Handle window close event."""
        # Cancel all workers
        self.cancel_all_workers()
        
        # Wait for thread pool to finish
        self.thread_pool.waitForDone(5000)  # 5 second timeout
        
        super().closeEvent(event)
