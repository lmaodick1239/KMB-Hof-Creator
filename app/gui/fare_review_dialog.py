"""Project-local editor for authoritative fares and exact source occurrences."""
from pathlib import Path
from typing import Sequence

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QDialog, QFormLayout,
    QHBoxLayout, QHeaderView, QLabel, QLineEdit, QPushButton, QTableWidget,
    QTableWidgetItem, QVBoxLayout)

from ..kmb_hof import human_review as review
from ..kmb_hof.models import FareDataset, RouteFareList, RouteView


def _display(value: str | None) -> str:
    return "Unknown" if value is None else value


class FareReviewDialog(QDialog):
    """Edit a draft; publish document/views only after validation and atomic save.

    After Accepted, callers consume document, reviewed_views and
    regenerate_requested. No generation or source-data writes happen here.
    """

    def __init__(self, views: Sequence[RouteView], document: review.ReviewDocument,
                 workbook_sha256: str, project_root: Path,
                 fare_dataset: FareDataset | None = None,
                 route_fare_list: RouteFareList | None = None, parent=None):
        super().__init__(parent)
        if not views:
            raise ValueError("Select a route or add routes to the generation queue first.")
        self.views = tuple(views)
        self.document = document
        self.reviewed_views = self.views
        self.workbook_sha256 = workbook_sha256
        self.path = Path(project_root) / "human-review.json"
        self.fare_dataset = fare_dataset
        self.route_fare_list = route_fare_list
        self.regenerate_requested = False
        self._drafts = {}
        self._dirty = set()
        self._index = -1
        self._loading = False
        self._entries = {review.entry_key(e): e for e in route_fare_list.entries} if route_fare_list else {}

        self.setWindowTitle("Human review — fares and source selection")
        self.resize(1100, 640)
        layout = QVBoxLayout(self)
        self.route_combo = QComboBox()
        for view in self.views:
            s = view.selection
            self.route_combo.addItem(f"{s.route} / {s.bound} / {s.route_type}")
        layout.addWidget(self.route_combo)
        self.status_label = QLabel()
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)
        form = QFormLayout()
        self.source_search = QLineEdit()
        self.source_search.setPlaceholderText("Search route, operator, bound or endpoints; then choose an exact source")
        form.addRow("Find fare source", self.source_search)
        self.source_combo = QComboBox()
        self.source_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.source_combo.setMinimumContentsLength(20)
        self.source_combo.addItem("Automatic source (direct fare entry is always available)", None)
        for key, entry in self._entries.items():
            self.source_combo.addItem(
                f"{entry.route} / {entry.bound} / {entry.operator} / {entry.origin_tc or entry.origin} → {entry.destination_tc or entry.destination} [{key[6:18]}]", key)
            self.source_combo.setItemData(self.source_combo.count() - 1,
                f"{entry.origin} → {entry.destination}\n{key}", Qt.ItemDataRole.ToolTipRole)
        form.addRow("Fare source", self.source_combo)
        self.context_label = QLabel()
        self.context_label.setWordWrap(True)
        form.addRow("Source context", self.context_label)
        layout.addLayout(form)
        self.table = QTableWidget(0, 7)
        self.table.setHorizontalHeaderLabels(("Fare target", "Automatic", "Mode", "Human value", "Effective", "Source value", "Source occurrence"))
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for column, width in ((1, 80), (2, 110), (3, 110), (4, 80), (5, 90), (6, 230)):
            self.table.setColumnWidth(column, width)
        layout.addWidget(self.table, 1)
        actions = QHBoxLayout()
        self.restore_button = QPushButton("Restore automatic")
        self.unknown_button = QPushButton("Set unknown")
        self.reconfirm_button = QPushButton("Reconfirm this selection")
        self.discard_unmatched_button = QPushButton("Restore automatic for unavailable stop targets")
        self.discard_unmatched_button.clicked.connect(self._discard_unmatched)
        for button in (self.restore_button, self.unknown_button, self.reconfirm_button, self.discard_unmatched_button):
            actions.addWidget(button)
        actions.addStretch()
        layout.addLayout(actions)
        context_form = QFormLayout()
        self.note_edit = QLineEdit()
        self.reference_edit = QLineEdit()
        self.valid_from_edit = QLineEdit()
        self.valid_to_edit = QLineEdit()
        for label, widget in (("Note (optional)", self.note_edit), ("Reference (optional)", self.reference_edit),
                              ("Service period from", self.valid_from_edit), ("Service period to", self.valid_to_edit)):
            context_form.addRow(label, widget)
        layout.addLayout(context_form)
        self.error_label = QLabel()
        self.error_label.setWordWrap(True)
        self.error_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self.error_label)
        buttons = QHBoxLayout()
        buttons.addStretch()
        self.save_button = QPushButton("Save corrections")
        self.regenerate_button = QPushButton("Save and regenerate")
        self.cancel_button = QPushButton("Cancel")
        for button in (self.save_button, self.regenerate_button, self.cancel_button):
            buttons.addWidget(button)
        layout.addLayout(buttons)
        self.route_combo.currentIndexChanged.connect(self._show_route)
        self.source_combo.currentIndexChanged.connect(self._source_changed)
        self.source_search.textChanged.connect(self._search_sources)
        for widget in (self.note_edit, self.reference_edit, self.valid_from_edit, self.valid_to_edit):
            widget.textChanged.connect(self._changed)
        self.restore_button.clicked.connect(lambda: self._set_mode("auto"))
        self.unknown_button.clicked.connect(lambda: self._set_mode("unknown"))
        self.reconfirm_button.clicked.connect(self._changed)
        self.save_button.clicked.connect(lambda: self._save_and_close(False))
        self.regenerate_button.clicked.connect(lambda: self._save_and_close(True))
        self.cancel_button.clicked.connect(self.reject)
        self._show_route(0)

    def _record(self):
        view = self.views[self._index]
        # Keep unmatched saved targets visible in the error rather than silently
        # attaching a correction to a different stop after a workbook change.
        fares = dict(self._extra_fares)
        indices = dict(self._extra_indices)
        for row, key in enumerate(self._keys):
            mode = self.table.cellWidget(row, 2).currentData()
            if mode == "unknown":
                fares[key] = None
            elif mode == "value":
                fares[key] = self.table.cellWidget(row, 3).text().strip()
            if row:
                index = self.table.cellWidget(row, 6).currentData()
                if index is not None:
                    indices[key] = index
        return review.RouteReview(view.selection, fares, self.source_combo.currentData(), indices,
            self.note_edit.text(), self.reference_edit.text(), self.valid_from_edit.text(), self.valid_to_edit.text())

    def _show_route(self, index):
        if self._index >= 0 and not self._loading:
            if self._index in self._dirty:
                self._drafts[self._index] = self._record()
        self._loading = True
        self._index = index
        view = self.views[index]
        record = self._drafts.get(index) or review.review_for_selection(self.document, view.selection) or review.RouteReview(view.selection)
        # A current notes-only record asks core for a pristine automatic snapshot.
        snapshot = review.apply_reviews((view,), review.ReviewDocument(self.workbook_sha256,
            (review.RouteReview(view.selection, note="Automatic snapshot"),)),
            self.workbook_sha256, self.fare_dataset, self.route_fare_list)[0].fare_review
        self._automatic = snapshot
        sequences = [s for s in view.sequences if s.record_kind == "stop"]
        stops = {s.stop_id: s for s in view.stops}
        self._keys = ["full_fare"] + [review.stop_key(view, i) for i in range(len(sequences))]
        self._extra_fares = {k: v for k, v in record.fares.items() if k not in self._keys}
        self._extra_indices = {k: v for k, v in record.stop_indices.items() if k not in self._keys}
        self.discard_unmatched_button.setVisible(bool(self._extra_fares or self._extra_indices))
        self.source_search.clear()
        for source_row in range(self.source_combo.count()):
            self.source_combo.view().setRowHidden(source_row, False)
        source_index = self.source_combo.findData(record.source_key)
        if source_index < 0:
            self.source_combo.addItem(f"Unavailable saved source [{record.source_key}] — choose a current source or Automatic", record.source_key)
            source_index = self.source_combo.count() - 1
        self.source_combo.setCurrentIndex(source_index)
        self.table.setRowCount(len(self._keys))
        for row, key in enumerate(self._keys):
            if row == 0:
                label = "Full fare"
                automatic = snapshot.automatic_full_fare
            else:
                seq = sequences[row - 1]
                stop = stops.get(seq.stop_id)
                name = (stop.name_en or stop.name_tc) if stop else ""
                label = f"{row}. {name} [{seq.stop_id}] seq {seq.sequence}"
                automatic = snapshot.automatic_occurrence_fares.get(key)
            self._item(row, 0, label, key)
            self._item(row, 1, _display(automatic))
            mode = QComboBox()
            for text, data in (("Automatic", "auto"), ("Human value", "value"), ("Unknown", "unknown")):
                mode.addItem(text, data)
            mode.setCurrentIndex(mode.findData("auto" if key not in record.fares else "unknown" if record.fares[key] is None else "value"))
            value = QLineEdit(record.fares.get(key) or "")
            value.setPlaceholderText("Amount (0 allowed)")
            value.setMinimumWidth(0)
            value.textEdited.connect(lambda text, r=row: self._typed_value(r, text))
            self.table.setCellWidget(row, 2, mode)
            self.table.setCellWidget(row, 3, value)
            self._item(row, 4, "")
            self._item(row, 5, "")
            if row:
                combo = QComboBox()
                combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
                combo.setMinimumContentsLength(12)
                self.table.setCellWidget(row, 6, combo)
                combo.currentIndexChanged.connect(self._changed)
            mode.currentIndexChanged.connect(lambda _, r=row: self._mode_changed(r))
            value.textChanged.connect(self._changed)
        for widget, text in ((self.note_edit, record.note), (self.reference_edit, record.reference),
                             (self.valid_from_edit, record.valid_from), (self.valid_to_edit, record.valid_to)):
            widget.setText(text)
        self._fill_occurrences(record.stop_indices)
        self.table.setCurrentCell(0, 0)
        self._loading = False
        self._refresh_preview()

    def _item(self, row, column, text, tooltip=""):
        item = QTableWidgetItem(text)
        item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
        item.setToolTip(tooltip)
        self.table.setItem(row, column, item)

    def _fill_occurrences(self, indices):
        entry = self._entries.get(self.source_combo.currentData())
        for row, key in enumerate(self._keys[1:], 1):
            combo = self.table.cellWidget(row, 6)
            combo.blockSignals(True)
            combo.clear()
            combo.addItem("Automatic occurrence", None)
            if entry:
                for index, stop_id in enumerate(entry.stop_ids):
                    fare = entry.fares[index] if index < len(entry.fares) else "No boarding fare"
                    stop = self.route_fare_list.stop_metadata.get(stop_id) if self.route_fare_list else None
                    name = " / ".join(filter(None, (stop.name_tc, stop.name_en))) if stop else stop_id
                    combo.addItem(f"{index}: {name} / {fare}", index)
                    combo.setItemData(combo.count() - 1, f"{index}: {name} / {fare}\nID: {stop_id}", Qt.ItemDataRole.ToolTipRole)
            if key in indices and combo.findData(indices[key]) < 0:
                combo.addItem(f"Unavailable saved index {indices[key]}", indices[key])
            combo.setCurrentIndex(max(0, combo.findData(indices.get(key))))
            combo.setEnabled(entry is not None)
            combo.blockSignals(False)

    def _source_search_text(self, row):
        return (self.source_combo.itemText(row) + " " +
                (self.source_combo.itemData(row, Qt.ItemDataRole.ToolTipRole) or "")).casefold()

    def _search_sources(self, text):
        if self._loading:
            return
        query = text.strip().casefold()
        for row in range(self.source_combo.count()):
            label = self._source_search_text(row)
            self.source_combo.view().setRowHidden(row, bool(query) and (row == 0 or query not in label))
        # Filtering is navigation, not a source edit. Keep the exact selected
        # entry and occurrence choices until the user selects another entry.
        self._refresh_preview()

    def _source_changed(self, *_):
        if self._loading:
            return
        self._fill_occurrences({})
        self._extra_indices = {}
        self._changed()

    def _changed(self, *_):
        if self._loading:
            return
        self._dirty.add(self._index)
        self._drafts[self._index] = self._record()
        self._refresh_preview()

    def _typed_value(self, row, text):
        mode = self.table.cellWidget(row, 2)
        mode.setCurrentIndex(mode.findData("value" if text.strip() else "auto"))

    def _mode_changed(self, row):
        if self._loading:
            return
        if self.table.cellWidget(row, 2).currentData() != "value":
            value = self.table.cellWidget(row, 3)
            value.blockSignals(True)
            value.clear()
            value.blockSignals(False)
        self._changed()

    def _discard_unmatched(self):
        self._extra_fares = {}
        self._extra_indices = {}
        self.discard_unmatched_button.hide()
        self._changed()

    def _set_mode(self, mode):
        row = self.table.currentRow()
        if row >= 0:
            combo = self.table.cellWidget(row, 2)
            combo.setCurrentIndex(combo.findData(mode))

    def _proposed_document(self):
        query = self.source_search.text().strip().casefold()
        if query and (self.source_combo.currentIndex() < 1 or query not in self._source_search_text(self.source_combo.currentIndex())):
            raise review.ReviewError("Choose an exact matching fare source, or clear the source search to use Automatic.")
        document = self.document
        for index in sorted(self._dirty):
            document = review.replace_review(document, self._drafts[index], self.workbook_sha256)
        return document

    def _show_error(self, error):
        text = str(error)
        self.error_label.setText(text)
        for row, key in enumerate(self._keys):
            edit = self.table.cellWidget(row, 3)
            edit.setToolTip(text if key in text else "")
        return False

    def _refresh_preview(self):
        self.error_label.clear()
        for row in range(self.table.rowCount()):
            self.table.cellWidget(row, 3).setToolTip("")
        try:
            view = review.apply_reviews((self.views[self._index],), self._proposed_document(),
                self.workbook_sha256, self.fare_dataset, self.route_fare_list)[0]
            effective = view.fare_review or self._automatic
            full = effective.full_fare if effective.applied else self._automatic.automatic_full_fare
            fares = effective.occurrence_fares if effective.applied else self._automatic.automatic_occurrence_fares
            self.table.item(0, 4).setText(_display(full))
            self.table.item(0, 5).setText(_display(effective.source_full_fare))
            for row, key in enumerate(self._keys[1:], 1):
                self.table.item(row, 4).setText(_display(fares.get(key)))
                self.table.item(row, 5).setText(_display(effective.source_occurrence_fares.get(key)))
            source = self._entries.get(effective.source_key)
            source_text = (f"{source.operator} / {source.route} / {source.bound} / {source.origin} → {source.destination}"
                           if source else "No matching source; enter historical prices directly.")
            self.context_label.setText(source_text + f"\nAutomatic source: {self._automatic.automatic_source_key or 'None'}")
            state = "Stale — saved corrections are visible but are not applied. Edit or reconfirm this selection to bind it to this workbook." if effective.stale else "Manually corrected" if effective.applied else "Automatic / unresolved"
            self.status_label.setText(("Modified — " if self._dirty else "") + state + ("\n" + "\n".join(effective.warnings) if effective.warnings else ""))
            if self._extra_fares or self._extra_indices:
                self.error_label.setText("Saved stop targets no longer exist in this selection: " + ", ".join(set(self._extra_fares) | set(self._extra_indices)))
        except (review.ReviewError, ValueError) as error:
            self.status_label.setText("Modified — invalid correction; nothing has been saved.")
            self._show_error(error)
            for row in range(self.table.rowCount()):
                self.table.item(row, 4).setText("Invalid")

    def save_changes(self) -> bool:
        """Validate every current view before replacing the on-disk document."""
        try:
            if self._index in self._dirty:
                self._drafts[self._index] = self._record()
            document = self._proposed_document()
            views = review.apply_reviews(self.views, document, self.workbook_sha256,
                                          self.fare_dataset, self.route_fare_list)
            for index in self._dirty:
                if views[index].fare_review and views[index].fare_review.stale:
                    raise review.ReviewError("Select a current source or Automatic before reconfirming this stale selection.")
            review.save_reviews(self.path, document)
        except (review.ReviewError, OSError, ValueError) as error:
            return self._show_error(error)
        self.document = document
        self.reviewed_views = views
        self._dirty.clear()
        self._drafts.clear()
        self._refresh_preview()
        self.status_label.setText("Saved. " + self.status_label.text())
        return True

    def _save_and_close(self, regenerate):
        if self.save_changes():
            self.regenerate_requested = regenerate
            self.accept()
