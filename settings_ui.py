"""User-friendly settings dialog for Anki Merge Mate."""

from __future__ import annotations

from copy import deepcopy

from aqt.qt import (
    QAbstractSpinBox,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
    Qt,
)

from .config import DEFAULT_CONFIG
from .models import ACTION_LABELS


class SettingsDialog(QDialog):
    def __init__(self, parent, mw, config: dict, addon_module: str) -> None:
        super().__init__(parent)
        self.mw = mw
        self.addon_module = addon_module
        self.config = deepcopy(config)
        self.note_models = _note_type_models(mw.col)
        self.current_note_type = ""

        self.setWindowTitle("Anki Merge Mate Settings")
        self.resize(900, 720)

        root = QVBoxLayout(self)
        tabs = QTabWidget()
        tabs.addTab(self._build_general_tab(), "General")
        tabs.addTab(self._build_matching_tab(), "Matching")
        tabs.addTab(self._build_note_types_tab(), "Note Types")
        root.addWidget(tabs, 1)

        buttons = QDialogButtonBox(
            _enum(QDialogButtonBox, "StandardButton", "Ok")
            | _enum(QDialogButtonBox, "StandardButton", "Cancel")
        )
        restore = QPushButton("Restore Defaults")
        buttons.addButton(restore, _enum(QDialogButtonBox, "ButtonRole", "ResetRole"))
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)
        restore.clicked.connect(self._restore_defaults)
        root.addWidget(buttons)

        self._load_general()
        self._load_matching()
        self._load_note_type_names()

    def _build_general_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)

        behavior = QGroupBox("Behavior")
        form = QFormLayout(behavior)
        self.enabled_check = QCheckBox("Enable Anki Merge Mate")
        self.auto_review_check = QCheckBox("Open resolver automatically after import")
        self.home_button_check = QCheckBox("Show Merge Mate Import button on Anki home screen")
        self.match_across_types_check = QCheckBox("Compare across different note types")
        self.compare_batch_check = QCheckBox("Detect duplicates inside the imported batch")
        form.addRow(self.enabled_check)
        form.addRow(self.auto_review_check)
        form.addRow(self.home_button_check)
        form.addRow(self.match_across_types_check)
        form.addRow(self.compare_batch_check)

        self.recent_minutes_spin = _spin_box(1, 1440)
        self.max_candidates_spin = _spin_box(1, 50)
        self.delay_spin = _spin_box(0, 10000)
        form.addRow("Recent notes window, minutes", self.recent_minutes_spin)
        form.addRow("Maximum candidates per new note", self.max_candidates_spin)
        form.addRow("Auto-open delay, milliseconds", self.delay_spin)

        self.default_action_combo = QComboBox()
        for action, label in ACTION_LABELS.items():
            self.default_action_combo.addItem(label, action)
        form.addRow("Default decision", self.default_action_combo)
        layout.addWidget(behavior)

        safety = QGroupBox("Safety and Audit")
        safety_form = QFormLayout(safety)
        self.audit_tags_check = QCheckBox("Add Merge Mate tags to affected notes")
        self.audit_log_check = QCheckBox("Write audit log in user_files")
        safety_form.addRow(self.audit_tags_check)
        safety_form.addRow(self.audit_log_check)
        layout.addWidget(safety)

        layout.addStretch(1)
        return tab

    def _build_matching_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)

        matching = QGroupBox("What should count as a possible duplicate?")
        form = QFormLayout(matching)
        form.addRow(
            QLabel(
                "For Basic notes, Front/source means the Front field and "
                "Back/meaning means the Back field. Custom note types can be mapped on the Note Types tab."
            )
        )
        self.exact_source_meaning_check = QCheckBox("Front/source and Back/meaning both match")
        self.exact_source_check = QCheckBox("Front/source field matches")
        self.exact_meaning_check = QCheckBox("Back/meaning field matches")
        self.exact_reading_check = QCheckBox("Reading or pronunciation field matches")
        self.exact_extra_check = QCheckBox("Example or extra field matches")
        self.fuzzy_check = QCheckBox("Similar Front/source text")
        self.synonym_check = QCheckBox("Synonyms from my list match")
        for checkbox in (
            self.exact_source_meaning_check,
            self.exact_source_check,
            self.exact_meaning_check,
            self.exact_reading_check,
            self.exact_extra_check,
            self.fuzzy_check,
            self.synonym_check,
        ):
            form.addRow(checkbox)

        self.fuzzy_threshold_spin = QDoubleSpinBox()
        self.fuzzy_threshold_spin.setRange(0.50, 1.00)
        self.fuzzy_threshold_spin.setDecimals(2)
        self.fuzzy_threshold_spin.setSingleStep(0.01)
        form.addRow("Similar-text threshold", self.fuzzy_threshold_spin)
        layout.addWidget(matching)

        normalization = QGroupBox("How text is compared")
        norm_form = QFormLayout(normalization)
        self.strip_html_check = QCheckBox("Ignore HTML tags")
        self.strip_sound_refs_check = QCheckBox("Ignore [sound:...] references")
        self.case_fold_check = QCheckBox("Ignore letter case")
        self.trim_check = QCheckBox("Trim leading and trailing spaces")
        self.collapse_whitespace_check = QCheckBox("Collapse repeated spaces")
        self.strip_punctuation_check = QCheckBox("Ignore punctuation")
        self.strip_accents_check = QCheckBox("Ignore accents/diacritics")
        for checkbox in (
            self.strip_html_check,
            self.strip_sound_refs_check,
            self.case_fold_check,
            self.trim_check,
            self.collapse_whitespace_check,
            self.strip_punctuation_check,
            self.strip_accents_check,
        ):
            norm_form.addRow(checkbox)
        layout.addWidget(normalization)

        synonyms = QGroupBox("My synonym lists")
        synonym_layout = QVBoxLayout(synonyms)
        synonym_layout.addWidget(
            QLabel("One entry per line, for example: home: house, dwelling")
        )
        self.synonym_text = QTextEdit()
        self.synonym_text.setAcceptRichText(False)
        synonym_layout.addWidget(self.synonym_text)
        layout.addWidget(synonyms, 1)

        return tab

    def _build_note_types_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)

        top = QHBoxLayout()
        top.addWidget(QLabel("Note type"))
        self.note_type_combo = QComboBox()
        self.note_type_combo.currentIndexChanged.connect(self._note_type_changed)
        top.addWidget(self.note_type_combo, 1)
        self.auto_guess_button = QPushButton("Guess Fields")
        self.auto_guess_button.clicked.connect(self._guess_fields)
        top.addWidget(self.auto_guess_button)
        layout.addLayout(top)

        self.custom_note_type_check = QCheckBox("Use custom field mapping for this note type")
        self.custom_note_type_check.toggled.connect(self._custom_note_type_toggled)
        layout.addWidget(self.custom_note_type_check)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        content = QWidget()
        content_layout = QVBoxLayout(content)

        self.source_fields = FieldChecklist("Front / word / source fields")
        self.meaning_fields = FieldChecklist("Back / meaning / translation fields")
        self.reading_fields = FieldChecklist("Reading / pronunciation fields")
        self.extra_fields = FieldChecklist("Extra match fields")
        self.protected_fields = FieldChecklist("Never overwrite these fields")
        self.excluded_merge_fields = FieldChecklist("Exclude these fields from merge")

        for widget in (
            self.source_fields,
            self.meaning_fields,
            self.reading_fields,
            self.extra_fields,
            self.protected_fields,
            self.excluded_merge_fields,
        ):
            content_layout.addWidget(widget)

        content_layout.addStretch(1)
        scroll.setWidget(content)
        layout.addWidget(scroll, 1)

        return tab

    def _load_general(self) -> None:
        self.enabled_check.setChecked(bool(self.config.get("enabled", True)))
        self.auto_review_check.setChecked(bool(self.config.get("auto_review_after_import", True)))
        self.home_button_check.setChecked(bool(self.config.get("show_home_import_button", True)))
        self.match_across_types_check.setChecked(bool(self.config.get("match_across_note_types", False)))
        self.compare_batch_check.setChecked(bool(self.config.get("compare_with_import_batch", False)))
        self.recent_minutes_spin.setValue(int(self.config.get("recent_import_minutes", 30)))
        self.max_candidates_spin.setValue(int(self.config.get("max_candidates_per_new_note", 8)))
        self.delay_spin.setValue(int(self.config.get("post_import_review_delay_ms", 350)))
        self.audit_tags_check.setChecked(bool(self.config.get("add_audit_tags", True)))
        self.audit_log_check.setChecked(bool(self.config.get("write_audit_log", True)))
        _set_combo_value(
            self.default_action_combo,
            self.config.get("default_action", "keep_both"),
        )

    def _load_matching(self) -> None:
        matching = self.config.get("matching", {})
        self.exact_source_meaning_check.setChecked(bool(matching.get("exact_source_and_meaning", True)))
        self.exact_source_check.setChecked(bool(matching.get("exact_source", True)))
        self.exact_meaning_check.setChecked(bool(matching.get("exact_meaning", True)))
        self.exact_reading_check.setChecked(bool(matching.get("exact_reading", False)))
        self.exact_extra_check.setChecked(bool(matching.get("exact_extra", False)))
        self.fuzzy_check.setChecked(bool(matching.get("fuzzy_enabled", False)))
        self.synonym_check.setChecked(bool(matching.get("synonym_enabled", False)))
        self.fuzzy_threshold_spin.setValue(float(matching.get("fuzzy_threshold", 0.92)))

        norm = self.config.get("normalization", {})
        self.strip_html_check.setChecked(bool(norm.get("strip_html", True)))
        self.strip_sound_refs_check.setChecked(bool(norm.get("strip_sound_refs", True)))
        self.case_fold_check.setChecked(bool(norm.get("case_fold", True)))
        self.trim_check.setChecked(bool(norm.get("trim", True)))
        self.collapse_whitespace_check.setChecked(bool(norm.get("collapse_whitespace", True)))
        self.strip_punctuation_check.setChecked(bool(norm.get("strip_punctuation", False)))
        self.strip_accents_check.setChecked(bool(norm.get("strip_accents", False)))
        self.synonym_text.setPlainText(_synonyms_to_text(self.config.get("synonyms", {})))

    def _load_note_type_names(self) -> None:
        self.note_type_combo.blockSignals(True)
        self.note_type_combo.clear()
        for model in self.note_models:
            self.note_type_combo.addItem(model["name"], model["name"])
        self.note_type_combo.blockSignals(False)

        if self.note_models:
            self.note_type_combo.setCurrentIndex(0)
            self._load_note_type(self.note_models[0]["name"])
        else:
            self.custom_note_type_check.setEnabled(False)
            self.auto_guess_button.setEnabled(False)

    def _load_note_type(self, note_type_name: str) -> None:
        self.current_note_type = note_type_name
        model = self._model_by_name(note_type_name)
        field_names = model.get("fields", []) if model else []
        settings = self.config.get("note_type_settings", {}).get(note_type_name)
        has_custom = settings is not None
        settings = settings or {}

        self.custom_note_type_check.blockSignals(True)
        self.custom_note_type_check.setChecked(has_custom)
        self.custom_note_type_check.blockSignals(False)

        for checklist, key in (
            (self.source_fields, "source_fields"),
            (self.meaning_fields, "meaning_fields"),
            (self.reading_fields, "reading_fields"),
            (self.extra_fields, "extra_match_fields"),
            (self.protected_fields, "protected_fields"),
            (self.excluded_merge_fields, "excluded_merge_fields"),
        ):
            checklist.set_fields(field_names, settings.get(key, []))

        self._set_note_type_controls_enabled(has_custom)

    def _save_current_note_type(self) -> None:
        note_type_name = self.current_note_type
        if not note_type_name:
            return

        note_type_settings = self.config.setdefault("note_type_settings", {})
        if not self.custom_note_type_check.isChecked():
            if note_type_name in note_type_settings:
                del note_type_settings[note_type_name]
            return

        note_type_settings[note_type_name] = {
            "source_fields": self.source_fields.checked_fields(),
            "meaning_fields": self.meaning_fields.checked_fields(),
            "reading_fields": self.reading_fields.checked_fields(),
            "extra_match_fields": self.extra_fields.checked_fields(),
            "protected_fields": self.protected_fields.checked_fields(),
            "excluded_merge_fields": self.excluded_merge_fields.checked_fields(),
        }

    def _note_type_changed(self) -> None:
        self._save_current_note_type()
        note_type_name = self.note_type_combo.currentData()
        if note_type_name:
            self._load_note_type(note_type_name)

    def _custom_note_type_toggled(self, checked: bool) -> None:
        self._set_note_type_controls_enabled(checked)
        if checked and self.current_note_type:
            self._guess_fields()

    def _set_note_type_controls_enabled(self, enabled: bool) -> None:
        for widget in (
            self.source_fields,
            self.meaning_fields,
            self.reading_fields,
            self.extra_fields,
            self.protected_fields,
            self.excluded_merge_fields,
            self.auto_guess_button,
        ):
            widget.setEnabled(enabled)

    def _guess_fields(self) -> None:
        model = self._model_by_name(self.current_note_type)
        if not model:
            return
        fields = model.get("fields", [])
        hints = self.config.get("field_name_hints", DEFAULT_CONFIG["field_name_hints"])
        self.source_fields.check_by_hints(fields, hints.get("source", []), fallback_index=0)
        self.meaning_fields.check_by_hints(fields, hints.get("meaning", []), fallback_index=1)
        self.reading_fields.check_by_hints(fields, hints.get("reading", []), fallback_index=None)
        self.extra_fields.check_by_hints(fields, hints.get("extra", []), fallback_index=None)

    def _model_by_name(self, note_type_name: str) -> dict | None:
        for model in self.note_models:
            if model["name"] == note_type_name:
                return model
        return None

    def _store_general(self) -> None:
        self.config["enabled"] = self.enabled_check.isChecked()
        self.config["auto_review_after_import"] = self.auto_review_check.isChecked()
        self.config["show_home_import_button"] = self.home_button_check.isChecked()
        self.config["match_across_note_types"] = self.match_across_types_check.isChecked()
        self.config["compare_with_import_batch"] = self.compare_batch_check.isChecked()
        self.config["recent_import_minutes"] = self.recent_minutes_spin.value()
        self.config["max_candidates_per_new_note"] = self.max_candidates_spin.value()
        self.config["post_import_review_delay_ms"] = self.delay_spin.value()
        self.config["default_action"] = self.default_action_combo.currentData()
        self.config["add_audit_tags"] = self.audit_tags_check.isChecked()
        self.config["write_audit_log"] = self.audit_log_check.isChecked()

    def _store_matching(self) -> None:
        self.config.setdefault("matching", {})
        matching = self.config["matching"]
        matching["exact_source_and_meaning"] = self.exact_source_meaning_check.isChecked()
        matching["exact_source"] = self.exact_source_check.isChecked()
        matching["exact_meaning"] = self.exact_meaning_check.isChecked()
        matching["exact_reading"] = self.exact_reading_check.isChecked()
        matching["exact_extra"] = self.exact_extra_check.isChecked()
        matching["fuzzy_enabled"] = self.fuzzy_check.isChecked()
        matching["synonym_enabled"] = self.synonym_check.isChecked()
        matching["fuzzy_threshold"] = self.fuzzy_threshold_spin.value()

        self.config.setdefault("normalization", {})
        norm = self.config["normalization"]
        norm["strip_html"] = self.strip_html_check.isChecked()
        norm["strip_sound_refs"] = self.strip_sound_refs_check.isChecked()
        norm["case_fold"] = self.case_fold_check.isChecked()
        norm["trim"] = self.trim_check.isChecked()
        norm["collapse_whitespace"] = self.collapse_whitespace_check.isChecked()
        norm["strip_punctuation"] = self.strip_punctuation_check.isChecked()
        norm["strip_accents"] = self.strip_accents_check.isChecked()
        self.config["synonyms"] = _text_to_synonyms(self.synonym_text.toPlainText())

    def _accept(self) -> None:
        self._save_current_note_type()
        self._store_general()
        self._store_matching()
        self.mw.addonManager.writeConfig(self.addon_module, self.config)
        QMessageBox.information(self, "Anki Merge Mate Settings", "Settings saved.")
        self.accept()

    def _restore_defaults(self) -> None:
        answer = QMessageBox.question(
            self,
            "Restore Anki Merge Mate Defaults",
            "Restore Anki Merge Mate settings to their defaults?",
            _enum(QMessageBox, "StandardButton", "Yes")
            | _enum(QMessageBox, "StandardButton", "No"),
            _enum(QMessageBox, "StandardButton", "No"),
        )
        if answer != _enum(QMessageBox, "StandardButton", "Yes"):
            return
        self.config = deepcopy(DEFAULT_CONFIG)
        self._load_general()
        self._load_matching()
        self._load_note_type_names()


