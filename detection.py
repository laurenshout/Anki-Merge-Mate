"""Import-batch detection for Anki Merge Mate."""

from __future__ import annotations

import importlib
import time
from dataclasses import dataclass
from functools import wraps
from typing import Callable

from .models import ImportChanges, NoteSnapshot, UpdatedNote


FIELD_SEPARATOR = "\x1f"


@dataclass
class ImportSnapshot:
    note_count: int
    max_note_id: int
    note_ids: set[int] | None
    note_states: dict[int, NoteSnapshot] | None
    started_at_ms: int


class ImportMonitor:
    """Wrap known Anki import entry points without changing importer behavior."""

    _TARGETS = (
        ("anki.collection", "Collection.import_csv"),
        ("anki.collection", "Collection.import_anki_package"),
        ("anki.collection", "Collection.import_json_file"),
        ("anki.collection", "Collection.import_json_string"),
        ("aqt.importing", "importFile"),
        ("aqt.importing", "import_file"),
        ("aqt.import_export.importing", "importFile"),
        ("aqt.import_export.importing", "import_file"),
    )

    def __init__(
        self,
        mw,
        config_getter: Callable[[], dict],
        on_import_finished: Callable[[ImportChanges], None],
    ) -> None:
        self.mw = mw
        self.config_getter = config_getter
        self.on_import_finished = on_import_finished
        self._installed: list[tuple[object, str]] = []

    def install(self) -> bool:
        for module_name, attr_name in self._TARGETS:
            try:
                module = importlib.import_module(module_name)
            except Exception:
                continue

            owner, final_attr = _resolve_owner_and_attr(module, attr_name)
            if owner is None:
                continue

            original = getattr(owner, final_attr, None)
            if original is None or getattr(original, "_merge_mate_wrapped", False):
                continue

            setattr(owner, final_attr, self._wrap(original))
            self._installed.append((owner, final_attr))

        return bool(self._installed)

    def _wrap(self, original):
        @wraps(original)
        def wrapped(*args, **kwargs):
            cfg = self.config_getter()
            enabled = cfg.get("enabled", True) and cfg.get("auto_review_after_import", True)
            snapshot = create_snapshot(self.mw.col, cfg) if enabled else None
            try:
                return original(*args, **kwargs)
            finally:
                if snapshot is not None:
                    changes = changes_since_snapshot(self.mw.col, snapshot)
                    self._dispatch_finished(changes)

        wrapped._merge_mate_wrapped = True
        return wrapped

    def _dispatch_finished(self, changes: ImportChanges) -> None:
        if not changes.created_note_ids and not changes.updated_notes:
            return

        taskman = getattr(self.mw, "taskman", None)
        if taskman and hasattr(taskman, "run_on_main"):
            taskman.run_on_main(lambda: self.on_import_finished(changes))
        else:
            self.on_import_finished(changes)


def create_snapshot(col, config: dict) -> ImportSnapshot:
    count = int(_scalar(col, "select count() from notes") or 0)
    max_id = int(_scalar(col, "select coalesce(max(id), 0) from notes") or 0)
    max_snapshot = int(config.get("max_snapshot_note_ids", 100000))
    note_ids = None
    note_states = None
    if count <= max_snapshot:
        note_states = _snapshot_notes(col)
        note_ids = set(note_states)
    return ImportSnapshot(
        note_count=count,
        max_note_id=max_id,
        note_ids=note_ids,
        note_states=note_states,
        started_at_ms=int(time.time() * 1000),
    )


def changes_since_snapshot(col, snapshot: ImportSnapshot) -> ImportChanges:
    created_note_ids = new_note_ids_since_snapshot(col, snapshot)
    updated_notes = updated_notes_since_snapshot(col, snapshot)
    return ImportChanges(
        created_note_ids=created_note_ids,
        updated_notes=updated_notes,
    )


def new_note_ids_since_snapshot(col, snapshot: ImportSnapshot) -> list[int]:
    if snapshot.note_ids is not None:
        after = {int(nid) for nid in _list(col, "select id from notes")}
        return sorted(after - snapshot.note_ids)

    # Fallback for very large collections. Note IDs are normally creation-time
    # based, so this catches regular CSV imports without storing every ID.
    ids = _list(
        col,
        "select id from notes where id > ? order by id",
        snapshot.max_note_id,
    )
    return [int(nid) for nid in ids]


