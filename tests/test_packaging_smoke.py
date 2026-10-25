#!/usr/bin/env python3
"""Smoke test for packaging structure without requiring dependencies.

Validates file structure, spec file syntax, and build script syntax.
Can run in minimal Python environment without PySide6/openpyxl.
"""

import ast
import sys
from pathlib import Path


def test_spec_file_syntax():
    """Test that the spec file has valid Python syntax."""
    print("Testing spec file syntax...")
    spec_file = Path(__file__).parent.parent / "KMB-Hof-Creator.spec"
    
    try:
        with open(spec_file, 'r', encoding='utf-8') as f:
            content = f.read()
            ast.parse(content)
        print("  ✓ KMB-Hof-Creator.spec has valid syntax")
        return True
    except SyntaxError as e:
        print(f"  ✗ Syntax error in spec file: {e}")
        return False
    except Exception as e:
        print(f"  ✗ Error reading spec file: {e}")
        return False


def test_spec_file_structure():
    """Test that the spec file contains required components."""
    print("\nTesting spec file structure...")
    spec_file = Path(__file__).parent.parent / "KMB-Hof-Creator.spec"
    
    try:
        with open(spec_file, 'r', encoding='utf-8') as f:
            content = f.read()
        
        required_components = [
            ('Analysis', 'Analysis configuration'),
            ('PYZ', 'PYZ archive'),
            ('EXE', 'Executable configuration'),
            ('COLLECT', 'Collection configuration'),
            ('ui_files', 'UI files list'),
            ('data_files', 'Data files list'),
            ('hiddenimports', 'Hidden imports'),
        ]
        
        all_found = True
        for component, description in required_components:
            if component in content:
                print(f"  ✓ {description} found")
            else:
                print(f"  ✗ {description} not found")
                all_found = False
        
        return all_found
    except Exception as e:
        print(f"  ✗ Error reading spec file: {e}")
        return False


def test_entry_point_syntax():
    """Test that the entry point has valid Python syntax."""
    print("\nTesting entry point syntax...")
    entry_point = Path(__file__).parent.parent / "app" / "__main__.py"
    
    try:
        with open(entry_point, 'r', encoding='utf-8') as f:
            content = f.read()
            ast.parse(content)
        print("  ✓ app/__main__.py has valid syntax")
        return True
    except SyntaxError as e:
        print(f"  ✗ Syntax error in entry point: {e}")
        return False
    except Exception as e:
        print(f"  ✗ Error reading entry point: {e}")
        return False


def test_build_scripts_exist():
    """Test that build scripts exist and have basic structure."""
    print("\nTesting build scripts...")
    project_root = Path(__file__).parent.parent
    
    windows_script = project_root / "build_windows.ps1"
    linux_script = project_root / "build_linux.sh"
    
    all_ok = True
    
    # Check Windows script
    if windows_script.exists():
        print(f"  ✓ {windows_script.name} exists")
        with open(windows_script, 'r', encoding='utf-8') as f:
            content = f.read()
            if 'pyinstaller' in content.lower():
                print(f"    ✓ Contains PyInstaller call")
            else:
                print(f"    ✗ Missing PyInstaller call")
                all_ok = False
    else:
        print(f"  ✗ {windows_script.name} not found")
        all_ok = False
    
    # Check Linux script
    if linux_script.exists():
        print(f"  ✓ {linux_script.name} exists")
        with open(linux_script, 'r', encoding='utf-8') as f:
            content = f.read()
            if 'pyinstaller' in content.lower():
                print(f"    ✓ Contains PyInstaller call")
            else:
                print(f"    ✗ Missing PyInstaller call")
                all_ok = False
            if content.startswith('#!/'):
                print(f"    ✓ Has shebang line")
            else:
                print(f"    ✗ Missing shebang line")
                all_ok = False
    else:
        print(f"  ✗ {linux_script.name} not found")
        all_ok = False
    
    return all_ok


def test_readme_completeness():
    """Test that README has required sections."""
    print("\nTesting README completeness...")
    readme = Path(__file__).parent.parent / "README.md"
    
    try:
        with open(readme, 'r', encoding='utf-8') as f:
            content = f.read()
        
        required_sections = [
            ('# KMB HOF Creator', 'Title'),
            ('## Features', 'Features section'),
            ('## Requirements', 'Requirements section'),
            ('## Installation', 'Installation section'),
            ('## Building from Source', 'Build instructions'),
            ('## Usage', 'Usage section'),
            ('FFmpeg', 'FFmpeg documentation'),
            ('workbook', 'Workbook documentation'),
            ('manifest', 'Manifest documentation'),
        ]
        
        all_found = True
        for marker, description in required_sections:
            if marker in content:
                print(f"  ✓ {description} found")
            else:
                print(f"  ✗ {description} not found")
                all_found = False
        
        return all_found
    except Exception as e:
        print(f"  ✗ Error reading README: {e}")
        return False