class FieldChecklist(QGroupBox):
    def __init__(self, title: str) -> None:
        super().__init__(title)
        layout = QVBoxLayout(self)
        self.list_widget = QListWidget()
        self.list_widget.setMinimumHeight(96)
        layout.addWidget(self.list_widget)

    def set_fields(self, field_names: list[str], checked_fields: list[str]) -> None:
        checked = set(checked_fields or [])
        self.list_widget.clear()
        for field_name in field_names:
            item = QListWidgetItem(field_name)
            item.setFlags(item.flags() | _enum(Qt, "ItemFlag", "ItemIsUserCheckable"))
            item.setCheckState(
                _enum(Qt, "CheckState", "Checked")
                if field_name in checked
                else _enum(Qt, "CheckState", "Unchecked")
            )
            self.list_widget.addItem(item)

    def checked_fields(self) -> list[str]:
        fields = []
        for index in range(self.list_widget.count()):
            item = self.list_widget.item(index)
            if item.checkState() == _enum(Qt, "CheckState", "Checked"):
                fields.append(item.text())
        return fields

    def check_by_hints(
        self,
        field_names: list[str],
        hints: list[str],
        fallback_index: int | None,
    ) -> None:
        hint_values = [hint.lower() for hint in hints]
        matches = []
        for field_name in field_names:
            lowered = field_name.lower()
            if any(hint == lowered or hint in lowered for hint in hint_values):
                matches.append(field_name)

        if not matches and fallback_index is not None and fallback_index < len(field_names):
            matches = [field_names[fallback_index]]

        self.set_fields(field_names, matches)


