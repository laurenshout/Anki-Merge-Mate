"""Shared Anki Merge Mate data models."""

from __future__ import annotations

from dataclasses import dataclass, field


ACTION_KEEP_BOTH = "keep_both"
ACTION_OVERWRITE_EXISTING = "overwrite_existing"
ACTION_SKIP_NEW = "skip_new"
ACTION_MERGE_FIELDS = "merge_fields"

ACTION_LABELS = {
    ACTION_KEEP_BOTH: "Keep both",
    ACTION_OVERWRITE_EXISTING: "Overwrite existing",
    ACTION_SKIP_NEW: "Skip new note",
    ACTION_MERGE_FIELDS: "Merge fields",
}

MERGE_KEEP_EXISTING = "keep_existing"
MERGE_USE_NEW = "use_new"
MERGE_APPEND_NEW = "append_new"
MERGE_PREPEND_NEW = "prepend_new"
MERGE_CUSTOM = "custom"

MERGE_LABELS = {
    MERGE_KEEP_EXISTING: "Keep existing",
    MERGE_USE_NEW: "Use new",
    MERGE_APPEND_NEW: "Append new",
    MERGE_PREPEND_NEW: "Prepend new",
    MERGE_CUSTOM: "Custom",
}


@dataclass
class FieldRoles:
    source_fields: list[str] = field(default_factory=list)
    meaning_fields: list[str] = field(default_factory=list)
    reading_fields: list[str] = field(default_factory=list)
    extra_fields: list[str] = field(default_factory=list)


@dataclass
class NoteRecord:
    note_id: int
    model_id: int
    note_type_name: str
    deck_name: str
    fields: dict[str, str]


@dataclass
class NoteSnapshot:
    note_id: int
    model_id: int
    note_type_name: str
    deck_id: int | None
    deck_name: str
    fields: dict[str, str]
    tags: list[str] = field(default_factory=list)


@dataclass
class UpdatedNote:
    before: NoteSnapshot
    after: NoteSnapshot


@dataclass
class ImportChanges:
    created_note_ids: list[int] = field(default_factory=list)
    updated_notes: list[UpdatedNote] = field(default_factory=list)


@dataclass
class MatchCandidate:
    existing: NoteRecord
    score: float
    reason: str
    matched_fields: list[str]


@dataclass
class DuplicateConflict:
    id: str
    new_note_id: int
    existing_note_id: int
    note_type_name: str
    existing_note_type_name: str
    deck_name: str
    existing_deck_name: str
    matched_fields: list[str]
    match_score: float
    match_reason: str
    new_fields: dict[str, str]
    existing_fields: dict[str, str]
    selected_action: str = ACTION_KEEP_BOTH
    merge_plan: dict[str, str] = field(default_factory=dict)
    custom_values: dict[str, str] = field(default_factory=dict)
    is_update_conflict: bool = False
    model_id: int | None = None
    deck_id: int | None = None
    existing_tags: list[str] = field(default_factory=list)
    new_tags: list[str] = field(default_factory=list)
