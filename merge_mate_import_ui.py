"""Anki Merge Mate-owned text import flow.

This avoids Anki's built-in "Existing notes: Update" path by adding rows as new
notes first, then opening the resolver for any duplicates.
"""

from __future__ import annotations

import csv
from pathlib import Path

from aqt.qt import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)


class MergeMateImportDialog(QDialog):
    def __init__(self, parent, mw, import_callback) -> None:
        super().__init__(parent)
        self.mw = mw
        self.import_callback = import_callback
        self.rows: list[list[str]] = []
        self.note_models = _note_types(mw.col)
        self.field_mapping_combos: dict[str, QComboBox] = {}

        self.setWindowTitle("Anki Merge Mate Import")
        self.resize(920, 680)

        root = QVBoxLayout(self)

        form = QFormLayout()
        file_row = QHBoxLayout()
        self.file_path = QLineEdit()
        browse = QPushButton("Browse")
        browse.clicked.connect(self._browse)
        file_row.addWidget(self.file_path, 1)
        file_row.addWidget(browse)
        form.addRow("File", file_row)

        self.delimiter_combo = QComboBox()
        self.delimiter_combo.addItem("Tab", "\t")
        self.delimiter_combo.addItem("Comma", ",")
        self.delimiter_combo.addItem("Semicolon", ";")
        self.delimiter_combo.currentIndexChanged.connect(self._reload_preview)
        form.addRow("Field separator", self.delimiter_combo)

        self.note_type_combo = QComboBox()
        for model in self.note_models:
            self.note_type_combo.addItem(model["name"], model["id"])
        self.note_type_combo.currentIndexChanged.connect(self._refresh_field_mapping)
        form.addRow("Note type", self.note_type_combo)

        self.deck_combo = QComboBox()
        for deck in _decks(mw.col):
            self.deck_combo.addItem(deck["name"], deck["id"])
        form.addRow("Deck", self.deck_combo)

        self.has_header_check = QCheckBox("First row contains field names")
        self.has_header_check.toggled.connect(self._reload_preview)
        form.addRow(self.has_header_check)

        root.addLayout(form)

        mapping_group = QGroupBox("Field mapping")
        self.mapping_form = QFormLayout(mapping_group)
        root.addWidget(mapping_group)

        root.addWidget(
            QLabel(
                "Anki Merge Mate imports these rows as new notes first, then opens the duplicate resolver. "
                "This prevents Anki from silently updating existing notes."
            )
        )

        self.preview = QTableWidget(0, 0)
        root.addWidget(self.preview, 1)

        self.status = QLabel("")
        root.addWidget(self.status)

        buttons = QDialogButtonBox()
        import_button = buttons.addButton(
            "Import with Anki Merge Mate",
            _enum(QDialogButtonBox, "ButtonRole", "AcceptRole"),
        )
        cancel_button = buttons.addButton(
            _enum(QDialogButtonBox, "StandardButton", "Cancel")
        )
        import_button.clicked.connect(self._import)
        cancel_button.clicked.connect(self.reject)
        root.addWidget(buttons)

    def _browse(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Choose Text File",
            "",
            "Text files (*.txt *.tsv *.csv);;All files (*.*)",
        )
        if path:
            self.file_path.setText(path)
            self._reload_preview()

    def _reload_preview(self) -> None:
        path = self.file_path.text().strip()
        if not path:
            return

        try:
            self.rows = _read_rows(path, self.delimiter_combo.currentData())
        except Exception as exc:
            self.status.setText(f"Could not read file: {exc}")
            self.rows = []
            self.preview.setRowCount(0)
            self.preview.setColumnCount(0)
            return

        preview_rows = self._data_rows()[:10]
        column_count = max((len(row) for row in preview_rows), default=0)
        self.preview.setColumnCount(column_count)
        self.preview.setRowCount(len(preview_rows))
        self.preview.setHorizontalHeaderLabels([str(index + 1) for index in range(column_count)])

        for row_index, row in enumerate(preview_rows):
            for col_index in range(column_count):
                value = row[col_index] if col_index < len(row) else ""
                self.preview.setItem(row_index, col_index, QTableWidgetItem(value))

        total = len(self._data_rows())
        self.status.setText(f"{total} row(s) ready to import.")
        self._refresh_field_mapping()

    def _data_rows(self) -> list[list[str]]:
        if self.has_header_check.isChecked():
            return self.rows[1:]
        return self.rows

    def _import(self) -> None:
        if not self.rows:
            self._reload_preview()

        rows = self._data_rows()
        if not rows:
            QMessageBox.warning(self, "Anki Merge Mate Import", "No rows to import.")
            return

        model_id = self.note_type_combo.currentData()
        deck_id = self.deck_combo.currentData()
        if model_id is None or deck_id is None:
            QMessageBox.warning(self, "Anki Merge Mate Import", "Choose a note type and deck.")
            return

        field_mapping = self._field_mapping()
        if not field_mapping:
            QMessageBox.warning(self, "Anki Merge Mate Import", "Map at least one Anki field to a file column.")
            return

        created_ids, errors = self.import_callback(
            int(model_id),
            int(deck_id),
            rows,
            field_mapping,
        )

        if created_ids:
            self.accept()
            return

        if errors:
            QMessageBox.warning(
                self,
                "Anki Merge Mate Import",
                "\n".join(errors[:10]),
            )
            return

        QMessageBox.warning(self, "Anki Merge Mate Import", "No notes were imported.")

    def _refresh_field_mapping(self) -> None:
        previous = self._field_mapping()
        _clear_form(self.mapping_form)
        self.field_mapping_combos = {}

        fields = self._current_field_names()
        column_labels = self._column_labels()

        if not fields:
            self.mapping_form.addRow(QLabel("No fields found for this note type."))
            return

        for field_index, field_name in enumerate(fields):
            combo = QComboBox()
            combo.addItem("(Nothing)", None)
            for column_index, label in enumerate(column_labels):
                combo.addItem(label, column_index)

            default_column = previous.get(field_name)
            if default_column is None:
                default_column = self._guessed_column_for_field(field_name, field_index)
            _set_combo_data(combo, default_column)

            self.mapping_form.addRow(field_name, combo)
            self.field_mapping_combos[field_name] = combo

    def _field_mapping(self) -> dict[str, int]:
        mapping = {}
        for field_name, combo in self.field_mapping_combos.items():
            column_index = combo.currentData()
            if column_index is not None:
                mapping[field_name] = int(column_index)
        return mapping

    def _current_field_names(self) -> list[str]:
        model_id = self.note_type_combo.currentData()
        for model in self.note_models:
            if model["id"] == model_id:
                return list(model.get("fields", []))
        return []

    def _column_labels(self) -> list[str]:
        rows = self.rows
        if not rows:
            return []

        source = rows[0] if self.has_header_check.isChecked() else self._data_rows()[0]
        labels = []
        for index, value in enumerate(source):
            preview = str(value).strip().replace("\n", " ")
            if len(preview) > 32:
                preview = preview[:29] + "..."
            labels.append(f"{index + 1}: {preview}" if preview else str(index + 1))
        return labels

    def _guessed_column_for_field(self, field_name: str, field_index: int) -> int | None:
        headers = self.rows[0] if self.has_header_check.isChecked() and self.rows else []
        for column_index, header in enumerate(headers):
            if str(header).strip().lower() == field_name.lower():
                return column_index

        column_count = len(self._column_labels())
        if field_index < column_count:
            return field_index
        return None


