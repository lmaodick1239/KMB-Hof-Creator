"""Background workers for data fetching and generation.

QRunnable workers that emit progress signals and can be cancelled.
"""

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any, Literal
from urllib.error import URLError

from PySide6.QtCore import QObject, QRunnable, Signal, Slot

from ..kmb_hof.fare_data import FareDataError, fetch_json_bus, fetch_route_fare_list
from ..kmb_hof.generation import GenerationReport, run_generation, run_generation_multi
from ..kmb_hof.hof_builder import UnresolvedHOFResult, build_hof_from_route
from ..kmb_hof.human_review import apply_reviews
from ..kmb_hof.models import Dataset, FareDataset, GenerationOptions, RouteFareList, RouteView
from ..kmb_hof.workbook import CacheMetadata, WorkbookParseResult, fetch_workbook


class WorkerSignals(QObject):
    """Signals for worker progress and completion."""
    
    # Progress: (current, total, message)
    progress = Signal(int, int, str)
    
    # Completion: result object
    finished = Signal(object)
    
    # Error: exception object
    error = Signal(Exception)
    
    # Cancellation acknowledged
    cancelled = Signal()


@dataclass
class FetchWorkbookResult:
    """Result from workbook fetching."""
    dataset: Dataset
    metadata: CacheMetadata
    cache_status: str


@dataclass
class FetchFareResult:
    """Result from fare data fetching."""
    fare_dataset: FareDataset
    route_fare_list: RouteFareList | None = None


@dataclass
class GenerationWorkerResult:
    """Result from generation worker."""
    report: GenerationReport
    unresolved_hof: UnresolvedHOFResult | None
    route_view: RouteView | None = None
    route_views: tuple[RouteView, ...] = ()
    fare_dataset: FareDataset | None = None
    options: GenerationOptions | None = None
    workbook_metadata: dict[str, Any] | None = None
    route_fare_list: RouteFareList | None = None
    legacy_retry: bool = False


class FetchWorkbookWorker(QRunnable):
    """Background worker for fetching workbook data."""
    
    def __init__(self, sheets_id: str):
        super().__init__()
        self.sheets_id = sheets_id
        self.signals = WorkerSignals()
        self._is_cancelled = False
    
    def cancel(self):
        """Request cancellation."""
        self._is_cancelled = True
    
    @Slot()
    def run(self):
        """Execute workbook fetch."""
        try:
            if self._is_cancelled:
                self.signals.cancelled.emit()
                return
            
            self.signals.progress.emit(0, 2, "Fetching workbook data...")
            
            # Fetch workbook
            parse_result = fetch_workbook(self.sheets_id)
            
            if self._is_cancelled:
                self.signals.cancelled.emit()
                return
            
            self.signals.progress.emit(1, 2, f"Loaded {len(parse_result.dataset.routes)} routes")
            
            result = FetchWorkbookResult(
                dataset=parse_result.dataset,
                metadata=parse_result.metadata,
                cache_status=parse_result.cache_status
            )
            
            self.signals.progress.emit(2, 2, "Workbook fetch complete")
            self.signals.finished.emit(result)
            
        except Exception as e:
            self.signals.error.emit(e)


class FetchFareWorker(QRunnable):
    """Background worker for fetching fare data."""
    
    def __init__(self):
        super().__init__()
        self.signals = WorkerSignals()
        self._is_cancelled = False
    
    def cancel(self):
        """Request cancellation."""
        self._is_cancelled = True
    
    @Slot()
    def run(self):
        """Execute fare data fetch."""
        try:
            if self._is_cancelled:
                self.signals.cancelled.emit()
                return
            
            self.signals.progress.emit(0, 2, "Fetching fare data...")
            
            # Fetch fare data
            fare_dataset = fetch_json_bus()
            try:
                route_fare_list = fetch_route_fare_list()
            except (FareDataError, URLError, json.JSONDecodeError, UnicodeDecodeError):
                route_fare_list = None
            
            if self._is_cancelled:
                self.signals.cancelled.emit()
                return
            
            self.signals.progress.emit(1, 2, f"Loaded {len(fare_dataset.routes)} route fares")
            
            result = FetchFareResult(fare_dataset=fare_dataset, route_fare_list=route_fare_list)
            
            self.signals.progress.emit(2, 2, "Fare fetch complete")
            self.signals.finished.emit(result)
            
        except Exception as e:
            self.signals.error.emit(e)


