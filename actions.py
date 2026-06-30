"""Apply Anki Merge Mate review decisions to the Anki collection."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable

from .audit import append_audit_event
from .models import (
    ACTION_KEEP_BOTH,
    ACTION_MERGE_FIELDS,
    ACTION_OVERWRITE_EXISTING,
    ACTION_SKIP_NEW,
    MERGE_APPEND_NEW,
    MERGE_CUSTOM,
    MERGE_KEEP_EXISTING,
    MERGE_PREPEND_NEW,
    MERGE_USE_NEW,
    DuplicateConflict,
)


@dataclass
class ApplySummary:
    kept: int = 0
    overwritten: int = 0
    skipped: int = 0
    merged: int = 0
    failed: int = 0
    ignored: int = 0
    new_cards_created: int | None = None
    created_note_ids: set[int] = field(default_factory=set)
    messages: list[str] = field(default_factory=list)

    def to_message(self) -> str:
        lines = [
            "Anki Merge Mate finished applying decisions.",
            "",
        ]
        if self.new_cards_created is not None:
            lines.extend(
                [
                    f"New cards created: {self.new_cards_created}",
                    "",
                ]
            )
        lines.extend(
            [
                f"Kept both: {self.kept}",
                f"Overwritten existing notes: {self.overwritten}",
                f"Skipped new notes: {self.skipped}",
                f"Merged notes: {self.merged}",
                f"Ignored conflicts: {self.ignored}",
                f"Failed actions: {self.failed}",
            ]
        )
        if self.messages:
            lines.append("")
            lines.extend(self.messages[:12])
            if len(self.messages) > 12:
                lines.append(f"... and {len(self.messages) - 12} more message(s).")
        return "\n".join(lines)


def apply_decisions(
    col,
    conflicts: Iterable[DuplicateConflict],
    config: dict,
    imported_note_ids: set[int],
    addon_module: str,
) -> ApplySummary:
    summary = ApplySummary()
    imported_note_ids = {int(nid) for nid in imported_note_ids}
    consumed_new_notes: set[int] = set()
    conflicts = list(conflicts)

    undo_entry = _add_undo_entry(col)
    audit_events: list[dict] = []

    for conflict in conflicts:
        try:
            action = conflict.selected_action or ACTION_KEEP_BOTH
            new_id = int(conflict.new_note_id)
            existing_id = int(conflict.existing_note_id)

            if conflict.is_update_conflict:
                _apply_updated_note_decision(col, conflict, action, config, summary)
                audit_events.append(_event(conflict, f"updated_note:{action}"))
                continue

            if new_id in consumed_new_notes and action != ACTION_KEEP_BOTH:
                summary.ignored += 1
                summary.messages.append(
                    f"Ignored conflict {conflict.id}: new note {new_id} was already resolved."
                )
                continue

            if action == ACTION_KEEP_BOTH:
                _tag_note(col, new_id, _audit_tag(config, "kept"))
                summary.kept += 1
                audit_events.append(_event(conflict, "keep_both"))
                continue

            if new_id not in imported_note_ids:
                summary.failed += 1
                summary.messages.append(
                    f"Refused to modify conflict {conflict.id}: note {new_id} is not part of this import batch."
                )
                continue

            if action == ACTION_SKIP_NEW:
                if _remove_imported_note(col, new_id):
                    summary.skipped += 1
                    consumed_new_notes.add(new_id)
                    audit_events.append(_event(conflict, "skip_new"))
                else:
                    summary.failed += 1
                    summary.messages.append(f"Could not delete new note {new_id}.")
                continue

            if action == ACTION_OVERWRITE_EXISTING:
                if _overwrite_existing(col, new_id, existing_id, config):
                    _tag_note(col, existing_id, _audit_tag(config, "overwritten"))
                    _remove_imported_note(col, new_id)
                    summary.overwritten += 1
                    consumed_new_notes.add(new_id)
                    audit_events.append(_event(conflict, "overwrite_existing"))
                else:
                    summary.failed += 1
                    summary.messages.append(
                        f"Could not overwrite existing note {existing_id} from new note {new_id}."
                    )
                continue

            if action == ACTION_MERGE_FIELDS:
                if _merge_into_existing(col, conflict, config):
                    _tag_note(col, existing_id, _audit_tag(config, "merged"))
                    _remove_imported_note(col, new_id)
                    summary.merged += 1
                    consumed_new_notes.add(new_id)
                    audit_events.append(_event(conflict, "merge_fields"))
                else:
                    summary.failed += 1
                    summary.messages.append(
                        f"Could not merge new note {new_id} into existing note {existing_id}."
                    )
                continue

            summary.failed += 1
            summary.messages.append(f"Unknown action for conflict {conflict.id}: {action}")
        except Exception as exc:
            summary.failed += 1
            summary.messages.append(f"Conflict {conflict.id} failed: {exc}")

    _merge_undo_entry(col, undo_entry)
    summary.new_cards_created = _count_cards_for_notes(
        col,
        imported_note_ids | summary.created_note_ids,
    )

    if config.get("write_audit_log", True):
        append_audit_event(
            addon_module,
            {
                "event": "apply_decisions",
                "summary": {
                    "kept": summary.kept,
                    "overwritten": summary.overwritten,
                    "skipped": summary.skipped,
                    "merged": summary.merged,
                    "failed": summary.failed,
                    "ignored": summary.ignored,
                },
                "decisions": audit_events,
            },
        )

    return summary


def _apply_updated_note_decision(
    col,
    conflict: DuplicateConflict,
    action: str,
    config: dict,
    summary: ApplySummary,
) -> None:
    note_id = int(conflict.existing_note_id)

    if action == ACTION_KEEP_BOTH:
        created_id = _keep_both_for_updated_note(col, conflict, config)
        if created_id is None:
            summary.failed += 1
            summary.messages.append(
                f"Could not keep both for updated note {note_id}."
            )
            return
        summary.kept += 1
        summary.created_note_ids.add(created_id)
        return

    if action == ACTION_OVERWRITE_EXISTING:
        _tag_note(col, note_id, _audit_tag(config, "overwritten"))
        summary.overwritten += 1
        return

    if action == ACTION_SKIP_NEW:
        if _restore_updated_note(col, conflict):
            summary.skipped += 1
        else:
            summary.failed += 1
            summary.messages.append(f"Could not restore original note {note_id}.")
        return

    if action == ACTION_MERGE_FIELDS:
        if _merge_updated_note(col, conflict, config):
            _tag_note(col, note_id, _audit_tag(config, "merged"))
            summary.merged += 1
        else:
            summary.failed += 1
            summary.messages.append(f"Could not merge updated note {note_id}.")
        return

    summary.failed += 1
    summary.messages.append(f"Unknown action for updated note {note_id}: {action}")


def _keep_both_for_updated_note(col, conflict: DuplicateConflict, config: dict) -> int | None:
    note_id = int(conflict.existing_note_id)
    deck_id = conflict.deck_id
    if deck_id is None:
        deck_id = _deck_id_for_note(col, note_id)

    new_note_id = _create_note_from_fields(
        col,
        model_id=conflict.model_id,
        deck_id=deck_id,
        fields=conflict.new_fields,
        tags=_tags_with_audit(conflict.new_tags, config, "kept"),
    )
    if new_note_id is None:
        return None

    if not _restore_updated_note(col, conflict):
        return None

    return new_note_id


def _restore_updated_note(col, conflict: DuplicateConflict) -> bool:
    note = _get_note(col, int(conflict.existing_note_id))
    if note is None:
        return False

    for field_name in _field_names(note):
        if field_name in conflict.existing_fields:
            note[field_name] = conflict.existing_fields[field_name]
    note.tags = list(conflict.existing_tags)
    col.update_note(note)
    return True


def _merge_updated_note(col, conflict: DuplicateConflict, config: dict) -> bool:
    note = _get_note(col, int(conflict.existing_note_id))
    if note is None:
        return False

    protected = _protected_fields(config, note)
    changed = False
    for field_name, mode in conflict.merge_plan.items():
        if field_name in protected or field_name not in _field_names(note):
            continue
        existing_value = conflict.existing_fields.get(field_name, "")
        new_value = conflict.new_fields.get(field_name, "")
        custom_value = conflict.custom_values.get(field_name, "")
        merged_value = _merged_value(existing_value, new_value, mode, custom_value)
        if note[field_name] != merged_value:
            note[field_name] = merged_value
            changed = True

    note.tags = _unique_tags(conflict.existing_tags + conflict.new_tags)
    if changed:
        col.update_note(note)
    else:
        col.update_note(note)
    return True


def _overwrite_existing(col, new_id: int, existing_id: int, config: dict) -> bool:
    new_note = _get_note(col, new_id)
    existing_note = _get_note(col, existing_id)
    if new_note is None or existing_note is None:
        return False

    protected = _protected_fields(config, existing_note)
    changed = False

    for field_name in _field_names(existing_note):
        if field_name in protected or field_name not in _field_names(new_note):
            continue
        new_value = new_note[field_name]
        if existing_note[field_name] != new_value:
            existing_note[field_name] = new_value
            changed = True

    if changed:
        col.update_note(existing_note)
    return True


def _merge_into_existing(col, conflict: DuplicateConflict, config: dict) -> bool:
    new_note = _get_note(col, int(conflict.new_note_id))
    existing_note = _get_note(col, int(conflict.existing_note_id))
    if new_note is None or existing_note is None:
        return False

    protected = _protected_fields(config, existing_note)
    changed = False

    for field_name, mode in conflict.merge_plan.items():
        if field_name in protected or field_name not in _field_names(existing_note):
            continue
        if field_name not in _field_names(new_note):
            continue

        existing_value = existing_note[field_name]
        new_value = new_note[field_name]
        custom_value = conflict.custom_values.get(field_name, "")
        merged_value = _merged_value(existing_value, new_value, mode, custom_value)

        if merged_value != existing_value:
            existing_note[field_name] = merged_value
            changed = True

    if changed:
        col.update_note(existing_note)
    return True


def _merged_value(existing_value: str, new_value: str, mode: str, custom_value: str) -> str:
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


def _remove_imported_note(col, note_id: int) -> bool:
    if _get_note(col, note_id) is None:
        return False
    col.remove_notes([note_id])
    return True


def _count_cards_for_notes(col, note_ids: Iterable[int]) -> int:
    ids = sorted({int(nid) for nid in note_ids})
    if not ids:
        return 0

    placeholders = ",".join("?" for _ in ids)
    try:
        count = col.db.scalar(
            f"select count() from cards where nid in ({placeholders})",
            *ids,
        )
        return int(count or 0)
    except Exception:
        return sum(1 for note_id in ids if _get_note(col, note_id) is not None)


def _tag_note(col, note_id: int, tag: str | None) -> None:
    if not tag:
        return
    note = _get_note(col, note_id)
    if note is None:
        return
    tags = list(getattr(note, "tags", []) or [])
    if tag not in tags:
        tags.append(tag)
        note.tags = tags
        col.update_note(note)


def _tags_with_audit(tags: list[str], config: dict, suffix: str) -> list[str]:
    out = list(tags or [])
    audit_tag = _audit_tag(config, suffix)
    if audit_tag and audit_tag not in out:
        out.append(audit_tag)
    return out


def _unique_tags(tags: list[str]) -> list[str]:
    out = []
    seen = set()
    for tag in tags:
        if tag and tag not in seen:
            out.append(tag)
            seen.add(tag)
    return out


def _audit_tag(config: dict, suffix: str) -> str | None:
    if not config.get("add_audit_tags", True):
        return None
    prefix = str(config.get("audit_tag_prefix", "merge_mate"))
    return f"{prefix}::{suffix}"


def _protected_fields(config: dict, note) -> set[str]:
    protected = set(config.get("protected_fields", []))
    note_type = _note_type_name(note)
    note_settings = config.get("note_type_settings", {}).get(note_type, {})
    protected.update(note_settings.get("protected_fields", []))
    protected.update(note_settings.get("excluded_merge_fields", []))
    return protected


def _note_type_name(note) -> str:
    try:
        model = note.note_type()
    except Exception:
        model = None
    if not model:
        try:
            model = note.model()
        except Exception:
            model = None
    if isinstance(model, dict):
        return str(model.get("name", ""))
    return ""


def _field_names(note) -> list[str]:
    try:
        return list(note.keys())
    except Exception:
        return []


def _create_note_from_fields(
    col,
    model_id: int | None,
    deck_id: int | None,
    fields: dict[str, str],
    tags: list[str],
) -> int | None:
    if model_id is None or deck_id is None:
        return None
    try:
        model = col.models.get(int(model_id))
        note = col.new_note(model)
        for field_name in _field_names(note):
            if field_name in fields:
                note[field_name] = fields[field_name]
        note.tags = list(tags or [])
        col.add_note(note, int(deck_id))
        return int(note.id)
    except Exception:
        return None


def _deck_id_for_note(col, note_id: int) -> int | None:
    try:
        deck_id = col.db.scalar("select did from cards where nid = ? limit 1", note_id)
    except Exception:
        deck_id = None
    return int(deck_id) if deck_id is not None else None


def _get_note(col, note_id: int):
    try:
        return col.get_note(note_id)
    except Exception:
        return None


def _add_undo_entry(col):
    try:
        return col.add_custom_undo_entry("Anki Merge Mate Resolve Duplicates")
    except Exception:
        return None


def _merge_undo_entry(col, undo_entry) -> None:
    if undo_entry is None:
        return
    try:
        col.merge_undo_entries(undo_entry)
    except Exception:
        pass


def _event(conflict: DuplicateConflict, action: str) -> dict:
    return {
        "action": action,
        "new_note_id": int(conflict.new_note_id),
        "existing_note_id": int(conflict.existing_note_id),
        "match_score": conflict.match_score,
        "match_reason": conflict.match_reason,
        "matched_fields": list(conflict.matched_fields),
    }
