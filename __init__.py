"""Anki Merge Mate for Anki.

Anki Merge Mate lets Anki's import process finish normally, then reviews newly imported
notes against the existing collection.
"""

from __future__ import annotations

from typing import Iterable

from .actions import apply_decisions
from .config import load_config
from .detection import ImportMonitor, recent_note_ids
from .matching import conflicts_from_updated_notes, find_conflicts
from .models import ACTION_SKIP_NEW, ImportChanges

try:
    from aqt import gui_hooks, mw
    from aqt.qt import QAction, QMenu, QTimer
    from aqt.utils import qconnect, showInfo, showWarning

    from .merge_mate_import_ui import MergeMateImportDialog
    from .review_ui import ReviewDialog
    from .settings_ui import SettingsDialog
except Exception:
    gui_hooks = None
    mw = None
    QAction = None
    QMenu = None
    QTimer = None
    qconnect = None
    showInfo = None
    showWarning = None
    MergeMateImportDialog = None
    ReviewDialog = None
    SettingsDialog = None


_monitor: ImportMonitor | None = None
_last_import_note_ids: list[int] = []
_last_import_changes: ImportChanges | None = None
_open_dialog = None
_settings_dialog = None
_merge_mate_import_dialog = None


def _config() -> dict:
    if mw is None:
        return {}
    return load_config(mw, __name__)


def _review_note_ids(
    note_ids: Iterable[int],
    source_label: str,
    rollback_note_ids_on_cancel: set[int] | None = None,
) -> None:
    global _open_dialog

    if mw is None or ReviewDialog is None:
        return

    cfg = _config()
    if not cfg.get("enabled", True):
        showInfo("Anki Merge Mate is disabled in the add-on config.")
        return

    ids = sorted({int(nid) for nid in note_ids})
    if not ids:
        showInfo(f"Anki Merge Mate found no notes to review for {source_label}.")
        return

    conflicts = find_conflicts(mw.col, ids, cfg)
    if not conflicts:
        showInfo(
            f"Anki Merge Mate checked {len(ids)} imported/recent note(s) and found no likely duplicates."
        )
        return

    def on_apply(resolved_conflicts):
        summary = apply_decisions(
            mw.col,
            resolved_conflicts,
            cfg,
            imported_note_ids=set(ids),
            addon_module=__name__,
        )
        mw.reset()
        showInfo(summary.to_message())

    def on_cancel(_conflicts):
        if rollback_note_ids_on_cancel:
            _discard_imported_notes(rollback_note_ids_on_cancel)

    _open_dialog = ReviewDialog(
        parent=mw,
        conflicts=conflicts,
        apply_callback=on_apply,
        source_label=source_label,
        cancel_callback=on_cancel if rollback_note_ids_on_cancel else None,
        cancel_message=(
            "Close without resolving conflicts? Anki Merge Mate will discard this import "
            "and remove the newly imported notes."
            if rollback_note_ids_on_cancel
            else None
        ),
    )
    _open_dialog.show()
    _open_dialog.raise_()
    _open_dialog.activateWindow()


def _review_import_changes(changes: ImportChanges, source_label: str) -> None:
    global _open_dialog

    if mw is None or ReviewDialog is None:
        return

    cfg = _config()
    if not cfg.get("enabled", True):
        showInfo("Anki Merge Mate is disabled in the add-on config.")
        return

    created_ids = sorted({int(nid) for nid in changes.created_note_ids})
    conflicts = []
    if created_ids:
        conflicts.extend(find_conflicts(mw.col, created_ids, cfg))
    conflicts.extend(
        conflicts_from_updated_notes(
            changes.updated_notes,
            default_action=cfg.get("default_action", "keep_both"),
        )
    )

    if not conflicts:
        checked = len(created_ids) + len(changes.updated_notes)
        showInfo(
            f"Anki Merge Mate checked {checked} imported/updated note(s) and found no likely duplicates."
        )
        return

    def on_apply(resolved_conflicts):
        summary = apply_decisions(
            mw.col,
            resolved_conflicts,
            cfg,
            imported_note_ids=set(created_ids),
            addon_module=__name__,
        )
        mw.reset()
        showInfo(summary.to_message())

    def on_cancel(updated_conflicts):
        for conflict in updated_conflicts:
            conflict.selected_action = ACTION_SKIP_NEW
        summary = apply_decisions(
            mw.col,
            updated_conflicts,
            cfg,
            imported_note_ids=set(created_ids),
            addon_module=__name__,
        )
        mw.reset()
        showInfo(summary.to_message())

    _open_dialog = ReviewDialog(
        parent=mw,
        conflicts=conflicts,
        apply_callback=on_apply,
        source_label=source_label,
        cancel_callback=on_cancel,
    )
    _open_dialog.show()
    _open_dialog.raise_()
    _open_dialog.activateWindow()


