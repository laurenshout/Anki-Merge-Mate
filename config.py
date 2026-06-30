"""Configuration helpers for Anki Merge Mate."""

from __future__ import annotations

from copy import deepcopy


DEFAULT_CONFIG = {
    "enabled": True,
    "auto_review_after_import": True,
    "show_home_import_button": True,
    "post_import_review_delay_ms": 350,
    "recent_import_minutes": 30,
    "max_snapshot_note_ids": 100000,
    "max_candidates_per_new_note": 8,
    "match_across_note_types": False,
    "compare_with_import_batch": False,
    "default_action": "keep_both",
    "add_audit_tags": True,
    "audit_tag_prefix": "merge_mate",
    "write_audit_log": False,
    "protected_fields": [],
    "normalization": {
        "strip_html": True,
        "strip_sound_refs": True,
        "case_fold": True,
        "trim": True,
        "collapse_whitespace": True,
        "strip_punctuation": False,
        "strip_accents": False,
    },
    "field_name_hints": {
        "source": [
            "front",
            "word",
            "term",
            "expression",
            "vocab",
            "vocabulary",
            "sentence",
        ],
        "meaning": [
            "back",
            "meaning",
            "translation",
            "definition",
            "gloss",
            "answer",
        ],
        "reading": [
            "reading",
            "pronunciation",
            "kana",
            "pinyin",
            "romaji",
            "ipa",
        ],
        "extra": [
            "example",
            "sentence",
            "hint",
        ],
    },
    "note_type_settings": {
        "_default": {
            "source_fields": [],
            "meaning_fields": [],
            "reading_fields": [],
            "extra_match_fields": [],
            "protected_fields": [],
            "excluded_merge_fields": [],
        }
    },
    "matching": {
        "exact_source": True,
        "exact_meaning": True,
        "exact_source_and_meaning": True,
        "exact_reading": False,
        "exact_extra": False,
        "fuzzy_enabled": False,
        "fuzzy_threshold": 0.92,
        "fuzzy_max_existing_values": 5000,
        "synonym_enabled": False,
    },
    "synonyms": {},
}


def load_config(mw, addon_module: str) -> dict:
    config = deepcopy(DEFAULT_CONFIG)
    try:
        user_config = mw.addonManager.getConfig(addon_module) or {}
    except Exception:
        user_config = {}
    return _deep_merge(config, user_config)


def _deep_merge(base: dict, override: dict) -> dict:
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            _deep_merge(base[key], value)
        else:
            base[key] = value
    return base
