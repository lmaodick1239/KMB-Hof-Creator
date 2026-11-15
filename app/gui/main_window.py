"""Main window for KMB HOF Creator GUI application.

Loads existing .ui forms and wires them to the generation workflow with
background workers, progress tracking, and unresolved field review.
"""

from dataclasses import replace
from pathlib import Path
from typing import Any

from PySide6.QtCore import QThreadPool, Slot, Qt
from PySide6.QtUiTools import QUiLoader
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QStatusBar,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from ..kmb_hof.fare_data import FareDataset
from ..kmb_hof import human_review as review
from .fare_review_dialog import FareReviewDialog
from ..kmb_hof.models import Dataset, GenerationOptions, RouteFareList, RouteSelection, RouteView
from ..kmb_hof.route_data import RouteDataService
from .add_dialogs import AddBusStopDialog, AddDDUDialog, AddRouteEntryDialog, AddTerminiDialog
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
        self.route_fare_list: RouteFareList | None = None
        self.current_route_view: RouteView | None = None
        self.selected_route_views: list[RouteView] = []  # Multiple route selections
        self.route_data_service: RouteDataService | None = None
        self.project_root: Path | None = None
        self.human_review: review.ReviewDocument | None = None
        self._review_load_error = ""
        self._generation_running = False
        self.audio_root: Path | None = None
        self.asset_root: Path | None = None
        self.display_system: str = "Hanover"  # Save display system from welcome screen
        
        # Cache status
        self.workbook_cache_status: str = ""
        self.fare_cache_status: str = ""
        
        # Workers
        self.thread_pool = QThreadPool()
        self.active_workers: list[Any] = []
        
        # Generation panel widgets (loaded from Generation.ui)
        self.generation_panel: QWidget | None = None
        self.lineEdit_project_root: QLineEdit | None = None
        self.lineEdit_audio_root: QLineEdit | None = None
        self.lineEdit_asset_root: QLineEdit | None = None
        self.label_fare_source: QLabel | None = None
        self.lineEdit_route_search: QLineEdit | None = None
        self.listWidget_routes: QListWidget | None = None
        self.listWidget_generation_queue: QListWidget | None = None  # New queue widget
        self.comboBox_bound: QComboBox | None = None
        self.comboBox_route_type: QComboBox | None = None
        self.textEdit_route_preview: QTextEdit | None = None
        self.pushButton_add_to_list: QPushButton | None = None  # New add button
        self.pushButton_remove_from_list: QPushButton | None = None  # New remove button
        self.pushButton_clear_list: QPushButton | None = None  # New clear button
        self.pushButton_human_review: QPushButton | None = None
        self.checkBox_audio: QCheckBox | None = None
        self.checkBox_led8: QCheckBox | None = None
        self.checkBox_led6: QCheckBox | None = None
        self.checkBox_dpip_8word: QCheckBox | None = None
        self.checkBox_dpip_3stop: QCheckBox | None = None
        self.checkBox_dpip_5stop: QCheckBox | None = None
        self.checkBox_dpip_long_route: QCheckBox | None = None
        self.checkBox_dpip_long_color: QCheckBox | None = None
        self.checkBox_dpip_long_dot: QCheckBox | None = None
        self.checkBox_dpip_long_stop_list: QCheckBox | None = None
        self.checkBox_hof: QCheckBox | None = None
        self.pushButton_generate: QPushButton | None = None
        self.pushButton_cancel: QPushButton | None = None
        self.progressBar_generation: QProgressBar | None = None
        self.textEdit_status: QTextEdit | None = None
        
        # Welcome screen widgets
        self.welcome_widget: QWidget | None = None
        self.comboBox_type: QComboBox | None = None
        
        # Load UI
        self._load_welcome_ui()
        
    def _load_welcome_ui(self):
        """Load Welc.ui as the initial welcome screen."""
        ui_file = Path(__file__).parent.parent.parent / "Welc.ui"
        
        loader = QUiLoader()
        
        # Load UI - keep reference to prevent garbage collection
        # The loaded widget is a QMainWindow, so we extract its central widget
        loaded_window = loader.load(str(ui_file), None)  # Load without parent first
        
        # Extract the central widget and set it as our central widget
        if loaded_window and loaded_window.centralWidget():
            # Keep reference to prevent garbage collection
            self.welcome_widget = loaded_window.centralWidget()
            self.setCentralWidget(self.welcome_widget)
            
            # Get widgets from welcome screen using proper Qt types
            self.comboBox_type = self.welcome_widget.findChild(QComboBox, "comboBox_type")
            pushButton_new = self.welcome_widget.findChild(QPushButton, "pushButton_4")
            pushButton_import = self.welcome_widget.findChild(QPushButton, "pushButton_3")
            pushButton_open_db = self.welcome_widget.findChild(QPushButton, "pushButton_2")
            pushButton_open_hof = self.welcome_widget.findChild(QPushButton, "pushButton")
            
            # Connect signals
            if pushButton_new:
                pushButton_new.clicked.connect(self._on_new_project)
            if pushButton_import:
                pushButton_import.clicked.connect(self._on_import_map)
            if pushButton_open_db:
                pushButton_open_db.clicked.connect(self._on_open_database)
            if pushButton_open_hof:
                pushButton_open_hof.clicked.connect(self._on_open_hof)
        
        # Set window properties
        self.setWindowTitle("KMB HOF Creator")
        
        # Initialize status bar
        if not self.statusBar():
            self.setStatusBar(QStatusBar())
        self.statusBar().showMessage("Ready")
    
    @Slot()
    def _on_new_project(self):
        """Handle new project creation."""
        # Save display system from welcome screen immediately
        if self.comboBox_type:
            self.display_system = self.comboBox_type.currentText()
        
        # Select project folder
        folder = QFileDialog.getExistingDirectory(
            self,
            "Select Project Folder",
            str(Path.cwd())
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
        # Save display system from welcome screen immediately
        if self.comboBox_type:
            self.display_system = self.comboBox_type.currentText()
        
        QMessageBox.information(
            self,
            "Not Implemented",
            "Map import is not yet implemented in this version."
        )
    
    @Slot()
    def _on_open_database(self):
        """Handle open database."""
        # Save display system from welcome screen immediately
        if self.comboBox_type:
            self.display_system = self.comboBox_type.currentText()
        
        db_file, _ = QFileDialog.getOpenFileName(
            self,
            "Open Database",
            str(Path.cwd()),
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
        # Save display system from welcome screen immediately
        if self.comboBox_type:
            self.display_system = self.comboBox_type.currentText()
        
        hof_file, _ = QFileDialog.getOpenFileName(
            self,
            "Open HOF File",
            str(Path.cwd()),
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
        
        # Display system should already be saved by the calling handler
        # but double-check here as a fallback
        if self.comboBox_type and self.display_system == "Hanover":
            try:
                self.display_system = self.comboBox_type.currentText()
            except RuntimeError:
                # Widget already deleted, use the default
                pass
        
        workbook_id, ok = QInputDialog.getText(
            self,
            "Fetch Workbook",
            "Enter Workbook ID (URL or Google Sheets ID):",
            text="188l5UhBZCs5mXlgId8o6dT_0fVqBF-hI"
        )
        
        if not ok or not workbook_id:
            return
        
        self._start_workbook_fetch(workbook_id)
    
    def _start_workbook_fetch(self, sheets_id: str):
        """Start background workbook fetch."""
        self.statusBar().showMessage("Fetching workbook...")
        
        worker = FetchWorkbookWorker(sheets_id)
        worker.signals.progress.connect(self._on_fetch_progress)
        worker.signals.finished.connect(self._on_workbook_fetched)
        worker.signals.error.connect(self._on_fetch_error)
        
        self.active_workers.append(worker)
        self.thread_pool.start(worker)
    
    @Slot(int, int, str)
    def _on_fetch_progress(self, current: int, total: int, message: str):
        """Handle fetch progress update."""
        self.statusBar().showMessage(f"{message} ({current}/{total})")
        if self.progressBar_generation:
            self.progressBar_generation.setMaximum(total)
            self.progressBar_generation.setValue(current)
    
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
        self._load_human_reviews()
        
        # Create RouteDataService
        self.route_data_service = RouteDataService(self.dataset)
        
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
        self.route_fare_list = result.route_fare_list
        self.fare_cache_status = result.fare_dataset.cache_status
        
        self.statusBar().showMessage(
            f"Fare data loaded: {len(self.fare_dataset.routes)} routes ({self.fare_cache_status})"
        )
        
        # Switch to generation panel (display_system already saved in _prompt_fetch_workbook)
        self._load_generation_panel()
    
    @Slot(Exception)
    def _on_fetch_error(self, error: Exception):
        """Handle fetch error."""
        self.statusBar().showMessage(f"Error: {str(error)}")
        QMessageBox.critical(
            self,
            "Fetch Error",
            f"Failed to fetch data:\n\n{str(error)}"
        )
        if self.dataset is not None and self.generation_panel is None:
            # A feed failure must not block entering historical fares locally.
            self.fare_dataset = self.fare_dataset or FareDataset(())
            self._load_generation_panel()
    
    def _load_generation_panel(self):
        """Load Generation.ui as the main generation interface."""
        ui_file = Path(__file__).parent.parent.parent / "Generation.ui"
        
        loader = QUiLoader()
        
        # Load UI
        self.generation_panel = loader.load(str(ui_file), self)
        
        # Get widgets using proper Qt types
        self.lineEdit_project_root = self.generation_panel.findChild(QLineEdit, "lineEdit_project_root")
        self.lineEdit_audio_root = self.generation_panel.findChild(QLineEdit, "lineEdit_audio_root")
        self.lineEdit_asset_root = self.generation_panel.findChild(QLineEdit, "lineEdit_asset_root")
        self.label_fare_source = self.generation_panel.findChild(QLabel, "label_fare_source")
        self.lineEdit_route_search = self.generation_panel.findChild(QLineEdit, "lineEdit_route_search")
        self.listWidget_routes = self.generation_panel.findChild(QListWidget, "listWidget_routes")
        self.listWidget_generation_queue = self.generation_panel.findChild(QListWidget, "listWidget_generation_queue")
        self.comboBox_bound = self.generation_panel.findChild(QComboBox, "comboBox_bound")
        self.comboBox_route_type = self.generation_panel.findChild(QComboBox, "comboBox_route_type")
        self.textEdit_route_preview = self.generation_panel.findChild(QTextEdit, "textEdit_route_preview")
        
        # Queue action buttons
        self.pushButton_add_to_list = self.generation_panel.findChild(QPushButton, "pushButton_add_to_list")
        self.pushButton_remove_from_list = self.generation_panel.findChild(QPushButton, "pushButton_remove_from_list")
        self.pushButton_clear_list = self.generation_panel.findChild(QPushButton, "pushButton_clear_list")
        self.pushButton_human_review = self.generation_panel.findChild(QPushButton, "pushButton_human_review")
        self._load_human_reviews()
        
        # Family checkboxes
        self.checkBox_audio = self.generation_panel.findChild(QCheckBox, "checkBox_audio")
        self.checkBox_led8 = self.generation_panel.findChild(QCheckBox, "checkBox_led8")
        self.checkBox_led6 = self.generation_panel.findChild(QCheckBox, "checkBox_led6")
        self.checkBox_dpip_8word = self.generation_panel.findChild(QCheckBox, "checkBox_dpip_8word")
        self.checkBox_dpip_3stop = self.generation_panel.findChild(QCheckBox, "checkBox_dpip_3stop")
        self.checkBox_dpip_5stop = self.generation_panel.findChild(QCheckBox, "checkBox_dpip_5stop")
        self.checkBox_dpip_long_route = self.generation_panel.findChild(QCheckBox, "checkBox_dpip_long_route")
        self.checkBox_dpip_long_color = self.generation_panel.findChild(QCheckBox, "checkBox_dpip_long_color")
        self.checkBox_dpip_long_dot = self.generation_panel.findChild(QCheckBox, "checkBox_dpip_long_dot")
        self.checkBox_dpip_long_stop_list = self.generation_panel.findChild(QCheckBox, "checkBox_dpip_long_stop_list")
        self.checkBox_hof = self.generation_panel.findChild(QCheckBox, "checkBox_hof")
        
        # Control buttons
        self.pushButton_generate = self.generation_panel.findChild(QPushButton, "pushButton_generate")
        self.pushButton_cancel = self.generation_panel.findChild(QPushButton, "pushButton_cancel")
        
        # Status widgets
        self.progressBar_generation = self.generation_panel.findChild(QProgressBar, "progressBar_generation")
        self.textEdit_status = self.generation_panel.findChild(QTextEdit, "textEdit_status")
        
        # Set central widget
        self.setCentralWidget(self.generation_panel)
        
        # Populate project paths (read-only display)
        if self.lineEdit_project_root and self.project_root:
            self.lineEdit_project_root.setText(str(self.project_root))
        if self.lineEdit_audio_root and self.audio_root:
            self.lineEdit_audio_root.setText(str(self.audio_root))
        if self.lineEdit_asset_root and self.asset_root:
            self.lineEdit_asset_root.setText(str(self.asset_root))
        
        # Populate fare source
        if self.label_fare_source and self.fare_dataset:
            if self.fare_dataset.source_url:
                self.label_fare_source.setText(f"{self.fare_dataset.source_url} ({self.fare_dataset.cache_status})")
            else:
                self.label_fare_source.setText(f"Local data ({self.fare_dataset.cache_status})")
        
        # Populate route list
        self._populate_route_list()
        
        # Connect signals
        if self.lineEdit_route_search:
            self.lineEdit_route_search.textChanged.connect(self._on_route_search_changed)
        if self.listWidget_routes:
            self.listWidget_routes.currentItemChanged.connect(self._on_route_selection_changed)
        if self.listWidget_generation_queue:
            self.listWidget_generation_queue.itemSelectionChanged.connect(self._on_queue_selection_changed)
        if self.comboBox_bound:
            self.comboBox_bound.currentTextChanged.connect(self._on_variant_changed)
        if self.comboBox_route_type:
            self.comboBox_route_type.currentTextChanged.connect(self._on_variant_changed)
        if self.pushButton_add_to_list:
            self.pushButton_add_to_list.clicked.connect(self._on_add_to_list_clicked)
        if self.pushButton_remove_from_list:
            self.pushButton_remove_from_list.clicked.connect(self._on_remove_from_list_clicked)
        if self.pushButton_clear_list:
            self.pushButton_clear_list.clicked.connect(self._on_clear_list_clicked)
        if self.pushButton_human_review:
            self.pushButton_human_review.clicked.connect(self._on_human_review_clicked)
        if self.pushButton_generate:
            self.pushButton_generate.clicked.connect(self._on_generate_clicked)
        if self.pushButton_cancel:
            self.pushButton_cancel.clicked.connect(self._on_cancel_clicked)
        
        # Update window title
        self.setWindowTitle("KMB HOF Creator - Generation")
    
    def _populate_route_list(self):
        """Populate route list with available routes."""
        if not self.listWidget_routes or not self.dataset:
            return
        
        self.listWidget_routes.clear()
        for route in sorted(self.dataset.routes):
            item = QListWidgetItem(route)
            self.listWidget_routes.addItem(item)
    
    @Slot(str)
    def _on_route_search_changed(self, search_text: str):
        """Filter route list based on search text."""
        if not self.listWidget_routes:
            return
        
        search_lower = search_text.lower()
        for i in range(self.listWidget_routes.count()):
            item = self.listWidget_routes.item(i)
            if item:
                # Show item if search text matches
                matches = search_lower in item.text().lower()
                item.setHidden(not matches)
    
    @Slot(QListWidgetItem, QListWidgetItem)
    def _on_route_selection_changed(self, current: QListWidgetItem | None, previous: QListWidgetItem | None):
        """Handle route selection change - build RouteView and update preview."""
        if not current or not self.route_data_service or not self.dataset:
            self.current_route_view = None
            if self.textEdit_route_preview:
                self.textEdit_route_preview.clear()
            if self.pushButton_add_to_list:
                self.pushButton_add_to_list.setEnabled(False)
            return
        
        route_id = current.text()
        
        variants = self._route_variants(route_id)
        
        if not variants:
            if self.textEdit_route_preview:
                self.textEdit_route_preview.setPlainText(f"No sequences found for route {route_id}")
            if self.pushButton_add_to_list:
                self.pushButton_add_to_list.setEnabled(False)
            return
        
        selected_bound = self.comboBox_bound.currentText() if self.comboBox_bound else ""
        selected_type = self.comboBox_route_type.currentText() if self.comboBox_route_type else ""
        bounds = sorted({bound for bound, _ in variants})
        route_types = sorted({route_type for _, route_type in variants})
        self._set_combo_items(self.comboBox_bound, bounds)
        self._set_combo_items(self.comboBox_route_type, route_types)
        bound = selected_bound if selected_bound in bounds else bounds[0]
        route_type = selected_type if selected_type in route_types else route_types[0]
        if (bound, route_type) not in variants:
            bound, route_type = min(
                variants,
                key=lambda variant: (variant[1] != "正常", variant[0], variant[1]),
            )
            if self.comboBox_bound:
                self.comboBox_bound.setCurrentText(bound)
            if self.comboBox_route_type:
                self.comboBox_route_type.setCurrentText(route_type)
        selection = RouteSelection(route=route_id, bound=bound, route_type=route_type)
        
        try:
            self.current_route_view = self._apply_human_review(self.route_data_service.select(selection, self.fare_dataset, self.route_fare_list))
            
            # Update read-only preview
            if self.textEdit_route_preview:
                preview_text = f"Route: {self.current_route_view.selection.route}\n"
                preview_text += f"Bound: {self.current_route_view.selection.bound}\n"
                preview_text += f"Type: {self.current_route_view.selection.route_type}\n"
                
                if len(variants) > 1:
                    preview_text += f"\nOther variants available: "
                    other_variants = [f"{b}/{t}" for b, t in sorted(variants) if (b, t) != (bound, route_type)]
                    preview_text += ", ".join(other_variants)
                    preview_text += "\n"
                
                preview_text += f"\nStops: {len(self.current_route_view.stops)}\n"
                preview_text += self._review_preview(self.current_route_view)
                
                self.textEdit_route_preview.setPlainText(preview_text)
            
            # Enable Add to List button
            if self.pushButton_add_to_list:
                self.pushButton_add_to_list.setEnabled(True)
            
        except Exception as exc:
            if self.textEdit_route_preview:
                self.textEdit_route_preview.setPlainText(f"Error loading route: {exc}")
            if self.pushButton_add_to_list:
                self.pushButton_add_to_list.setEnabled(False)
            self.current_route_view = None

    @staticmethod
    def _set_combo_items(combo: QComboBox | None, values: list[str]) -> None:
        if combo is None:
            return
        combo.blockSignals(True)
        combo.clear()
        combo.addItems(values)
        combo.blockSignals(False)

    def _route_variants(self, route_id: str) -> set[tuple[str, str]]:
        if not self.dataset:
            return set()
        return {
            (seq.bound, seq.route_type)
            for seq in self.dataset.sequences
            if seq.route == route_id
        }

    @Slot(str)
    def _on_variant_changed(self, _value: str):
        """Rebuild the selected route view for the chosen variant."""
        if not self.listWidget_routes or not self.route_data_service:
            return
        
        current = self.listWidget_routes.currentItem()
        if not current:
            return
        
        route_id = current.text()
        
        # Get current selections from the combo boxes
        bound = self.comboBox_bound.currentText() if self.comboBox_bound else ""
        route_type = self.comboBox_route_type.currentText() if self.comboBox_route_type else ""
        
        if not bound or not route_type:
            return
        
        # Verify this is a valid variant
        variants = self._route_variants(route_id)
        if (bound, route_type) not in variants:
            return
        
        # Build the RouteView with the new selection
        selection = RouteSelection(route=route_id, bound=bound, route_type=route_type)
        
        try:
            self.current_route_view = self._apply_human_review(self.route_data_service.select(selection, self.fare_dataset, self.route_fare_list))
            
            # Update preview
            if self.textEdit_route_preview:
                preview_text = f"Route: {self.current_route_view.selection.route}\n"
                preview_text += f"Bound: {self.current_route_view.selection.bound}\n"
                preview_text += f"Type: {self.current_route_view.selection.route_type}\n"
                
                if len(variants) > 1:
                    preview_text += f"\nOther variants available: "
                    other_variants = [f"{b}/{t}" for b, t in sorted(variants) if (b, t) != (bound, route_type)]
                    preview_text += ", ".join(other_variants)
                    preview_text += "\n"
                
                preview_text += f"\nStops: {len(self.current_route_view.stops)}\n"
                preview_text += self._review_preview(self.current_route_view)
                
                self.textEdit_route_preview.setPlainText(preview_text)
            
            # Enable Add to List button
            if self.pushButton_add_to_list:
                self.pushButton_add_to_list.setEnabled(True)
                
        except Exception as exc:
            if self.textEdit_route_preview:
                self.textEdit_route_preview.setPlainText(f"Error loading route: {exc}")
            if self.pushButton_add_to_list:
                self.pushButton_add_to_list.setEnabled(False)
            self.current_route_view = None
    
    def refresh_current_route_view(self):
        """Refresh the current route view to reflect dataset changes.
        
        This should be called after any modifications to the dataset (e.g., after
        editing bus stops, termini, DDU, or route entries) to update the preview
        and route data without requiring the user to switch routes.
        """
        if not self.listWidget_routes:
            return
        
        current = self.listWidget_routes.currentItem()
        if current:
            # Store current selections to restore them
            selected_bound = self.comboBox_bound.currentText() if self.comboBox_bound else ""
            selected_type = self.comboBox_route_type.currentText() if self.comboBox_route_type else ""
            
            # Rebuild the route view with current selections
            self._on_route_selection_changed(current, None)
            
            # Restore selections if they're still valid
            if self.comboBox_bound and selected_bound:
                index = self.comboBox_bound.findText(selected_bound)
                if index >= 0:
                    self.comboBox_bound.setCurrentIndex(index)
            
            if self.comboBox_route_type and selected_type:
                index = self.comboBox_route_type.findText(selected_type)
                if index >= 0:
                    self.comboBox_route_type.setCurrentIndex(index)
    
    @Slot()
    def _on_add_to_list_clicked(self):
        """Add current route to generation queue."""
        if not self.current_route_view:
            return
        
        # Create display text for the queue item
        rv = self.current_route_view
        display_text = f"{rv.selection.route} - {rv.selection.bound} - Type {rv.selection.route_type} ({len(rv.stops)} stops)"
        
        # Check if already in queue
        if self.listWidget_generation_queue:
            for i in range(self.listWidget_generation_queue.count()):
                item = self.listWidget_generation_queue.item(i)
                if item and item.data(Qt.ItemDataRole.UserRole) == rv:
                    QMessageBox.information(
                        self,
                        "Already in Queue",
                        "This route is already in the generation queue."
                    )
                    return
            
            # Add to queue
            item = QListWidgetItem(display_text)
            item.setData(Qt.ItemDataRole.UserRole, rv)  # Store RouteView in item data
            self.listWidget_generation_queue.addItem(item)
            
            # Add to selected_route_views list
            self.selected_route_views.append(rv)
            
            # Enable queue management buttons
            if self.pushButton_clear_list:
                self.pushButton_clear_list.setEnabled(True)
            if self.pushButton_generate:
                self.pushButton_generate.setEnabled(True)
            
            # Show confirmation in status
            if self.textEdit_status:
                self.textEdit_status.append(f"Added to queue: {display_text}")
    
    @Slot()
    def _on_remove_from_list_clicked(self):
        """Remove selected items from generation queue."""
        if not self.listWidget_generation_queue:
            return
        
        selected_items = self.listWidget_generation_queue.selectedItems()
        if not selected_items:
            return
        
        for item in selected_items:
            rv = item.data(Qt.ItemDataRole.UserRole)
            if rv in self.selected_route_views:
                self.selected_route_views.remove(rv)
            row = self.listWidget_generation_queue.row(item)
            self.listWidget_generation_queue.takeItem(row)
        
        # Update button states
        self._update_queue_buttons()
    
    @Slot()
    def _on_clear_list_clicked(self):
        """Clear all items from generation queue."""
        if not self.listWidget_generation_queue:
            return
        
        reply = QMessageBox.question(
            self,
            "Clear Queue",
            "Are you sure you want to clear all routes from the generation queue?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        
        if reply == QMessageBox.StandardButton.Yes:
            self.listWidget_generation_queue.clear()
            self.selected_route_views = []
            self._update_queue_buttons()
            
            if self.textEdit_status:
                self.textEdit_status.append("Generation queue cleared")
    
    @Slot()
    def _on_queue_selection_changed(self):
        """Handle queue selection change."""
        if not self.listWidget_generation_queue:
            return
        
        has_selection = len(self.listWidget_generation_queue.selectedItems()) > 0
        if self.pushButton_remove_from_list:
            self.pushButton_remove_from_list.setEnabled(has_selection)
    
    def _update_queue_buttons(self):
        """Update queue button states based on queue contents."""
        has_items = self.listWidget_generation_queue and self.listWidget_generation_queue.count() > 0
        
        if self.pushButton_clear_list:
            self.pushButton_clear_list.setEnabled(has_items)
        if self.pushButton_generate:
            self.pushButton_generate.setEnabled(has_items)
        if self.pushButton_remove_from_list:
            self.pushButton_remove_from_list.setEnabled(False)  # Only enabled when items selected
    
    def _load_human_reviews(self) -> bool:
        if not self.project_root:
            return True
        path = self.project_root / "human-review.json"
        try:
            document = review.load_reviews(path)
        except (review.ReviewError, OSError) as error:
            self._review_load_error = str(error)
            QMessageBox.critical(self, "Human review load error",
                f"Could not load {path}:\n\n{error}\n\nThe file and current review data were preserved. Repair the file before saving or generating.")
            return False
        self.human_review = document
        self._review_load_error = ""
        return True

    def _apply_human_review(self, view):
        if self.human_review is None or self._review_load_error:
            return view
        return review.apply_reviews((view,), self.human_review,
            (self.workbook_metadata or {}).get("sha256", ""), self.fare_dataset, self.route_fare_list)[0]

    @staticmethod
    def _review_preview(view):
        effective = view.fare_review
        if effective is None:
            return ""
        state = "Stale (not applied)" if effective.stale else "Manually corrected" if effective.applied else "Automatic / unresolved"
        full = effective.full_fare if effective.applied else effective.automatic_full_fare
        text = f"\nHuman review: {state}\nEffective full fare: {full if full is not None else 'Unknown'}\n"
        for boundary in view.section_boundaries:
            text += f"Section {boundary.sect_id}: {boundary.fare_amount}\n"
        if effective.review.note:
            text += f"Note: {effective.review.note}\n"
        return text

    @Slot()
    def _on_human_review_clicked(self):
        if self._generation_running:
            return
        if not self.project_root:
            QMessageBox.warning(self, "No Project", "Select a project folder first.")
            return
        if self._review_load_error and not self._load_human_reviews():
            return
        views = list(self.selected_route_views)
        if self.current_route_view and all(v.selection != self.current_route_view.selection for v in views):
            views.append(self.current_route_view)
        if not views:
            QMessageBox.warning(self, "No Route", "Select a route or add routes to the generation queue first.")
            return
        try:
            dialog = FareReviewDialog(views, self.human_review or review.ReviewDocument(),
                (self.workbook_metadata or {}).get("sha256", ""), self.project_root,
                self.fare_dataset, self.route_fare_list, self)
            if not dialog.exec():
                return
            self.human_review = dialog.document
            refreshed = {v.selection: v for v in dialog.reviewed_views}
            self.selected_route_views = [refreshed[v.selection] for v in self.selected_route_views]
            if self.current_route_view:
                self.current_route_view = refreshed[self.current_route_view.selection]
                if self.textEdit_route_preview:
                    v = self.current_route_view
                    self.textEdit_route_preview.setPlainText(
                        f"Route: {v.selection.route}\nBound: {v.selection.bound}\nType: {v.selection.route_type}\nStops: {len(v.stops)}\n" + self._review_preview(v))
            if self.listWidget_generation_queue:
                for index in range(self.listWidget_generation_queue.count()):
                    item = self.listWidget_generation_queue.item(index)
                    old_view = item.data(Qt.ItemDataRole.UserRole)
                    item.setData(Qt.ItemDataRole.UserRole, refreshed[old_view.selection])
            if self.textEdit_status:
                self.textEdit_status.append("Human corrections saved. Generate to update output files.")
            if dialog.regenerate_requested:
                self._on_generate_clicked()
        except (review.ReviewError, OSError, ValueError) as error:
            QMessageBox.critical(self, "Human review error", str(error))

    def _get_enabled_families(self) -> frozenset[str]:
        """Get set of enabled family names from checkboxes."""
        families = set()
        
        family_checkboxes = {
            "audio": self.checkBox_audio,
            "led8": self.checkBox_led8,
            "led6": self.checkBox_led6,
            "dpip_8word": self.checkBox_dpip_8word,
            "dpip_3stop": self.checkBox_dpip_3stop,
            "dpip_5stop": self.checkBox_dpip_5stop,
            "dpip_long_route": self.checkBox_dpip_long_route,
            "dpip_long_color": self.checkBox_dpip_long_color,
            "dpip_long_dot": self.checkBox_dpip_long_dot,
            "dpip_long_stop_list": self.checkBox_dpip_long_stop_list,
            "hof": self.checkBox_hof,
        }
        
        for family_name, checkbox in family_checkboxes.items():
            if checkbox and checkbox.isChecked():
                families.add(family_name)
        
        return frozenset(families)
    
    @Slot()
    def _on_generate_clicked(self):
        """Handle Generate button click."""
        if self._generation_running:
            return
        if self._review_load_error:
            QMessageBox.warning(self, "Human review load error", self._review_load_error)
            return
        routes_to_generate = self.selected_route_views or ([self.current_route_view] if self.current_route_view else [])
        
        if not routes_to_generate:
            QMessageBox.warning(
                self,
                "No Routes in Queue",
                "Please add at least one route to the generation queue first."
            )
            return
        
        if not self.project_root or not self.audio_root or not self.asset_root:
            QMessageBox.warning(
                self,
                "No Project",
                "Project paths not configured."
            )
            return
        
        # Get enabled families
        families = self._get_enabled_families()
        
        if not families:
            QMessageBox.warning(
                self,
                "No Families",
                "Please enable at least one family."
            )
            return
        
        # Get display system (saved from welcome screen)
        display_system = self.display_system
        
        # Disable generate, enable cancel
        if self.pushButton_generate:
            self.pushButton_generate.setEnabled(False)
        if self.pushButton_cancel:
            self.pushButton_cancel.setEnabled(True)
        
        # Clear status
        if self.textEdit_status:
            self.textEdit_status.clear()
            if len(routes_to_generate) > 1:
                route_names = ', '.join([rv.selection.route for rv in routes_to_generate])
                self.textEdit_status.append(f"Starting generation for {len(routes_to_generate)} routes: {route_names}...")
            else:
                self.textEdit_status.append(f"Starting generation for route {routes_to_generate[0].selection.route}...")
            self.textEdit_status.append(f"Enabled families: {', '.join(sorted(families))}")
        
        # Start generation
        options = GenerationOptions(
            display_system=display_system,  # type: ignore
            families=families,
            audio_root=self.audio_root,
            asset_root=self.asset_root,
            project_root=self.project_root,
            reviewed_hof_values={},
            human_review=self.human_review,
        )
        
        # Create workbook metadata dict
        workbook_metadata = self.workbook_metadata or {
            "source_id": "local",
            "sha256": "",
            "cache_status": self.workbook_cache_status
        }
        
        self._dispatch_generation(tuple(routes_to_generate), self.fare_dataset,
                                  options, workbook_metadata, self.route_fare_list)

    def _dispatch_generation(self, views, fare_dataset, options, metadata, route_fare_list, legacy_retry=False):
        from .workers import GenerationMultiWorker
        self._generation_running = True
        if self.pushButton_generate:
            self.pushButton_generate.setEnabled(False)
        if self.pushButton_cancel:
            self.pushButton_cancel.setEnabled(True)
        if self.pushButton_human_review:
            self.pushButton_human_review.setEnabled(False)
        if len(views) > 1:
            worker = GenerationMultiWorker(tuple(views), fare_dataset, options, metadata,
                route_fare_list=route_fare_list, legacy_retry=legacy_retry)
        else:
            worker = GenerationWorker(views[0], fare_dataset, options, metadata,
                build_hof="hof" in options.families, route_fare_list=route_fare_list,
                legacy_retry=legacy_retry)
        worker.signals.progress.connect(self._on_generation_progress)
        worker.signals.finished.connect(self._on_generation_finished)
        worker.signals.error.connect(self._on_generation_error)
        self.active_workers.append(worker)
        self.thread_pool.start(worker)
    
    @Slot()
    def _on_cancel_clicked(self):
        """Handle Cancel button click."""
        self.cancel_all_workers()
        self._generation_running = False
        if self.pushButton_human_review:
            self.pushButton_human_review.setEnabled(True)
        if self.textEdit_status:
            self.textEdit_status.append("Generation cancelled by user.")
        if self.pushButton_generate:
            self.pushButton_generate.setEnabled(True)
        if self.pushButton_cancel:
            self.pushButton_cancel.setEnabled(False)
    
    @Slot(int, int, str)
    def _on_generation_progress(self, current: int, total: int, message: str):
        """Handle generation progress update."""
        self.statusBar().showMessage(f"{message} ({current}/{total})")
        if self.progressBar_generation:
            self.progressBar_generation.setMaximum(total)
            self.progressBar_generation.setValue(current)
        if self.textEdit_status:
            self.textEdit_status.append(f"[{current}/{total}] {message}")
    
    @Slot(object)
    def _on_generation_finished(self, result: GenerationWorkerResult):
        """Handle generation completion."""
        report = result.report
        self._generation_running = False
        if self.pushButton_human_review:
            self.pushButton_human_review.setEnabled(True)
        
        # Re-enable controls
        if self.pushButton_generate:
            self.pushButton_generate.setEnabled(True)
        if self.pushButton_cancel:
            self.pushButton_cancel.setEnabled(False)
        
        # Keep legacy nonfare review, with at most one asynchronous retry.
        unresolved = result.unresolved_hof.unresolved if result.unresolved_hof else ()
        views = result.route_views or ((result.route_view,) if result.route_view else ())
        if any(v.fare_review is not None and v.fare_review.applied for v in views):
            # The generic legacy dialog cannot apply per-occurrence fares.
            unresolved = tuple(f for f in unresolved if f.field_name != "section_fare")
            if any(v.fare_review is not None and v.fare_review.applied
                   and v.fare_review.full_fare is None for v in views):
                # An intentional unknown must not become the legacy suggested 0.
                unresolved = tuple(f for f in unresolved if f.field_name != "full_fare")
        if unresolved and not result.legacy_retry:
            dialog = UnresolvedReviewDialog(unresolved, self)
            if not dialog.exec():
                if self.textEdit_status:
                    self.textEdit_status.append("Generation review cancelled; existing outputs were not regenerated.")
                self.statusBar().showMessage("Review cancelled by user")
                return
            reviewed_values = dialog.get_reviewed_values()
            if reviewed_values and views and result.options:
                reviewed_options = replace(result.options, reviewed_hof_values={
                    **dict(result.options.reviewed_hof_values), **reviewed_values})
                if self.textEdit_status:
                    self.textEdit_status.append("Regenerating with reviewed HOF fields...")
                self._dispatch_generation(views, result.fare_dataset, reviewed_options,
                    result.workbook_metadata or {}, result.route_fare_list, legacy_retry=True)
                return
        elif unresolved and self.textEdit_status:
            self.textEdit_status.append("Some legacy HOF fields remain unresolved after review; see output warnings.")
        
        # Show completion summary
        complete_count = sum(1 for item in report.items if item.status == "complete")
        partial_count = sum(1 for item in report.items if item.status == "partial")
        failed_count = sum(1 for item in report.items if item.status == "failed")
        warning_count = sum(len(item.warnings) for item in report.items)
        
        # Identify project-level outputs
        hof_files = []
        db_files = []
        if self.project_root:
            # Look for HOF files in project root
            for hof_path in self.project_root.glob("**/*.hof"):
                hof_files.append(hof_path.name)
            # Look for database files
            for db_path in self.project_root.glob("**/*.db"):
                db_files.append(db_path.name)
        
        if self.textEdit_status:
            self.textEdit_status.append("")
            self.textEdit_status.append("=" * 50)
            self.textEdit_status.append("Generation Complete!")
            self.textEdit_status.append(f"Total items: {len(report.items)}")
            self.textEdit_status.append(f"Complete: {complete_count}")
            if partial_count:
                self.textEdit_status.append(f"Partial: {partial_count}")
            if failed_count:
                self.textEdit_status.append(f"Failed: {failed_count}")
            if warning_count:
                self.textEdit_status.append(f"Total warnings: {warning_count}")
            
            # Show project-level outputs
            if self.project_root:
                self.textEdit_status.append("")
                self.textEdit_status.append(f"Project root: {self.project_root}")
                if hof_files:
                    self.textEdit_status.append(f"HOF files: {', '.join(hof_files)}")
                if db_files:
                    self.textEdit_status.append(f"Database files: {', '.join(db_files)}")
                if self.audio_root and self.audio_root.exists():
                    audio_count = len(list(self.audio_root.glob("*.mp3")))
                    self.textEdit_status.append(f"Audio root: {self.audio_root} ({audio_count} files)")
                if self.asset_root and self.asset_root.exists():
                    asset_dirs = [d.name for d in self.asset_root.iterdir() if d.is_dir()]
                    self.textEdit_status.append(f"Asset root: {self.asset_root} ({', '.join(asset_dirs) if asset_dirs else 'empty'})")
            
            self.textEdit_status.append(f"Manifest: {report.manifest_path}")
            self.textEdit_status.append("=" * 50)
        
        message_parts = [
            f"Total items: {len(report.items)}",
            f"Complete: {complete_count}",
        ]
        if warning_count:
            message_parts.append(f"Warnings: {warning_count}")
        if hof_files:
            message_parts.append(f"HOF: {', '.join(hof_files)}")
        
        QMessageBox.information(
            self,
            "Generation Complete",
            f"Generation finished:\n\n" + "\n".join(message_parts) + f"\n\nManifest: {report.manifest_path}"
        )
        
        self.statusBar().showMessage(f"Generation complete: {report.manifest_path}")
    
    @Slot(Exception)
    def _on_generation_error(self, error: Exception):
        """Handle generation error."""
        self._generation_running = False
        if self.pushButton_human_review:
            self.pushButton_human_review.setEnabled(True)
        # Re-enable controls
        if self.pushButton_generate:
            self.pushButton_generate.setEnabled(True)
        if self.pushButton_cancel:
            self.pushButton_cancel.setEnabled(False)
        
        error_msg = str(error)
        if self.textEdit_status:
            self.textEdit_status.append(f"\nERROR: {error_msg}")
        
        self.statusBar().showMessage(f"Generation error: {error_msg}")
        QMessageBox.critical(
            self,
            "Generation Error",
            f"Generation failed:\n\n{error_msg}"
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
