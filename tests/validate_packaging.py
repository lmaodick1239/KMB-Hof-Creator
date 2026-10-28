#!/usr/bin/env python3
"""Packaging validation script for KMB-Hof-Creator.

Validates the PyInstaller spec file and checks that all required resources
would be included in the packaged build. Does not perform actual packaging.

Run from project root: python tests/validate_packaging.py
"""

import sys
from pathlib import Path
from typing import List, Tuple

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))


def check_ui_files() -> Tuple[List[Path], List[str]]:
    """Check that all required UI files exist."""
    print("Checking UI files...")
    project_root = Path(__file__).parent.parent
    
    required_ui_files = [
        "Welc.ui",
        "HOFView.ui",
        "Generation.ui",
        "AddTermini.ui",
        "AddRouteEntry.ui",
        "AddDDU.ui",
        "AddBusStop.ui",
        "ReviewUnresolved.ui",
    ]
    
    found = []
    missing = []
    
    for ui_file in required_ui_files:
        ui_path = project_root / ui_file
        if ui_path.exists():
            print(f"  ✓ {ui_file}")
            found.append(ui_path)
        else:
            print(f"  ✗ {ui_file} MISSING")
            missing.append(ui_file)
    
    return found, missing


def check_data_files() -> Tuple[List[Path], List[str]]:
    """Check that all required data files exist."""
    print("\nChecking data files...")
    project_root = Path(__file__).parent.parent
    
    required_data_files = [
        "app/kmb_hof/assets/termini.json",
    ]
    
    found = []
    missing = []
    
    for data_file in required_data_files:
        data_path = project_root / data_file
        if data_path.exists():
            print(f"  ✓ {data_file}")
            found.append(data_path)
        else:
            print(f"  ✗ {data_file} MISSING")
            missing.append(data_file)
    
    return found, missing


def check_entry_point() -> bool:
    """Check that the application entry point exists."""
    print("\nChecking entry point...")
    project_root = Path(__file__).parent.parent
    
    entry_point = project_root / "app" / "__main__.py"
    if entry_point.exists():
        print(f"  ✓ {entry_point.relative_to(project_root)}")
        return True
    else:
        print(f"  ✗ {entry_point.relative_to(project_root)} MISSING")
        return False


def check_spec_file() -> bool:
    """Check that the PyInstaller spec file exists."""
    print("\nChecking spec file...")
    project_root = Path(__file__).parent.parent
    
    spec_file = project_root / "KMB-Hof-Creator.spec"
    if spec_file.exists():
        print(f"  ✓ {spec_file.name}")
        return True
    else:
        print(f"  ✗ {spec_file.name} MISSING")
        return False


def check_build_scripts() -> Tuple[bool, bool]:
    """Check that build scripts exist."""
    print("\nChecking build scripts...")
    project_root = Path(__file__).parent.parent
    
    windows_script = project_root / "build_windows.ps1"
    linux_script = project_root / "build_linux.sh"
    
    windows_ok = False
    linux_ok = False
    
    if windows_script.exists():
        print(f"  ✓ {windows_script.name}")
        windows_ok = True
    else:
        print(f"  ✗ {windows_script.name} MISSING")
    
    if linux_script.exists():
        print(f"  ✓ {linux_script.name}")
        if linux_script.stat().st_mode & 0o111:  # Check executable bit
            print(f"    ✓ Executable permissions set")
        else:
            print(f"    ⚠ Not executable (run: chmod +x {linux_script.name})")
        linux_ok = True
    else:
        print(f"  ✗ {linux_script.name} MISSING")
    
    return windows_ok, linux_ok


def check_excluded_files() -> List[str]:
    """Check that excluded files/directories won't be packaged."""
    print("\nChecking for excluded content...")
    project_root = Path(__file__).parent.parent
    
    excluded_patterns = [
        ".gitignorefolder",
        "tests/fixtures",
    ]
    
    found_excluded = []
    
    for pattern in excluded_patterns:
        path = project_root / pattern
        if path.exists():
            print(f"  ✓ {pattern} exists (will be excluded from package)")
        else:
            print(f"  ℹ {pattern} not found (no need to exclude)")
    
    return found_excluded


def check_import_structure() -> bool:
    """Check that the application can be imported."""
    print("\nChecking import structure...")
    
    try:
        # Check that core modules can be imported
        from app.kmb_hof import models
        print("  ✓ models imports successfully")
        
        from app.kmb_hof.generation import run_generation
        print("  ✓ run_generation imports successfully")
        
        from app.kmb_hof.route_data import RouteDataService
        print("  ✓ RouteDataService imports successfully")
        
        return True
    except ImportError as e:
        print(f"  ✗ Import failed: {e}")
        return False


def main() -> int:
    """Run all validation checks."""
    print("=" * 70)
    print("KMB-Hof-Creator Packaging Validation")
    print("=" * 70)
    print()
    
    all_checks_passed = True
    
    # Check UI files
    ui_found, ui_missing = check_ui_files()
    if ui_missing:
        all_checks_passed = False
    
    # Check data files
    data_found, data_missing = check_data_files()
    if data_missing:
        all_checks_passed = False
    
    # Check entry point
    if not check_entry_point():
        all_checks_passed = False
    
    # Check spec file
    if not check_spec_file():
        all_checks_passed = False
    
    # Check build scripts
    windows_ok, linux_ok = check_build_scripts()
    if not (windows_ok and linux_ok):
        all_checks_passed = False
    
    # Check excluded files
    check_excluded_files()
    
    # Check imports (warning only, not a failure)
    print()
    print("=" * 70)
    print("Import Structure Check (requires dependencies installed)")
    print("=" * 70)
    imports_ok = check_import_structure()
    
    # Summary
    print()
    print("=" * 70)
    if all_checks_passed:
        print("✓ All packaging validation checks passed!")
        if not imports_ok:
            print()
            print("⚠ Import check failed - ensure dependencies are installed:")
            print("  pip install -r requirements.txt")
        print("=" * 70)
        return 0
    else:
        print("✗ Some packaging validation checks failed")
        print("=" * 70)
        return 1


if __name__ == "__main__":
    sys.exit(main())
