"""Main window for KMB HOF Creator GUI application.

Loads existing .ui forms and wires them to the generation workflow with
background workers, progress tracking, and unresolved field review.
"""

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
from ..kmb_hof.models import Dataset, GenerationOptions, RouteSelection, RouteView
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
        self.current_route_view: RouteView | None = None
        self.route_data_service: RouteDataService | None = None
        self.project_root: Path | None = None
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
        self.lineEdit_route_search: QLineEdit | None = None
        self.listWidget_routes: QListWidget | None = None
        self.textEdit_route_preview: QTextEdit | None = None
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
        self.welcome_widget = loader.load(str(ui_file), self)
        
        # Get widgets from welcome screen using proper Qt types
        self.comboBox_type = self.welcome_widget.findChild(QComboBox, "comboBox_type")
        pushButton_new = self.welcome_widget.findChild(QPushButton, "pushButton_4")
        pushButton_import = self.welcome_widget.findChild(QPushButton, "pushButton_3")
        pushButton_open_db = self.welcome_widget.findChild(QPushButton, "pushButton_2")
        pushButton_open_hof = self.welcome_widget.findChild(QPushButton, "pushButton")
        
        # Set central widget
        if self.welcome_widget.centralWidget():
            self.setCentralWidget(self.welcome_widget.centralWidget())
        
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
        # Save display system from welcome screen immediately
        if self.comboBox_type:
            self.display_system = self.comboBox_type.currentText()
        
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
        self.lineEdit_route_search = self.generation_panel.findChild(QLineEdit, "lineEdit_route_search")
        self.listWidget_routes = self.generation_panel.findChild(QListWidget, "listWidget_routes")
        self.textEdit_route_preview = self.generation_panel.findChild(QTextEdit, "textEdit_route_preview")
        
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
        
        # Populate route list
        self._populate_route_list()
        
        # Connect signals
        if self.lineEdit_route_search:
            self.lineEdit_route_search.textChanged.connect(self._on_route_search_changed)
        if self.listWidget_routes:
            self.listWidget_routes.currentItemChanged.connect(self._on_route_selection_changed)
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
            if self.pushButton_generate:
                self.pushButton_generate.setEnabled(False)
            return
        
        route_id = current.text()
        
        # Find all unique bound/route_type combinations for this route
        variants = set()
        for seq in self.dataset.sequences:
            if seq.route == route_id:
                variants.add((seq.bound, seq.route_type))
        
        if not variants:
            if self.textEdit_route_preview:
                self.textEdit_route_preview.setPlainText(f"No sequences found for route {route_id}")
            if self.pushButton_generate:
                self.pushButton_generate.setEnabled(False)
            return
        
        # Sort variants: prefer O (outbound) before I (inbound), then by route_type
        sorted_variants = sorted(variants, key=lambda x: (x[0] != "O", x[0], x[1]))
        
        # Use the first variant (typically O/1)
        bound, route_type = sorted_variants[0]
        selection = RouteSelection(route=route_id, bound=bound, route_type=route_type)
        
        try:
            self.current_route_view = self.route_data_service.select(selection, self.fare_dataset)
            
            # Update read-only preview
            if self.textEdit_route_preview:
                preview_text = f"Route: {self.current_route_view.selection.route}\n"
                preview_text += f"Bound: {self.current_route_view.selection.bound} ({'Outbound' if bound == 'O' else 'Inbound'})\n"
                preview_text += f"Type: {self.current_route_view.selection.route_type}\n"
                
                if len(sorted_variants) > 1:
                    preview_text += f"\nOther variants available: "
                    other_variants = [f"{b}/{t}" for b, t in sorted_variants[1:]]
                    preview_text += ", ".join(other_variants)
                    preview_text += "\n"
                
                preview_text += f"\nStops: {len(self.current_route_view.stops)}\n"
                preview_text += f"Sequences: {len(self.current_route_view.sequences)}\n"
                preview_text += f"Section boundaries: {len(self.current_route_view.section_boundaries)}\n"
                
                # Display stop list with section boundaries
                preview_text += "\n" + "=" * 50 + "\n"
                preview_text += "STOP LIST\n"
                preview_text += "=" * 50 + "\n\n"
                
                # Build a map of sequence -> stop for quick lookup
                seq_to_stop = {}
                for seq in self.current_route_view.sequences:
                    if seq.record_kind == "stop":
                        # Find the stop record
                        stop = next((s for s in self.current_route_view.stops if s.stop_id == seq.stop_id), None)
                        if stop:
                            seq_to_stop[seq.sequence] = stop
                
                # Build a map of next_stop_seq -> section boundary for insertion
                section_before = {}
                for section in self.current_route_view.section_boundaries:
                    if section.next_stop_seq:
                        section_before[section.next_stop_seq] = section
                
                # Generate stop list with section markers
                for seq in sorted(self.current_route_view.sequences, key=lambda s: s.sequence):
                    if seq.record_kind == "stop":
                        # Check if we need to insert a section marker before this stop
                        if seq.sequence in section_before:
                            section = section_before[seq.sequence]
                            preview_text += f"━━━ SECTION: {section.fare_amount} ━━━\n\n"
                        
                        # Display stop
                        stop = seq_to_stop.get(seq.sequence)
                        if stop:
                            preview_text += f"[{seq.sequence}] {stop.name_en}\n"
                            if stop.name_tc:
                                preview_text += f"     {stop.name_tc}\n"
                
                self.textEdit_route_preview.setPlainText(preview_text)
            
            # Enable generate button
            if self.pushButton_generate:
                self.pushButton_generate.setEnabled(True)
                
        except Exception as e:
            if self.textEdit_route_preview:
                self.textEdit_route_preview.setPlainText(f"Error selecting route: {str(e)}")
            self.current_route_view = None
            if self.pushButton_generate:
                self.pushButton_generate.setEnabled(False)
    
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
        }
        
        for family_name, checkbox in family_checkboxes.items():
            if checkbox and checkbox.isChecked():
                families.add(family_name)
        
        return frozenset(families)
    
    @Slot()
    def _on_generate_clicked(self):
        """Handle Generate button click."""
        if not self.current_route_view:
            QMessageBox.warning(
                self,
                "No Route Selected",
                "Please select a route first."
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
            self.textEdit_status.append(f"Starting generation for route {self.current_route_view.selection.route}...")
            self.textEdit_status.append(f"Enabled families: {', '.join(sorted(families))}")
        
        # Start generation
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
        
        worker = GenerationWorker(
            self.current_route_view,
            self.fare_dataset,
            options,
            workbook_metadata,
            build_hof=True
        )
        worker.signals.progress.connect(self._on_generation_progress)
        worker.signals.finished.connect(self._on_generation_finished)
        worker.signals.error.connect(self._on_generation_error)
        
        self.active_workers.append(worker)
        self.thread_pool.start(worker)
    
    @Slot()
    def _on_cancel_clicked(self):
        """Handle Cancel button click."""
        self.cancel_all_workers()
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
        
        # Re-enable controls
        if self.pushButton_generate:
            self.pushButton_generate.setEnabled(True)
        if self.pushButton_cancel:
            self.pushButton_cancel.setEnabled(False)
        
        # Show unresolved fields dialog if needed
        if result.unresolved_hof and result.unresolved_hof.unresolved:
            dialog = UnresolvedReviewDialog(result.unresolved_hof.unresolved, self)
            
            if not dialog.exec():
                if self.textEdit_status:
                    self.textEdit_status.append("Generation cancelled - unresolved fields not provided.")
                self.statusBar().showMessage("Generation cancelled by user")
                return
            
            reviewed_values = dialog.get_reviewed_values()
            if self.textEdit_status:
                self.textEdit_status.append(f"Resolved {len(reviewed_values)} HOF fields (not saved).")
        
        # Show completion summary
        complete_count = sum(1 for item in report.items if item.status == "complete")
        partial_count = sum(1 for item in report.items if item.status == "partial")
        failed_count = sum(1 for item in report.items if item.status == "failed")
        warning_count = sum(len(item.warnings) for item in report.items)
        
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
            self.textEdit_status.append(f"Manifest: {report.manifest_path}")
            self.textEdit_status.append("=" * 50)
        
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
