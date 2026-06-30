"""Duplicate matching engine for Anki Merge Mate."""

from __future__ import annotations

from collections import defaultdict
from difflib import SequenceMatcher
from typing import Iterable

from .models import (
    ACTION_KEEP_BOTH,
    DuplicateConflict,
    FieldRoles,
    MatchCandidate,
    NoteRecord,
    UpdatedNote,
)
from .normalization import normalize_field


FIELD_SEPARATOR = "\x1f"


def find_conflicts(col, imported_note_ids: Iterable[int], config: dict) -> list[DuplicateConflict]:
    imported_ids = {int(nid) for nid in imported_note_ids}
    if not imported_ids:
        return []

    records = _load_note_records(col)
    imported = [record for record in records.values() if record.note_id in imported_ids]
    if not imported:
        return []

    compare_with_batch = bool(config.get("compare_with_import_batch", False))
    existing = [
        record
        for record in records.values()
        if compare_with_batch or record.note_id not in imported_ids
    ]

    roles_by_mid = {
        record.model_id: roles_for_record(record, config)
        for record in records.values()
    }
    index = _build_index(existing, roles_by_mid, config)

    conflicts: list[DuplicateConflict] = []
    max_candidates = int(config.get("max_candidates_per_new_note", 8))

    for new_record in imported:
        candidates = _candidate_matches(new_record, index, roles_by_mid, config)
        candidates = sorted(candidates.values(), key=lambda item: item.score, reverse=True)
        for candidate in candidates[:max_candidates]:
            if candidate.existing.note_id == new_record.note_id:
                continue
            conflicts.append(
                _build_conflict(
                    new_record,
                    candidate.existing,
                    candidate,
                    config.get("default_action", ACTION_KEEP_BOTH),
                )
            )

    return conflicts


def conflicts_from_updated_notes(
    updated_notes: Iterable[UpdatedNote],
    default_action: str = ACTION_KEEP_BOTH,
) -> list[DuplicateConflict]:
    conflicts = []
    for updated in updated_notes:
        before = updated.before
        after = updated.after
        conflicts.append(
            DuplicateConflict(
                id=f"updated:{before.note_id}",
                new_note_id=before.note_id,
                existing_note_id=before.note_id,
                note_type_name=after.note_type_name,
                existing_note_type_name=before.note_type_name,
                deck_name=after.deck_name,
                existing_deck_name=before.deck_name,
                matched_fields=_changed_fields(before.fields, after.fields),
                match_score=1.0,
                match_reason="Anki updated this existing note during import",
                new_fields=dict(after.fields),
                existing_fields=dict(before.fields),
                selected_action=default_action,
                merge_plan=_default_merge_plan_from_fields(after.fields, before.fields),
                custom_values={},
                is_update_conflict=True,
                model_id=after.model_id,
                deck_id=after.deck_id if after.deck_id is not None else before.deck_id,
                existing_tags=list(before.tags),
                new_tags=list(after.tags),
            )
        )
    return conflicts


def roles_for_record(record: NoteRecord, config: dict) -> FieldRoles:
    settings = _settings_for_note_type(record.note_type_name, config)
    hints = config.get("field_name_hints", {})
    names = list(record.fields.keys())

    source = _configured_or_inferred(
        names,
        settings.get("source_fields", []),
        hints.get("source", []),
        fallback_index=0,
    )
    meaning = _configured_or_inferred(
        names,
        settings.get("meaning_fields", []),
        hints.get("meaning", []),
        fallback_index=1 if len(names) > 1 else 0,
    )
    reading = _configured_or_inferred(
        names,
        settings.get("reading_fields", []),
        hints.get("reading", []),
        fallback_index=None,
    )
    extra = _configured_or_inferred(
        names,
        settings.get("extra_match_fields", []),
        hints.get("extra", []),
        fallback_index=None,
    )

    return FieldRoles(
        source_fields=source,
        meaning_fields=meaning,
        reading_fields=reading,
        extra_fields=extra,
    )


def _build_index(
    records: list[NoteRecord],
    roles_by_mid: dict[int, FieldRoles],
    config: dict,
) -> dict[tuple, list[NoteRecord]]:
    index: dict[tuple, list[NoteRecord]] = defaultdict(list)
    matching = config.get("matching", {})
    norm_cfg = config.get("normalization", {})

    for record in records:
        roles = roles_by_mid.get(record.model_id)
        if roles is None:
            continue
        scope = _scope_key(record, config)

        if matching.get("exact_source_and_meaning", True):
            for source in _normalized_values(record, roles.source_fields, norm_cfg):
                for meaning in _normalized_values(record, roles.meaning_fields, norm_cfg):
                    index[(scope, "source_meaning", source, meaning)].append(record)

        if matching.get("exact_source", True):
            for value in _normalized_values(record, roles.source_fields, norm_cfg):
                index[(scope, "source", value)].append(record)

        if matching.get("exact_meaning", True):
            for value in _normalized_values(record, roles.meaning_fields, norm_cfg):
                index[(scope, "meaning", value)].append(record)

        if matching.get("exact_reading", False):
            for value in _normalized_values(record, roles.reading_fields, norm_cfg):
                index[(scope, "reading", value)].append(record)

        if matching.get("exact_extra", False):
            for value in _normalized_values(record, roles.extra_fields, norm_cfg):
                index[(scope, "extra", value)].append(record)

    return index


