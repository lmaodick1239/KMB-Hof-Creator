# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec file for KMB HOF Creator.

Builds a one-folder distribution with all required resources:
- UI forms (*.ui)
- Terminus JSON data
- Python package structure
- PySide6 plugins

Excludes .gitignorefolder and test fixtures from production bundle.

IMPORTANT: Font and template assets for texture generation are NOT included.
Users must provide:
  - app/kmb_hof/fonts/MicrosoftJhengHei-Bold.ttf
  - app/kmb_hof/fonts/NewKailun_MingLiU.ttf
  - app/kmb_hof/templates/pixel.png
  - app/kmb_hof/templates/rail.png
  - app/kmb_hof/templates/blank_3stop.png
  - app/kmb_hof/templates/base_5stop.png
  - app/kmb_hof/templates/end_5stop.png

If these assets are missing, texture generation will fail at preflight with
clear error messages. HOF and audio generation will continue normally.
"""

import sys
from pathlib import Path

block_cipher = None

# Project root
project_root = Path(SPECPATH)

# Collect all .ui files from project root
ui_files = [
    (str(project_root / "Welc.ui"), "."),
    (str(project_root / "HOFView.ui"), "."),
    (str(project_root / "Generation.ui"), "."),
    (str(project_root / "AddTermini.ui"), "."),
    (str(project_root / "AddRouteEntry.ui"), "."),
    (str(project_root / "AddDDU.ui"), "."),
    (str(project_root / "AddBusStop.ui"), "."),
    (str(project_root / "ReviewUnresolved.ui"), "."),
]

# Collect terminus JSON data
data_files = [
    (str(project_root / "app" / "kmb_hof" / "assets" / "termini.json"), "app/kmb_hof/assets"),
]

# Combine all data files
datas = ui_files + data_files

# Hidden imports for PySide6 modules loaded dynamically
# IMPORTANT: HOF module (root-level HOF.py) is explicitly imported by app.kmb_hof.hof_builder
# and must be packaged. PyInstaller should detect it via import analysis, but we include
# it in hiddenimports as a smoke-test assertion that it's accounted for.
hiddenimports = [
    'HOF',  # Root-level HOF.py - runtime dependency for hof_builder
    'PySide6.QtCore',
    'PySide6.QtGui',
    'PySide6.QtWidgets',
    'PySide6.QtUiTools',
    'openpyxl',
    'openpyxl.cell',
    'openpyxl.cell._writer',
    'pydub',
    'pydub.audio_segment',
    'mutagen',
    'mutagen.mp3',
    'mutagen.wave',
    'PIL',
    'PIL.Image',
    'PIL.ImageDraw',
    'PIL.ImageFont',
]

# Python 3.13+ requires audioop-lts
if sys.version_info >= (3, 13):
    hiddenimports.append('audioop_lts')

a = Analysis(
    ['app/__main__.py'],
    pathex=[str(project_root)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        'matplotlib',
        'numpy',
        'pandas',
        'scipy',
        'pytest',
        'IPython',
        'jupyter',
    ],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='KMB-Hof-Creator',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,  # GUI application, no console window
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=None,  # Add icon path here if available
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='KMB-Hof-Creator',
)
