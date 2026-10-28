#!/usr/bin/env python3
"""Smoke test for packaging structure without requiring dependencies.

Validates file structure, spec file syntax, and build script syntax.
Can run in minimal Python environment without PySide6/openpyxl.
"""

import ast
from pathlib import Path


def test_spec_file_syntax():
    """Test that the spec file has valid Python syntax."""
    spec_file = Path(__file__).parent.parent / "KMB-Hof-Creator.spec"
    
    with open(spec_file, 'r', encoding='utf-8') as f:
        content = f.read()
        ast.parse(content)  # Will raise SyntaxError if invalid


def test_spec_file_structure():
    """Test that the spec file contains required components."""
    spec_file = Path(__file__).parent.parent / "KMB-Hof-Creator.spec"
    
    with open(spec_file, 'r', encoding='utf-8') as f:
        content = f.read()
    
    required_components = [
        'Analysis',
        'PYZ',
        'EXE',
        'COLLECT',
        'ui_files',
        'data_files',
        'hiddenimports',
    ]
    
    for component in required_components:
        assert component in content, f"{component} not found in spec file"


def test_entry_point_syntax():
    """Test that the entry point has valid Python syntax."""
    entry_point = Path(__file__).parent.parent / "app" / "__main__.py"
    
    with open(entry_point, 'r', encoding='utf-8') as f:
        content = f.read()
        ast.parse(content)  # Will raise SyntaxError if invalid


def test_build_scripts_exist():
    """Test that build scripts exist and have basic structure."""
    project_root = Path(__file__).parent.parent
    
    windows_script = project_root / "build_windows.ps1"
    linux_script = project_root / "build_linux.sh"
    
    # Check Windows script
    assert windows_script.exists(), f"{windows_script.name} not found"
    with open(windows_script, 'r', encoding='utf-8') as f:
        content = f.read()
        assert 'pyinstaller' in content.lower(), f"{windows_script.name} missing PyInstaller call"
    
    # Check Linux script
    assert linux_script.exists(), f"{linux_script.name} not found"
    with open(linux_script, 'r', encoding='utf-8') as f:
        content = f.read()
        assert 'pyinstaller' in content.lower(), f"{linux_script.name} missing PyInstaller call"
        assert content.startswith('#!/'), f"{linux_script.name} missing shebang line"


def test_readme_completeness():
    """Test that README has required sections."""
    readme = Path(__file__).parent.parent / "README.md"
    
    with open(readme, 'r', encoding='utf-8') as f:
        content = f.read()
    
    required_markers = [
        '# KMB HOF Creator',
        '## Features',
        '## Requirements',
        '## Installation',
        '## Building from Source',
        '## Usage',
        'FFmpeg',
        'workbook',
        'manifest',
    ]
    
    for marker in required_markers:
        assert marker in content, f"{marker} not found in README"


def test_no_gitignore_in_spec():
    """Test that .gitignorefolder is not in the spec file data collection."""
    spec_file = Path(__file__).parent.parent / "KMB-Hof-Creator.spec"
    
    with open(spec_file, 'r', encoding='utf-8') as f:
        content = f.read()
    
    # Check for actual inclusion patterns in ui_files and data_files
    excluded_patterns = [
        '.gitignorefolder',
        'tests/fixtures',
    ]
    
    # Find the data collection sections
    for section in ['ui_files', 'data_files']:
        section_start = content.find(f'{section} = [')
        if section_start == -1:
            continue
        section_end = content.find(']', section_start)
        section_content = content[section_start:section_end]
        
        for pattern in excluded_patterns:
            assert pattern not in section_content, \
                f"{pattern} found in {section} (should be excluded)"


def test_font_and_template_requirements_documented():
    """Test that spec file documents required font and template filenames."""
    spec_file = Path(__file__).parent.parent / "KMB-Hof-Creator.spec"
    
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
    
    for font in required_fonts:
        assert font in content, f"{font} not documented in spec"
    
    for template in required_templates:
        assert template in content, f"{template} not documented in spec"


def test_hof_module_packaged():
    """Test that HOF.py is explicitly accounted for in hiddenimports."""
    spec_file = Path(__file__).parent.parent / "KMB-Hof-Creator.spec"
    hof_file = Path(__file__).parent.parent / "HOF.py"
    
    # Verify HOF.py exists at root
    assert hof_file.exists(), "HOF.py not found at project root"
    
    # Verify it's in hiddenimports
    with open(spec_file, 'r', encoding='utf-8') as f:
        content = f.read()
    
    # Check for 'HOF' in hiddenimports list
    hiddenimports_start = content.find('hiddenimports = [')
    assert hiddenimports_start != -1, "hiddenimports list not found in spec"
    
    hiddenimports_end = content.find(']', hiddenimports_start)
    hiddenimports_section = content[hiddenimports_start:hiddenimports_end]
    
    assert "'HOF'" in hiddenimports_section or '"HOF"' in hiddenimports_section, \
        "'HOF' not found in hiddenimports (should be explicit)"

