"""Dialog for reviewing and providing values for unresolved HOF fields."""

from pathlib import Path
from typing import Mapping

from PySide6.QtCore import Qt
from PySide6.QtUiTools import QUiLoader
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QLineEdit, QTableWidget, QTableWidgetItem

from ..kmb_hof.hof_builder import UnresolvedField


class UnresolvedReviewDialog(QDialog):
    """Dialog for reviewing unresolved HOF fields.
    
    Shows a table of fields that require manual input with their context and reason.
    User can provide values which are returned but not saved persistently.
    """
    
    def __init__(self, unresolved_fields: tuple[UnresolvedField, ...], parent=None):
        super().__init__(parent)
        
        self.unresolved_fields = unresolved_fields
        self._load_ui()
        self._populate_table()
    
    def _load_ui(self):
        """Load UI from ReviewUnresolved.ui file."""
        ui_file = Path(__file__).parent.parent.parent / "ReviewUnresolved.ui"
        
        loader = QUiLoader()
        loader.registerCustomWidget(QDialog)
        
        # Load UI
        widget = loader.load(str(ui_file), self)
        
        # Get widgets
        self.tableWidget_fields: QTableWidget = widget.findChild(QTableWidget, "tableWidget_fields")
        self.buttonBox: QDialogButtonBox = widget.findChild(QDialogButtonBox, "buttonBox")
        
        # Set layout from loaded widget
        if widget.layout():
            self.setLayout(widget.layout())
        
        # Set window properties
        self.setWindowTitle("Review Unresolved HOF Fields")
        self.resize(800, 400)
    
    def _populate_table(self):
        """Populate table with unresolved fields."""
        self.tableWidget_fields.setRowCount(len(self.unresolved_fields))
        
        for row, field in enumerate(self.unresolved_fields):
            # Field name
            item_field = QTableWidgetItem(field.field_name)
            item_field.setFlags(item_field.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self.tableWidget_fields.setItem(row, 0, item_field)
            
            # Context
            item_context = QTableWidgetItem(field.context)
            item_context.setFlags(item_context.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self.tableWidget_fields.setItem(row, 1, item_context)
            
            # Reason
            item_reason = QTableWidgetItem(field.reason)
            item_reason.setFlags(item_reason.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self.tableWidget_fields.setItem(row, 2, item_reason)
            
            # Value (editable)
            item_value = QTableWidgetItem(field.suggested_value)
            self.tableWidget_fields.setItem(row, 3, item_value)
        
        # Resize columns to content
        self.tableWidget_fields.resizeColumnsToContents()
        self.tableWidget_fields.horizontalHeader().setStretchLastSection(True)
    
    def get_reviewed_values(self) -> Mapping[str, str]:
        """Get reviewed values from table.
        
        Returns a mapping of field_name to user-provided value.
        Only includes fields where user provided a non-empty value.
        """
        values = {}
        
        for row in range(self.tableWidget_fields.rowCount()):
            field_item = self.tableWidget_fields.item(row, 0)
            value_item = self.tableWidget_fields.item(row, 3)
            
            if field_item and value_item:
                field_name = field_item.text()
                value = value_item.text().strip()
                
                if value:  # Only include non-empty values
                    values[field_name] = value
        
        return values
