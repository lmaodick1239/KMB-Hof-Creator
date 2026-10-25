"""Dialog wrappers for Add/Edit forms.

Loads existing .ui forms and provides behavior-only wrappers.
Preserves widget names and layouts from Designer.
"""

from pathlib import Path

from PySide6.QtUiTools import QUiLoader
from PySide6.QtWidgets import QDialog, QLineEdit, QSpinBox, QDoubleSpinBox, QCheckBox, QTableWidget


class AddTerminiDialog:
    """Wrapper for AddTermini.ui form."""
    
    def __init__(self, parent=None):
        self._dialog = self._load_ui(parent)
    
    def _load_ui(self, parent) -> QDialog:
        """Load AddTermini.ui."""
        ui_file = Path(__file__).parent.parent.parent / "AddTermini.ui"
        loader = QUiLoader()
        dialog = loader.load(str(ui_file), parent)
        
        # Get widgets (preserve names from Designer)
        self.lineEdit = dialog.findChild(QLineEdit, "lineEdit")  # Eric string
        self.lineEdit_2 = dialog.findChild(QLineEdit, "lineEdit_2")  # Destination
        self.lineEdit_3 = dialog.findChild(QLineEdit, "lineEdit_3")  # Busfull
        self.spinBox_dir = dialog.findChild(QSpinBox, "spinBox_dir")  # Direction
        self.tableWidget = dialog.findChild(QTableWidget, "tableWidget")  # Displays
        
        return dialog
    
    def exec(self) -> int:
        """Execute dialog modally."""
        return self._dialog.exec()


class AddRouteEntryDialog:
    """Wrapper for AddRouteEntry.ui form."""
    
    def __init__(self, parent=None):
        self._dialog = self._load_ui(parent)
    
    def _load_ui(self, parent) -> QDialog:
        """Load AddRouteEntry.ui."""
        ui_file = Path(__file__).parent.parent.parent / "AddRouteEntry.ui"
        loader = QUiLoader()
        dialog = loader.load(str(ui_file), parent)
        
        # Get widgets
        self.checkBox = dialog.findChild(QCheckBox, "checkBox")  # Dual direction
        self.lineEdit = dialog.findChild(QLineEdit, "lineEdit")  # Route number
        self.lineEdit_2 = dialog.findChild(QLineEdit, "lineEdit_2")  # Outbound dest
        self.lineEdit_3 = dialog.findChild(QLineEdit, "lineEdit_3")  # Inbound dest
        
        return dialog
    
    def exec(self) -> int:
        """Execute dialog modally."""
        return self._dialog.exec()


class AddDDUDialog:
    """Wrapper for AddDDU.ui form."""
    
    def __init__(self, parent=None):
        self._dialog = self._load_ui(parent)
    
    def _load_ui(self, parent) -> QDialog:
        """Load AddDDU.ui."""
        ui_file = Path(__file__).parent.parent.parent / "AddDDU.ui"
        loader = QUiLoader()
        dialog = loader.load(str(ui_file), parent)
        
        # Get widgets
        self.lineEdit = dialog.findChild(QLineEdit, "lineEdit")  # Route number
        self.lineEdit_2 = dialog.findChild(QLineEdit, "lineEdit_2")  # Outbound dir
        self.lineEdit_3 = dialog.findChild(QLineEdit, "lineEdit_3")  # Inbound dir
        self.doubleSpinBox = dialog.findChild(QDoubleSpinBox, "doubleSpinBox")  # Outbound price
        self.doubleSpinBox_2 = dialog.findChild(QDoubleSpinBox, "doubleSpinBox_2")  # Inbound price
        self.spinBox = dialog.findChild(QSpinBox, "spinBox")  # Outbound sections
        self.spinBox_2 = dialog.findChild(QSpinBox, "spinBox_2")  # Inbound sections
        
        return dialog
    
    def exec(self) -> int:
        """Execute dialog modally."""
        return self._dialog.exec()


class AddBusStopDialog:
    """Wrapper for AddBusStop.ui form."""
    
    def __init__(self, parent=None):
        self._dialog = self._load_ui(parent)
    
    def _load_ui(self, parent) -> QDialog:
        """Load AddBusStop.ui."""
        ui_file = Path(__file__).parent.parent.parent / "AddBusStop.ui"
        loader = QUiLoader()
        dialog = loader.load(str(ui_file), parent)
        
        # Get widgets
        self.lineEdit = dialog.findChild(QLineEdit, "lineEdit")  # Stop name
        self.lineEdit_2 = dialog.findChild(QLineEdit, "lineEdit_2")  # English display
        self.lineEdit_3 = dialog.findChild(QLineEdit, "lineEdit_3")  # Encoded name
        self.spinBox = dialog.findChild(QSpinBox, "spinBox")  # Chi seconds
        self.spinBox_2 = dialog.findChild(QSpinBox, "spinBox_2")  # Eng seconds
        self.spinBox_3 = dialog.findChild(QSpinBox, "spinBox_3")  # Mandarin seconds
        self.spinBox_4 = dialog.findChild(QSpinBox, "spinBox_4")  # Chi pages
        self.doubleSpinBox = dialog.findChild(QDoubleSpinBox, "doubleSpinBox")  # Outbound fare
        self.doubleSpinBox_2 = dialog.findChild(QDoubleSpinBox, "doubleSpinBox_2")  # Inbound fare
        self.checkBox = dialog.findChild(QCheckBox, "checkBox")  # Autoskip
        self.checkBox_8w6w = dialog.findChild(QCheckBox, "checkBox_8w6w")  # 8w6w different
        
        return dialog
    
    def exec(self) -> int:
        """Execute dialog modally."""
        return self._dialog.exec()
