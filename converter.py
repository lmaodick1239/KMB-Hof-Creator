#!/usr/bin/env python3
import os
import shutil
import subprocess
import sys
from pathlib import Path


def get_uic_cmd():
    uic_path = shutil.which("pyside6-uic")
    if uic_path:
        return [uic_path]

    venv_uic = Path(sys.executable).parent / "pyside6-uic"
    if venv_uic.is_file():
        return [str(venv_uic)]

    project_root = Path(__file__).resolve().parent
    local_venv_uic = project_root / ".venv" / "bin" / "pyside6-uic"
    if local_venv_uic.is_file():
        return [str(local_venv_uic)]

    local_venv_uic_win = project_root / ".venv" / "Scripts" / "pyside6-uic.exe"
    if local_venv_uic_win.is_file():
        return [str(local_venv_uic_win)]

    try:
        import PySide6  # noqa: F401
        return [
            sys.executable,
            "-c",
            "from PySide6.scripts.pyside_tool import uic; import sys; sys.exit(uic())",
        ]
    except ImportError:
        pass

    local_venv_py = project_root / ".venv" / "bin" / "python"
    if local_venv_py.is_file():
        return [
            str(local_venv_py),
            "-c",
            "from PySide6.scripts.pyside_tool import uic; import sys; sys.exit(uic())",
        ]

    return None


def main():
    root_dir = Path(__file__).resolve().parent
    uic_cmd = get_uic_cmd()
    if not uic_cmd:
        sys.exit(
            "Error: pyside6-uic could not be found. Please install PySide6 or activate your virtual environment."
        )

    ui_files = sorted(root_dir.glob("*.ui"))
    if not ui_files:
        print(f"No .ui files found in {root_dir}")
        return

    for ui_file in ui_files:
        out_file = ui_file.with_name(f"ui_{ui_file.stem}.py")
        print(f"Converting {ui_file.name} -> {out_file.name}")
        cmd = uic_cmd + [str(ui_file), "-o", str(out_file)]
        subprocess.run(cmd, check=True)


if __name__ == "__main__":
    main()
