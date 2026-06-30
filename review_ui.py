"""Qt review dialog for Anki Merge Mate."""

from __future__ import annotations

from typing import Callable

from aqt.qt import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
    Qt,
)

from .models import (
    ACTION_KEEP_BOTH,
    ACTION_LABELS,
    ACTION_MERGE_FIELDS,
    ACTION_OVERWRITE_EXISTING,
    ACTION_SKIP_NEW,
    MERGE_CUSTOM,
    MERGE_LABELS,
    MERGE_APPEND_NEW,
    MERGE_KEEP_EXISTING,
    MERGE_PREPEND_NEW,
    MERGE_USE_NEW,
    DuplicateConflict,
)


class ReviewDialog(QDialog):
    def __init__(
        self,
        parent,
        conflicts: list[DuplicateConflict],
        apply_callback: Callable[[list[DuplicateConflict]], None],
        source_label: str,
        cancel_callback: Callable[[list[DuplicateConflict]], None] | None = None,
        cancel_message: str | None = None,
    ) -> None:
        super().__init__(parent)
        self.conflicts = conflicts
        self.apply_callback = apply_callback
        self.cancel_callback = cancel_callback
        self.cancel_message = cancel_message
        self.current_index = 0
        self._loading = False

        self.setWindowTitle("Anki Merge Mate")
        self.resize(1180, 720)

        root = QVBoxLayout(self)
        root.addWidget(
            QLabel(
                f"Anki Merge Mate found {len(conflicts)} possible duplicate conflict(s) from {source_label}."
            )
        )

        splitter = QSplitter(_enum(Qt, "Orientation", "Horizontal"))
        root.addWidget(splitter, 1)

        self.conflict_table = self._build_conflict_table()
        splitter.addWidget(self.conflict_table)

        detail = QWidget()
        detail_layout = QVBoxLayout(detail)
        splitter.addWidget(detail)
        splitter.setStretchFactor(0, 2)
        splitter.setStretchFactor(1, 5)

        self.meta_label = QLabel("")
        self.meta_label.setWordWrap(True)
        detail_layout.addWidget(self.meta_label)

        action_box = QGroupBox("Decision")
        action_layout = QHBoxLayout(action_box)
        self.action_combo = QComboBox()
        for action, label in ACTION_LABELS.items():
            self.action_combo.addItem(label, action)
        self.action_combo.currentIndexChanged.connect(self._action_changed)
        action_layout.addWidget(QLabel("Action"))
        action_layout.addWidget(self.action_combo, 1)
        detail_layout.addWidget(action_box)

        self.field_table = self._build_field_table()
        detail_layout.addWidget(self.field_table, 1)

        button_row = QHBoxLayout()
        keep_all = QPushButton("Keep All")
        keep_all.clicked.connect(lambda: self._bulk_action(ACTION_KEEP_BOTH))
        button_row.addWidget(keep_all)

        skip_all = QPushButton("Skip All New Notes")
        skip_all.clicked.connect(lambda: self._bulk_action(ACTION_SKIP_NEW))
        button_row.addWidget(skip_all)
        button_row.addStretch(1)
        detail_layout.addLayout(button_row)

        buttons = QDialogButtonBox()
        apply_button = buttons.addButton(
            "Apply Decisions",
            _enum(QDialogButtonBox, "ButtonRole", "AcceptRole"),
        )
        cancel_button = buttons.addButton(
            _enum(QDialogButtonBox, "StandardButton", "Cancel")
        )
        apply_button.clicked.connect(self._apply)
        cancel_button.clicked.connect(self.reject)
        root.addWidget(buttons)

        if self.conflicts:
            self.conflict_table.selectRow(0)
            self._load_conflict(0)

    def _build_conflict_table(self) -> QTableWidget:
        table = QTableWidget(len(self.conflicts), 6)
        table.setHorizontalHeaderLabels(
            ["Action", "Score", "Reason", "New note", "Existing note", "Note type"]
        )
        table.setSelectionBehavior(
            _enum(QAbstractItemView, "SelectionBehavior", "SelectRows")
        )
        table.setSelectionMode(
            _enum(QAbstractItemView, "SelectionMode", "SingleSelection")
        )
        table.setEditTriggers(
            _enum(QAbstractItemView, "EditTrigger", "NoEditTriggers")
        )
        table.verticalHeader().setVisible(False)
        table.horizontalHeader().setSectionResizeMode(
            _enum(QHeaderView, "ResizeMode", "ResizeToContents")
        )
        table.horizontalHeader().setSectionResizeMode(
            2,
            _enum(QHeaderView, "ResizeMode", "Stretch"),
        )

        for row, conflict in enumerate(self.conflicts):
            values = [
                ACTION_LABELS.get(conflict.selected_action, conflict.selected_action),
                f"{conflict.match_score:.2f}",
                conflict.match_reason,
                str(conflict.new_note_id),
                str(conflict.existing_note_id),
                conflict.note_type_name,
            ]
            for col, value in enumerate(values):
                item = QTableWidgetItem(value)
                table.setItem(row, col, item)

        table.itemSelectionChanged.connect(self._selection_changed)
        return table

    def _build_field_table(self) -> QTableWidget:
        table = QTableWidget(0, 6)
        table.setHorizontalHeaderLabels(
            ["Field", "Existing", "New", "Merge mode", "Custom result", "Result preview"]
        )
        table.horizontalHeader().setSectionResizeMode(
            _enum(QHeaderView, "ResizeMode", "ResizeToContents")
        )
        table.horizontalHeader().setSectionResizeMode(
            1,
            _enum(QHeaderView, "ResizeMode", "Stretch"),
        )
        table.horizontalHeader().setSectionResizeMode(
            2,
            _enum(QHeaderView, "ResizeMode", "Stretch"),
        )
        table.horizontalHeader().setSectionResizeMode(
            4,
            _enum(QHeaderView, "ResizeMode", "Stretch"),
        )
        table.horizontalHeader().setSectionResizeMode(
            5,
            _enum(QHeaderView, "ResizeMode", "Stretch"),
        )
        table.verticalHeader().setVisible(False)
        table.setWordWrap(True)
        return table

    def _selection_changed(self) -> None:
        selected = self.conflict_table.selectionModel().selectedRows()
        if not selected:
            return
        self._save_current_merge_plan()
        self._load_conflict(selected[0].row())

    def _load_conflict(self, index: int) -> None:
        self._loading = True
        self.current_index = index
        conflict = self.conflicts[index]
        self.meta_label.setText(
            self._meta_text(conflict)
        )

        action_index = self.action_combo.findData(conflict.selected_action)
        self.action_combo.setCurrentIndex(action_index if action_index >= 0 else 0)

        field_names = sorted(set(conflict.existing_fields) | set(conflict.new_fields))
        self.field_table.setRowCount(len(field_names))
        for row, field_name in enumerate(field_names):
            existing = conflict.existing_fields.get(field_name, "")
            new = conflict.new_fields.get(field_name, "")

            self.field_table.setItem(row, 0, QTableWidgetItem(field_name))
            self.field_table.setItem(row, 1, QTableWidgetItem(existing))
            self.field_table.setItem(row, 2, QTableWidgetItem(new))

            combo = QComboBox()
            for mode, label in MERGE_LABELS.items():
                combo.addItem(label, mode)
            mode = conflict.merge_plan.get(field_name, "keep_existing")
            combo_index = combo.findData(mode)
            combo.setCurrentIndex(combo_index if combo_index >= 0 else 0)
            combo.currentIndexChanged.connect(self._refresh_result_previews)
            self.field_table.setCellWidget(row, 3, combo)

            custom = conflict.custom_values.get(field_name, existing)
            custom_item = QTableWidgetItem(custom)
            self.field_table.setItem(row, 4, custom_item)
            result_item = QTableWidgetItem("")
            result_item.setFlags(result_item.flags() & ~_enum(Qt, "ItemFlag", "ItemIsEditable"))
            self.field_table.setItem(row, 5, result_item)

        self._set_merge_enabled(conflict.selected_action == ACTION_MERGE_FIELDS)
        self.field_table.itemChanged.connect(self._field_item_changed)
        self._refresh_result_previews()
        self._loading = False

    def _action_changed(self) -> None:
        if self._loading:
            return
        conflict = self.conflicts[self.current_index]
        conflict.selected_action = self.action_combo.currentData()
        self.conflict_table.item(self.current_index, 0).setText(
            ACTION_LABELS.get(conflict.selected_action, conflict.selected_action)
        )
        self._set_merge_enabled(conflict.selected_action == ACTION_MERGE_FIELDS)

    def _set_merge_enabled(self, enabled: bool) -> None:
        self.field_table.setEnabled(enabled)

    def _field_item_changed(self, item: QTableWidgetItem) -> None:
        if self._loading:
            return
        if item.column() == 4:
            self._refresh_result_previews()

    def _refresh_result_previews(self) -> None:
        if self._loading:
            return
        for row in range(self.field_table.rowCount()):
            existing_item = self.field_table.item(row, 1)
            new_item = self.field_table.item(row, 2)
            custom_item = self.field_table.item(row, 4)
            result_item = self.field_table.item(row, 5)
            combo = self.field_table.cellWidget(row, 3)
            if not all([existing_item, new_item, custom_item, result_item, combo]):
                continue
            result_item.setText(
                _merged_preview(
                    existing_item.text(),
                    new_item.text(),
                    combo.currentData(),
                    custom_item.text(),
                )
            )

    def _save_current_merge_plan(self) -> None:
        if not self.conflicts:
            return
        conflict = self.conflicts[self.current_index]
        if self.action_combo.currentData():
            conflict.selected_action = self.action_combo.currentData()

        for row in range(self.field_table.rowCount()):
            field_item = self.field_table.item(row, 0)
            custom_item = self.field_table.item(row, 4)
            combo = self.field_table.cellWidget(row, 3)
            if field_item is None or combo is None:
                continue
            field_name = field_item.text()
            conflict.merge_plan[field_name] = combo.currentData()
            if combo.currentData() == MERGE_CUSTOM and custom_item is not None:
                conflict.custom_values[field_name] = custom_item.text()

    def _bulk_action(self, action: str) -> None:
        for row, conflict in enumerate(self.conflicts):
            conflict.selected_action = action
            self.conflict_table.item(row, 0).setText(ACTION_LABELS.get(action, action))
        self._load_conflict(self.current_index)

    def _apply(self) -> None:
        self._save_current_merge_plan()
        destructive = [
            conflict
            for conflict in self.conflicts
            if conflict.selected_action in {
                ACTION_OVERWRITE_EXISTING,
                ACTION_SKIP_NEW,
                ACTION_MERGE_FIELDS,
            }
        ]
        if destructive:
            answer = QMessageBox.question(
                self,
                "Apply Anki Merge Mate Decisions",
                (
                    f"{len(destructive)} decision(s) will update existing notes or delete newly imported notes. "
                    "These changes should be undoable through Anki. Apply now?"
                ),
                _enum(QMessageBox, "StandardButton", "Yes")
                | _enum(QMessageBox, "StandardButton", "No"),
                _enum(QMessageBox, "StandardButton", "No"),
            )
            if answer != _enum(QMessageBox, "StandardButton", "Yes"):
                return

        self.apply_callback(self.conflicts)
        self.accept()

    def reject(self) -> None:
        if self.cancel_callback and not any(conflict.is_update_conflict for conflict in self.conflicts):
            answer = QMessageBox.question(
                self,
                "Close Anki Merge Mate",
                self.cancel_message
                or "Close without applying decisions and discard the imported notes from this Anki Merge Mate import?",
                _enum(QMessageBox, "StandardButton", "Yes")
                | _enum(QMessageBox, "StandardButton", "No")
                | _enum(QMessageBox, "StandardButton", "Cancel"),
                _enum(QMessageBox, "StandardButton", "Yes"),
            )
            if answer == _enum(QMessageBox, "StandardButton", "Cancel"):
                return
            if answer == _enum(QMessageBox, "StandardButton", "Yes"):
                self.cancel_callback(self.conflicts)
            super().reject()
            return

        updated_conflicts = [
            conflict for conflict in self.conflicts if conflict.is_update_conflict
        ]
        if updated_conflicts:
            answer = QMessageBox.question(
                self,
                "Close Anki Merge Mate",
                (
                    f"Anki already updated {len(updated_conflicts)} existing note(s) during import. "
                    "Restore their original values before closing?"
                ),
                _enum(QMessageBox, "StandardButton", "Yes")
                | _enum(QMessageBox, "StandardButton", "No")
                | _enum(QMessageBox, "StandardButton", "Cancel"),
                _enum(QMessageBox, "StandardButton", "Yes"),
            )
            if answer == _enum(QMessageBox, "StandardButton", "Cancel"):
                return
            if answer == _enum(QMessageBox, "StandardButton", "Yes") and self.cancel_callback:
                self.cancel_callback(updated_conflicts)

        super().reject()

    def _meta_text(self, conflict: DuplicateConflict) -> str:
        if conflict.is_update_conflict:
            return (
                "Anki updated note {note_id} during import. The left value is the note before import; "
                "the right value is the imported update. Reason: {reason}. Changed fields: {fields}."
            ).format(
                note_id=conflict.existing_note_id,
                reason=conflict.match_reason,
                fields=", ".join(conflict.matched_fields) or "unknown",
            )

        return (
            "New note {new_id} in {new_deck} matched existing note {existing_id} in {existing_deck}. "
            "Reason: {reason}. Matched fields: {fields}."
        ).format(
            new_id=conflict.new_note_id,
            new_deck=conflict.deck_name or "unknown deck",
            existing_id=conflict.existing_note_id,
            existing_deck=conflict.existing_deck_name or "unknown deck",
            reason=conflict.match_reason,
            fields=", ".join(conflict.matched_fields) or "unknown",
        )


def _enum(owner, group_name: str, value_name: str):
    group = getattr(owner, group_name, None)
    if group is not None and hasattr(group, value_name):
        return getattr(group, value_name)
    return getattr(owner, value_name)


def _merged_preview(existing_value: str, new_value: str, mode: str, custom_value: str) -> str:
    if mode == MERGE_KEEP_EXISTING:
        return existing_value
    if mode == MERGE_USE_NEW:
        return new_value
    if mode == MERGE_APPEND_NEW:
        if not existing_value:
            return new_value
        if not new_value or new_value in existing_value:
            return existing_value
        return f"{existing_value}<br>{new_value}"
    if mode == MERGE_PREPEND_NEW:
        if not existing_value:
            return new_value
        if not new_value or new_value in existing_value:
            return existing_value
        return f"{new_value}<br>{existing_value}"
    if mode == MERGE_CUSTOM:
        return custom_value
    return existing_value