def _review_last_import() -> None:
    if _last_import_changes is not None:
        _review_import_changes(_last_import_changes, "the last import")
    else:
        _review_note_ids(_last_import_note_ids, "the last import")


def _review_recent_imports() -> None:
    cfg = _config()
    minutes = int(cfg.get("recent_import_minutes", 30))
    ids = recent_note_ids(mw.col, minutes)
    _review_note_ids(ids, f"notes added in the last {minutes} minute(s)")


def _open_settings() -> None:
    global _settings_dialog

    if mw is None or SettingsDialog is None:
        return

    _settings_dialog = SettingsDialog(
        parent=mw,
        mw=mw,
        config=_config(),
        addon_module=__name__,
    )
    _exec_dialog(_settings_dialog)


def _open_merge_mate_importer() -> None:
    global _merge_mate_import_dialog

    if mw is None or MergeMateImportDialog is None:
        return

    _merge_mate_import_dialog = MergeMateImportDialog(
        parent=mw,
        mw=mw,
        import_callback=_import_rows_with_merge_mate,
    )
    _exec_dialog(_merge_mate_import_dialog)


def _import_rows_with_merge_mate(
    model_id: int,
    deck_id: int,
    rows: list[list[str]],
    field_mapping: dict[str, int],
):
    created_ids = []
    errors = []
    try:
        model = mw.col.models.get(model_id)
    except Exception as exc:
        return [], [f"Could not load note type: {exc}"]

    field_names = [field.get("name", "") for field in model.get("flds", [])]
    undo_entry = _add_undo_entry("Anki Merge Mate Import Text File")

    for row_index, row in enumerate(rows, start=1):
        try:
            note = mw.col.new_note(model)
            for field_name in field_names:
                column_index = field_mapping.get(field_name)
                if column_index is not None and column_index < len(row):
                    note[field_name] = row[column_index]
            mw.col.add_note(note, deck_id)
            created_ids.append(int(note.id))
        except Exception as exc:
            errors.append(f"Row {row_index} could not be imported: {exc}")

    _merge_undo_entry(undo_entry)
    mw.reset()

    if created_ids:
        QTimer.singleShot(
            250,
            lambda ids=list(created_ids): _review_note_ids(
                ids,
                "Anki Merge Mate text import",
                rollback_note_ids_on_cancel=set(ids),
            ),
        )

    return created_ids, errors


def _on_import_finished(changes: ImportChanges) -> None:
    global _last_import_changes, _last_import_note_ids

    _last_import_changes = changes
    _last_import_note_ids = sorted({int(nid) for nid in changes.created_note_ids})
    if not changes.created_note_ids and not changes.updated_notes:
        return

    cfg = _config()
    if not cfg.get("enabled", True) or not cfg.get("auto_review_after_import", True):
        return

    delay_ms = int(cfg.get("post_import_review_delay_ms", 350))
    QTimer.singleShot(delay_ms, _review_last_import)


def _install_menu() -> None:
    if mw is None or QAction is None:
        return

    menu = QMenu("Anki Merge Mate", mw)

    import_action = QAction("Import Text File", mw)
    qconnect(import_action.triggered, _open_merge_mate_importer)
    menu.addAction(import_action)

    menu.addSeparator()

    review_last = QAction("Review Last Import", mw)
    qconnect(review_last.triggered, _review_last_import)
    menu.addAction(review_last)

    review_recent = QAction("Review Recent Notes", mw)
    qconnect(review_recent.triggered, _review_recent_imports)
    menu.addAction(review_recent)

    menu.addSeparator()

    settings = QAction("Settings", mw)
    qconnect(settings.triggered, _open_settings)
    menu.addAction(settings)

    mw.form.menuTools.addMenu(menu)