def _read_rows(path: str, delimiter: str) -> list[list[str]]:
    with Path(path).open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.reader(handle, delimiter=delimiter)
        return [row for row in reader if row and any(cell.strip() for cell in row)]


def _note_types(col) -> list[dict]:
    try:
        models = col.models.all()
    except Exception:
        models = []
    out = []
    for model in models:
        name = str(model.get("name", ""))
        if name:
            out.append(
                {
                    "id": int(model["id"]),
                    "name": name,
                    "fields": [str(field.get("name", "")) for field in model.get("flds", [])],
                }
            )
    return sorted(out, key=lambda item: item["name"].lower())


def _decks(col) -> list[dict]:
    try:
        decks = col.decks.all_names_and_ids()
    except Exception:
        decks = []

    out = []
    for deck in decks:
        try:
            out.append({"id": int(deck.id), "name": str(deck.name)})
        except Exception:
            try:
                out.append({"id": int(deck["id"]), "name": str(deck["name"])})
            except Exception:
                pass
    return sorted(out, key=lambda item: item["name"].lower())


def _enum(owner, group_name: str, value_name: str):
    group = getattr(owner, group_name, None)
    if group is not None and hasattr(group, value_name):
        return getattr(group, value_name)
    return getattr(owner, value_name)


def _clear_form(form: QFormLayout) -> None:
    while form.count():
        item = form.takeAt(0)
        widget = item.widget()
        layout = item.layout()
        if widget is not None:
            widget.deleteLater()
        if layout is not None:
            while layout.count():
                child = layout.takeAt(0)
                if child.widget() is not None:
                    child.widget().deleteLater()


def _set_combo_data(combo: QComboBox, value) -> None:
    index = combo.findData(value)
    combo.setCurrentIndex(index if index >= 0 else 0)