def _candidate_matches(
    new_record: NoteRecord,
    index: dict[tuple, list[NoteRecord]],
    roles_by_mid: dict[int, FieldRoles],
    config: dict,
) -> dict[int, MatchCandidate]:
    candidates: dict[int, MatchCandidate] = {}
    roles = roles_by_mid.get(new_record.model_id)
    if roles is None:
        return candidates

    matching = config.get("matching", {})
    norm_cfg = config.get("normalization", {})
    scope = _scope_key(new_record, config)

    def add(record: NoteRecord, score: float, reason: str, fields: list[str]) -> None:
        current = candidates.get(record.note_id)
        if current is None or score > current.score:
            candidates[record.note_id] = MatchCandidate(
                existing=record,
                score=score,
                reason=reason,
                matched_fields=fields,
            )
        elif current and reason not in current.reason:
            current.reason = f"{current.reason}; {reason}"
            current.matched_fields = sorted(set(current.matched_fields + fields))

    source_values = _normalized_values(new_record, roles.source_fields, norm_cfg)
    meaning_values = _normalized_values(new_record, roles.meaning_fields, norm_cfg)

    if matching.get("exact_source_and_meaning", True):
        for source in source_values:
            for meaning in meaning_values:
                for record in index.get((scope, "source_meaning", source, meaning), []):
                    add(
                        record,
                        1.0,
                        "Front/source and Back/meaning both match",
                        roles.source_fields + roles.meaning_fields,
                    )

    if matching.get("exact_source", True):
        for value in source_values:
            for record in index.get((scope, "source", value), []):
                add(record, 0.86, "Front/source field matches", roles.source_fields)

    if matching.get("exact_meaning", True):
        for value in meaning_values:
            for record in index.get((scope, "meaning", value), []):
                add(record, 0.72, "Back/meaning field matches", roles.meaning_fields)

    if matching.get("exact_reading", False):
        for value in _normalized_values(new_record, roles.reading_fields, norm_cfg):
            for record in index.get((scope, "reading", value), []):
                add(record, 0.68, "Reading/pronunciation field matches", roles.reading_fields)

    if matching.get("exact_extra", False):
        for value in _normalized_values(new_record, roles.extra_fields, norm_cfg):
            for record in index.get((scope, "extra", value), []):
                add(record, 0.62, "Example/extra field matches", roles.extra_fields)

    if matching.get("synonym_enabled", False):
        _add_synonym_matches(new_record, roles, index, config, add)

    if matching.get("fuzzy_enabled", False):
        _add_fuzzy_matches(new_record, roles, index, config, add)

    return candidates


def _add_synonym_matches(new_record, roles, index, config, add) -> None:
    norm_cfg = config.get("normalization", {})
    synonyms = _normalized_synonyms(config)
    scope = _scope_key(new_record, config)
    for value in _normalized_values(new_record, roles.source_fields, norm_cfg):
        for synonym in synonyms.get(value, set()):
            for record in index.get((scope, "source", synonym), []):
                add(record, 0.66, "Front/source synonym from your list", roles.source_fields)
    for value in _normalized_values(new_record, roles.meaning_fields, norm_cfg):
        for synonym in synonyms.get(value, set()):
            for record in index.get((scope, "meaning", synonym), []):
                add(record, 0.64, "Back/meaning synonym from your list", roles.meaning_fields)


def _add_fuzzy_matches(new_record, roles, index, config, add) -> None:
    matching = config.get("matching", {})
    norm_cfg = config.get("normalization", {})
    threshold = float(matching.get("fuzzy_threshold", 0.92))
    max_values = int(matching.get("fuzzy_max_existing_values", 5000))
    scope = _scope_key(new_record, config)
    source_values = _normalized_values(new_record, roles.source_fields, norm_cfg)

    existing_values = []
    for key, records in index.items():
        if len(existing_values) > max_values:
            return
        if len(key) == 3 and key[0] == scope and key[1] == "source":
            existing_values.append((key[2], records))

    for new_value in source_values:
        if len(new_value) < 4:
            continue
        for existing_value, records in existing_values:
            if abs(len(new_value) - len(existing_value)) > 3:
                continue
            ratio = SequenceMatcher(None, new_value, existing_value).ratio()
            if ratio >= threshold:
                for record in records:
                    add(record, min(0.63, ratio), "Similar Front/source text", roles.source_fields)


