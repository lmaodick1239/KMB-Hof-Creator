#!/usr/bin/env python3
"""Main entry point for KMB HOF Creator GUI application.

Run with: python -m app
"""

import sys
from PySide6.QtWidgets import QApplication

from app.gui.main_window import MainWindow


def main():
    """Launch the KMB HOF Creator application."""
    app = QApplication(sys.argv)
    app.setApplicationName("KMB HOF Creator")
    app.setOrganizationName("KMB HOF Creator")
    
    window = MainWindow()
    window.show()
    
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