def _note_type_models(col) -> list[dict]:
    try:
        models = col.models.all()
    except Exception:
        models = []

    out = []
    for model in models:
        name = str(model.get("name", ""))
        fields = [str(field.get("name", "")) for field in model.get("flds", [])]
        if name:
            out.append({"name": name, "fields": fields})
    return sorted(out, key=lambda item: item["name"].lower())


def _spin_box(minimum: int, maximum: int) -> QSpinBox:
    widget = QSpinBox()
    widget.setRange(minimum, maximum)
    widget.setButtonSymbols(_enum(QAbstractSpinBox, "ButtonSymbols", "PlusMinus"))
    return widget


def _set_combo_value(combo: QComboBox, value: str) -> None:
    index = combo.findData(value)
    combo.setCurrentIndex(index if index >= 0 else 0)


def _synonyms_to_text(synonyms: dict) -> str:
    lines = []
    for key in sorted(synonyms):
        values = synonyms.get(key, [])
        if isinstance(values, str):
            values = [values]
        lines.append(f"{key}: {', '.join(str(value) for value in values)}")
    return "\n".join(lines)


def _text_to_synonyms(text: str) -> dict[str, list[str]]:
    synonyms = {}
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or ":" not in line:
            continue
        key, raw_values = line.split(":", 1)
        key = key.strip()
        values = [value.strip() for value in raw_values.split(",") if value.strip()]
        if key and values:
            synonyms[key] = values
    return synonyms


def _enum(owner, group_name: str, value_name: str):
    group = getattr(owner, group_name, None)
    if group is not None and hasattr(group, value_name):
        return getattr(group, value_name)
    return getattr(owner, value_name)