def _install_config_action() -> None:
    try:
        mw.addonManager.setConfigAction(__name__, _open_settings)
    except Exception:
        pass


def _install_home_button() -> None:
    if gui_hooks is None:
        return
    try:
        gui_hooks.deck_browser_did_render.append(_inject_home_button)
        gui_hooks.webview_did_receive_js_message.append(_handle_webview_message)
    except Exception:
        pass


def _inject_home_button(deck_browser) -> None:
    cfg = _config()
    if not cfg.get("enabled", True) or not cfg.get("show_home_import_button", True):
        return

    js = r"""
(() => {
  const id = "merge-mate-home-import-button";
  if (document.getElementById(id)) {
    return;
  }

  const button = document.createElement("button");
  button.id = id;
  button.type = "button";
  button.textContent = "Merge Mate Import";
  button.title = "Import a text file with Anki Merge Mate";
  button.onclick = () => pycmd("merge_mate_import_text_file");
  button.style.position = "fixed";
  button.style.right = "22px";
  button.style.bottom = "88px";
  button.style.zIndex = "9999";
  button.style.padding = "8px 14px";
  button.style.borderRadius = "18px";
  button.style.border = "1px solid rgba(120, 150, 220, 0.55)";
  button.style.background = "#2f6fed";
  button.style.color = "white";
  button.style.fontWeight = "600";
  button.style.boxShadow = "0 6px 18px rgba(0, 0, 0, 0.22)";
  button.style.cursor = "pointer";

  button.onmouseenter = () => {
    button.style.background = "#3f7cff";
  };
  button.onmouseleave = () => {
    button.style.background = "#2f6fed";
  };

  document.body.appendChild(button);
})();
"""
    try:
        deck_browser.web.eval(js)
    except Exception:
        pass


def _handle_webview_message(handled, message, context):
    if message == "merge_mate_import_text_file":
        QTimer.singleShot(0, _open_merge_mate_importer)
        return (True, None)
    return handled


def _install_import_monitor() -> None:
    global _monitor

    if mw is None:
        return

    _monitor = ImportMonitor(mw=mw, config_getter=_config, on_import_finished=_on_import_finished)
    installed = _monitor.install()
    if not installed and showWarning is not None:
        showWarning(
            "Anki Merge Mate could not attach to Anki's import entry point. "
            "You can still use Tools > Anki Merge Mate > Review Recent Notes."
        )


def _setup() -> None:
    if mw is None:
        return

    _install_menu()
    _install_config_action()
    _install_home_button()
    _install_import_monitor()


_setup()


def _exec_dialog(dialog) -> int:
    exec_fn = getattr(dialog, "exec", None) or getattr(dialog, "exec_", None)
    if exec_fn is None:
        dialog.show()
        return 0
    return exec_fn()


def _add_undo_entry(name: str):
    try:
        return mw.col.add_custom_undo_entry(name)
    except Exception:
        return None


def _merge_undo_entry(undo_entry) -> None:
    if undo_entry is None:
        return
    try:
        mw.col.merge_undo_entries(undo_entry)
    except Exception:
        pass


def _discard_imported_notes(note_ids: set[int]) -> None:
    existing_ids = []
    for note_id in sorted({int(nid) for nid in note_ids}):
        try:
            mw.col.get_note(note_id)
            existing_ids.append(note_id)
        except Exception:
            pass

    if not existing_ids:
        return

    undo_entry = _add_undo_entry("Anki Merge Mate Discard Import")
    try:
        mw.col.remove_notes(existing_ids)
        _merge_undo_entry(undo_entry)
        mw.reset()
        showInfo(f"Anki Merge Mate discarded {len(existing_ids)} imported note(s).")
    except Exception as exc:
        showWarning(f"Anki Merge Mate could not discard imported notes: {exc}")