def _build_conflict(
    new_record: NoteRecord,
    existing_record: NoteRecord,
    candidate: MatchCandidate,
    default_action: str,
) -> DuplicateConflict:
    conflict_id = f"{new_record.note_id}:{existing_record.note_id}"
    return DuplicateConflict(
        id=conflict_id,
        new_note_id=new_record.note_id,
        existing_note_id=existing_record.note_id,
        note_type_name=new_record.note_type_name,
        existing_note_type_name=existing_record.note_type_name,
        deck_name=new_record.deck_name,
        existing_deck_name=existing_record.deck_name,
        matched_fields=sorted(set(candidate.matched_fields)),
        match_score=round(candidate.score, 3),
        match_reason=candidate.reason,
        new_fields=dict(new_record.fields),
        existing_fields=dict(existing_record.fields),
        selected_action=default_action,
        merge_plan=_default_merge_plan(new_record, existing_record),
        custom_values={},
    )


def _default_merge_plan(new_record: NoteRecord, existing_record: NoteRecord) -> dict[str, str]:
    return _default_merge_plan_from_fields(new_record.fields, existing_record.fields)


def _default_merge_plan_from_fields(
    new_fields: dict[str, str],
    existing_fields: dict[str, str],
) -> dict[str, str]:
    plan = {}
    for field_name, existing_value in existing_fields.items():
        if field_name not in new_fields:
            continue
        new_value = new_fields[field_name]
        if existing_value == new_value:
            plan[field_name] = "keep_existing"
        elif not existing_value and new_value:
            plan[field_name] = "use_new"
        else:
            plan[field_name] = "keep_existing"
    return plan


def _changed_fields(existing_fields: dict[str, str], new_fields: dict[str, str]) -> list[str]:
    changed = []
    for field_name in sorted(set(existing_fields) | set(new_fields)):
        if existing_fields.get(field_name, "") != new_fields.get(field_name, ""):
            changed.append(field_name)
    return changed


def _normalized_values(record: NoteRecord, field_names: list[str], norm_cfg: dict) -> list[str]:
    values = []
    for field_name in field_names:
        raw = record.fields.get(field_name, "")
        value = normalize_field(raw, norm_cfg)
        if value:
            values.append(value)
    return values


def _normalized_synonyms(config: dict) -> dict[str, set[str]]:
    norm_cfg = config.get("normalization", {})
    out: dict[str, set[str]] = defaultdict(set)
    for key, values in config.get("synonyms", {}).items():
        normalized_key = normalize_field(str(key), norm_cfg)
        if isinstance(values, str):
            values = [values]
        for value in values:
            normalized_value = normalize_field(str(value), norm_cfg)
            if normalized_key and normalized_value:
                out[normalized_key].add(normalized_value)
                out[normalized_value].add(normalized_key)
    return out


def _scope_key(record: NoteRecord, config: dict):
    if config.get("match_across_note_types", False):
        return "all"
    return record.model_id


def _configured_or_inferred(
    available_names: list[str],
    configured: list[str],
    hints: list[str],
    fallback_index: int | None,
) -> list[str]:
    available_by_lower = {name.lower(): name for name in available_names}
    chosen = [available_by_lower[name.lower()] for name in configured if name.lower() in available_by_lower]
    if chosen:
        return _unique(chosen)

    hinted = []
    lower_hints = [hint.lower() for hint in hints]
    for name in available_names:
        lowered = name.lower()
        if any(hint == lowered or hint in lowered for hint in lower_hints):
            hinted.append(name)
    if hinted:
        return _unique(hinted)

    if fallback_index is not None and fallback_index < len(available_names):
        return [available_names[fallback_index]]
    return []


def _settings_for_note_type(note_type_name: str, config: dict) -> dict:
    settings = config.get("note_type_settings", {})
    default = settings.get("_default", {})
    specific = settings.get(note_type_name, {})
    merged = dict(default)
    merged.update(specific)
    return merged


def _unique(values: list[str]) -> list[str]:
    seen = set()
    out = []
    for value in values:
        if value not in seen:
            seen.add(value)
            out.append(value)
    return out


def _load_note_records(col) -> dict[int, NoteRecord]:
    records = {}
    model_cache = {}
    deck_cache = {}
    note_decks = _note_deck_map(col)

    rows = col.db.all("select id, mid, flds from notes")
    for note_id, model_id, raw_fields in rows:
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
        records[int(note_id)] = NoteRecord(
            note_id=note_id,
            model_id=model_id,
            note_type_name=note_type_name,
            deck_name=_deck_name_for_deck_id(col, note_decks.get(note_id), deck_cache),
            fields=fields,
        )
    return records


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