class GenerationWorker(QRunnable):
    """Background worker for HOF generation."""
    
    def __init__(
        self,
        route_view: RouteView,
        fare_dataset: FareDataset | None,
        options: GenerationOptions,
        workbook_metadata: dict[str, Any],
        build_hof: bool = False,
        route_fare_list: RouteFareList | None = None,
        legacy_retry: bool = False,
    ):
        super().__init__()
        self.route_view = route_view
        self.fare_dataset = fare_dataset
        self.options = options
        self.workbook_metadata = workbook_metadata
        self.build_hof = build_hof
        self.legacy_retry = legacy_retry
        self.route_fare_list = route_fare_list
        self.signals = WorkerSignals()
        self._is_cancelled = False
    
    def cancel(self):
        """Request cancellation."""
        self._is_cancelled = True
    
    @Slot()
    def run(self):
        """Execute generation."""
        try:
            if self._is_cancelled:
                self.signals.cancelled.emit()
                return

            # Preliminary validation must see the same fares as generation.
            route_view = self.route_view
            if self.options.human_review is not None:
                route_view = apply_reviews((route_view,), self.options.human_review,
                    self.workbook_metadata.get("sha256", ""), self.fare_dataset,
                    self.route_fare_list)[0]
            # Step 1: Build HOF if requested
            unresolved_hof = None
            if self.build_hof:
                self.signals.progress.emit(0, 0, "Building HOF structure...")
                unresolved_hof = build_hof_from_route(
                    route_view=route_view,
                    fare_dataset=self.fare_dataset,
                    display_system=self.options.display_system,
                    audio_root=self.options.audio_root,
                    route_fare_list=self.route_fare_list,
                    **({"reviewed_hof_values": dict(self.options.reviewed_hof_values)}
                       if self.options.reviewed_hof_values else {}),
                )
                
                if self._is_cancelled:
                    self.signals.cancelled.emit()
                    return
            
            # Step 2: Run generation
            self.signals.progress.emit(0, 0, "Preparing asset generation...")
            
            report = run_generation(
                route_view,
                self.fare_dataset,
                self.options,
                self.workbook_metadata,
                route_fare_list=self.route_fare_list,
                progress_callback=self.signals.progress.emit,
            )
            
            if self._is_cancelled:
                self.signals.cancelled.emit()
                return
            
            result = GenerationWorkerResult(
                report=report,
                unresolved_hof=unresolved_hof,
                route_view=route_view,
                legacy_retry=self.legacy_retry,
                fare_dataset=self.fare_dataset,
                options=self.options,
                workbook_metadata=self.workbook_metadata,
                route_fare_list=self.route_fare_list,
            )
            
            self.signals.finished.emit(result)
            
        except Exception as e:
            self.signals.error.emit(e)



class GenerationMultiWorker(QRunnable):
    """Background worker for HOF generation with multiple routes."""
    
    def __init__(
        self,
        route_views: tuple[RouteView, ...],
        fare_dataset: FareDataset | None,
        options: GenerationOptions,
        workbook_metadata: dict[str, Any],
        route_fare_list: RouteFareList | None = None,
        legacy_retry: bool = False,
    ):
        super().__init__()
        self.route_views = route_views
        self.legacy_retry = legacy_retry
        self.fare_dataset = fare_dataset
        self.options = options
        self.workbook_metadata = workbook_metadata
        self.route_fare_list = route_fare_list
        self.signals = WorkerSignals()
        self._is_cancelled = False
    
    def cancel(self):
        """Request cancellation."""
        self._is_cancelled = True
    
    @Slot()
    def run(self):
        """Execute generation for multiple routes."""
        try:
            if self._is_cancelled:
                self.signals.cancelled.emit()
                return

            # Step 1: Run generation
            self.signals.progress.emit(0, 0, f"Preparing assets for {len(self.route_views)} routes...")
            
            report = run_generation_multi(
                self.route_views,
                self.fare_dataset,
                self.options,
                self.workbook_metadata,
                route_fare_list=self.route_fare_list,
                progress_callback=self.signals.progress.emit,
            )
            
            if self._is_cancelled:
                self.signals.cancelled.emit()
                return
            
            result = GenerationWorkerResult(
                report=report,
                unresolved_hof=None,  # Multi-route doesn't use HOF builder yet
                route_views=self.route_views,
                legacy_retry=self.legacy_retry,
                fare_dataset=self.fare_dataset,
                options=self.options,
                workbook_metadata=self.workbook_metadata,
                route_fare_list=self.route_fare_list,
            )
            
            self.signals.finished.emit(result)
            
        except Exception as e:
            self.signals.error.emit(e)