def updated_notes_since_snapshot(col, snapshot: ImportSnapshot) -> list[UpdatedNote]:
    if snapshot.note_states is None:
        return []

    after_states = _snapshot_notes(col, note_ids=list(snapshot.note_states))
    updated = []
    for note_id, before in snapshot.note_states.items():
        after = after_states.get(note_id)
        if after is None:
            continue
        if _snapshot_changed(before, after):
            updated.append(UpdatedNote(before=before, after=after))
    return updated


def recent_note_ids(col, minutes: int) -> list[int]:
    threshold = int((time.time() - (minutes * 60)) * 1000)
    ids = _list(
        col,
        "select id from notes where id >= ? order by id desc",
        threshold,
    )
    return [int(nid) for nid in ids]


def _snapshot_notes(col, note_ids: list[int] | None = None) -> dict[int, NoteSnapshot]:
    if note_ids:
        placeholders = ",".join("?" for _ in note_ids)
        rows = col.db.all(
            f"select id, mid, flds, tags from notes where id in ({placeholders})",
            *note_ids,
        )
    else:
        rows = col.db.all("select id, mid, flds, tags from notes")

    model_cache = {}
    deck_map = _note_deck_map(col)
    deck_cache = {}
    snapshots = {}
    for note_id, model_id, raw_fields, raw_tags in rows:
        note_id = int(note_id)
        model_id = int(model_id)
        if model_id not in model_cache:
            model_cache[model_id] = _model_info(col, model_id)
        note_type_name, field_names = model_cache[model_id]
        values = _split_fields(raw_fields)
        fields = {
            field_name: values[index] if index < len(values) else ""
            for index, field_name in enumerate(field_names)
        }
        deck_id = deck_map.get(note_id)
        snapshots[note_id] = NoteSnapshot(
            note_id=note_id,
            model_id=model_id,
            note_type_name=note_type_name,
            deck_id=deck_id,
            deck_name=_deck_name_for_deck_id(col, deck_id, deck_cache),
            fields=fields,
            tags=_split_tags(raw_tags),
        )
    return snapshots


def _snapshot_changed(before: NoteSnapshot, after: NoteSnapshot) -> bool:
    return (
        before.model_id != after.model_id
        or before.fields != after.fields
        or sorted(before.tags) != sorted(after.tags)
    )


def _model_info(col, model_id: int) -> tuple[str, list[str]]:
    model = col.models.get(model_id)
    return (
        str(model.get("name", model_id)),
        [str(field.get("name", "")) for field in model.get("flds", [])],
    )


def _note_deck_map(col) -> dict[int, int]:
    try:
        rows = col.db.all("select nid, min(did) from cards group by nid")
    except Exception:
        return {}
    return {int(note_id): int(deck_id) for note_id, deck_id in rows if deck_id is not None}


def _deck_name_for_deck_id(col, deck_id: int | None, deck_cache: dict[int, str]) -> str:
    if deck_id is None:
        return ""
    deck_id = int(deck_id)
    if deck_id not in deck_cache:
        try:
            deck_cache[deck_id] = col.decks.name(deck_id)
        except Exception:
            deck_cache[deck_id] = str(deck_id)
    return deck_cache[deck_id]


def _split_fields(raw_fields: str) -> list[str]:
    if raw_fields is None:
        return []
    return str(raw_fields).split(FIELD_SEPARATOR)


def _split_tags(raw_tags: str | None) -> list[str]:
    return str(raw_tags or "").strip().split()


def _resolve_owner_and_attr(module, attr_name: str):
    parts = attr_name.split(".")
    owner = module
    for part in parts[:-1]:
        owner = getattr(owner, part, None)
        if owner is None:
            return None, ""
    return owner, parts[-1]


def _scalar(col, query: str, *args):
    return col.db.scalar(query, *args)


def _list(col, query: str, *args) -> list:
    return list(col.db.list(query, *args))
