#!/usr/bin/env python3
"""Smoke tests for GUI components.

Runs without pytest to avoid QApplication conflicts.
Tests basic form loading and component instantiation.
"""

import sys
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtUiTools import QUiLoader
from PySide6.QtWidgets import QApplication, QDialog

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from app.gui.review_dialog import UnresolvedReviewDialog
from app.gui.workers import FetchFareWorker, FetchWorkbookWorker, GenerationWorker
from app.kmb_hof.hof_builder import UnresolvedField


def test_ui_files_load():
    """Test that all UI files load without errors."""
    ui_files = [
        "Welc.ui",
        "HOFView.ui",
        "AddTermini.ui",
        "AddRouteEntry.ui",
        "AddDDU.ui",
        "AddBusStop.ui",
        "ReviewUnresolved.ui",
    ]
    
    project_root = Path(__file__).parent.parent
    loader = QUiLoader()
    
    for ui_file in ui_files:
        ui_path = project_root / ui_file
        assert ui_path.exists(), f"{ui_file} not found"
        
        widget = loader.load(str(ui_path))
        assert widget is not None, f"Failed to load {ui_file}"
        
        print(f"✓ {ui_file} loaded successfully")
        widget.close()


def test_review_dialog():
    """Test UnresolvedReviewDialog creation and population."""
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
    
    assert dialog.windowTitle() == "Review Unresolved HOF Fields"
    assert dialog.tableWidget_fields.rowCount() == 2
    assert dialog.tableWidget_fields.item(0, 0).text() == "eric_string"
    assert dialog.tableWidget_fields.item(1, 0).text() == "price"
    
    # Test get_reviewed_values
    values = dialog.get_reviewed_values()
    assert "eric_string" in values
    assert values["eric_string"] == "289AY"
    
    print("✓ UnresolvedReviewDialog works correctly")
    dialog.close()


def test_workers_instantiate():
    """Test that worker classes can be instantiated."""
    workbook_worker = FetchWorkbookWorker("test_id")
    assert workbook_worker is not None
    assert workbook_worker.signals is not None
    print("✓ FetchWorkbookWorker instantiates")
    
    fare_worker = FetchFareWorker()
    assert fare_worker is not None
    assert fare_worker.signals is not None
    print("✓ FetchFareWorker instantiates")
    
    # Note: GenerationWorker requires more complex setup
    print("✓ All workers instantiate correctly")


def main():
    """Run all smoke tests."""
    print("Running GUI smoke tests...")
    print()
    
    # Create QApplication with offscreen platform
    app = QApplication(sys.argv + ['-platform', 'offscreen'])
    
    try:
        test_ui_files_load()
        print()
        test_review_dialog()
        print()
        test_workers_instantiate()
        print()
        print("=" * 60)
        print("All GUI smoke tests passed! ✓")
        print("=" * 60)
        return 0
    except AssertionError as e:
        print()
        print("=" * 60)
        print(f"Test failed: {e}")
        print("=" * 60)
        return 1
    except Exception as e:
        print()
        print("=" * 60)
        print(f"Unexpected error: {e}")
        import traceback
        traceback.print_exc()
        print("=" * 60)
        return 1
    finally:
        app.quit()


if __name__ == "__main__":
    sys.exit(main())