def test_no_gitignore_in_spec():
    """Test that .gitignorefolder is not in the spec file data collection."""
    print("\nTesting that excluded files are not packaged...")
    spec_file = Path(__file__).parent.parent / "KMB-Hof-Creator.spec"
    
    try:
        with open(spec_file, 'r', encoding='utf-8') as f:
            content = f.read()
        
        # Check for actual inclusion patterns in ui_files and data_files
        excluded_patterns = [
            '.gitignorefolder',
            'tests/fixtures',
        ]
        
        all_excluded = True
        
        # Find the data collection sections
        for section in ['ui_files', 'data_files']:
            section_start = content.find(f'{section} = [')
            if section_start == -1:
                continue
            section_end = content.find(']', section_start)
            section_content = content[section_start:section_end]
            
            for pattern in excluded_patterns:
                if pattern in section_content:
                    print(f"  ✗ {pattern} found in {section} (should be excluded)")
                    all_excluded = False
        
        if all_excluded:
            for pattern in excluded_patterns:
                print(f"  ✓ {pattern} not in data collection (correctly excluded)")
        
        return all_excluded
    except Exception as e:
        print(f"  ✗ Error reading spec file: {e}")
        return False


def test_font_and_template_requirements_documented():
    """Test that spec file documents required font and template filenames."""
    print("\nTesting that font and template requirements are documented...")
    spec_file = Path(__file__).parent.parent / "KMB-Hof-Creator.spec"
    
    try:
        with open(spec_file, 'r', encoding='utf-8') as f:
            content = f.read()
        
        required_fonts = [
            'MicrosoftJhengHei-Bold.ttf',
            'NewKailun_MingLiU.ttf',
        ]
        
        required_templates = [
            'pixel.png',
            'rail.png',
            'blank_3stop.png',
            'base_5stop.png',
            'end_5stop.png',
        ]
        
        all_documented = True
        
        for font in required_fonts:
            if font in content:
                print(f"  ✓ {font} documented in spec")
            else:
                print(f"  ✗ {font} not documented in spec")
                all_documented = False
        
        for template in required_templates:
            if template in content:
                print(f"  ✓ {template} documented in spec")
            else:
                print(f"  ✗ {template} not documented in spec")
                all_documented = False
        
        return all_documented
    except Exception as e:
        print(f"  ✗ Error reading spec file: {e}")
        return False


def test_hof_module_packaged():
    """Test that HOF.py is explicitly accounted for in hiddenimports."""
    print("\nTesting that HOF.py runtime dependency is packaged...")
    spec_file = Path(__file__).parent.parent / "KMB-Hof-Creator.spec"
    hof_file = Path(__file__).parent.parent / "HOF.py"
    
    try:
        # Verify HOF.py exists at root
        if not hof_file.exists():
            print(f"  ✗ HOF.py not found at project root")
            return False
        print(f"  ✓ HOF.py exists at project root")
        
        # Verify it's in hiddenimports
        with open(spec_file, 'r', encoding='utf-8') as f:
            content = f.read()
        
        # Check for 'HOF' in hiddenimports list
        hiddenimports_start = content.find('hiddenimports = [')
        if hiddenimports_start == -1:
            print(f"  ✗ hiddenimports list not found in spec")
            return False
        
        hiddenimports_end = content.find(']', hiddenimports_start)
        hiddenimports_section = content[hiddenimports_start:hiddenimports_end]
        
        if "'HOF'" in hiddenimports_section or '"HOF"' in hiddenimports_section:
            print(f"  ✓ 'HOF' explicitly listed in hiddenimports")
            return True
        else:
            print(f"  ✗ 'HOF' not found in hiddenimports (may still be auto-detected, but should be explicit)")
            return False
    except Exception as e:
        print(f"  ✗ Error checking HOF.py packaging: {e}")
        return False


def main():
    """Run all smoke tests."""
    print("=" * 70)
    print("KMB-Hof-Creator Packaging Smoke Tests")
    print("=" * 70)
    print()
    
    tests = [
        test_spec_file_syntax,
        test_spec_file_structure,
        test_entry_point_syntax,
        test_build_scripts_exist,
        test_readme_completeness,
        test_no_gitignore_in_spec,
        test_font_and_template_requirements_documented,
        test_hof_module_packaged,
    ]
    
    results = []
    for test in tests:
        try:
            result = test()
            results.append(result)
        except Exception as e:
            print(f"  ✗ Test failed with exception: {e}")
            results.append(False)
    
    print()
    print("=" * 70)
    if all(results):
        print("✓ All packaging smoke tests passed!")
        print("=" * 70)
        return 0
    else:
        failed_count = len([r for r in results if not r])
        print(f"✗ {failed_count} test(s) failed")
        print("=" * 70)
        return 1


if __name__ == "__main__":
    sys.exit(main())
