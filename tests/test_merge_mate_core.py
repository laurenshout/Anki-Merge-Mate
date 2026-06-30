from __future__ import annotations

import sys
import unittest
from pathlib import Path


PACKAGE_PARENT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PACKAGE_PARENT))

from Anki_Importer.actions import ApplySummary, apply_decisions, _merged_value
from Anki_Importer.config import DEFAULT_CONFIG
from Anki_Importer.matching import conflicts_from_updated_notes, find_conflicts
from Anki_Importer.models import ACTION_SKIP_NEW, DuplicateConflict, NoteSnapshot, UpdatedNote
from Anki_Importer.normalization import normalize_field


class FakeDB:
    def __init__(self, notes, note_decks):
        self.notes = notes
        self.note_decks = note_decks

    def all(self, query, *args):
        if query == "select id, mid, flds from notes":
            return self.notes
        if query == "select nid, min(did) from cards group by nid":
            return self.note_decks
        raise AssertionError(f"unexpected query: {query}")


class FakeModels:
    def __init__(self, models):
        self.models = models

    def get(self, model_id):
        return self.models[model_id]


class FakeDecks:
    def name(self, deck_id):
        return f"Deck {deck_id}"


class FakeCollection:
    def __init__(self):
        self.db = FakeDB(
            notes=[
                (1000, 1, "casa\x1fhouse"),
                (2000, 1, " Casa \x1fHOUSE"),
            ],
            note_decks=[
                (1000, 10),
                (2000, 10),
            ],
        )
        self.models = FakeModels(
            {
                1: {
                    "name": "Basic",
                    "flds": [{"name": "Front"}, {"name": "Back"}],
                }
            }
        )
        self.decks = FakeDecks()


class FakeActionDB:
    def __init__(self, collection):
        self.collection = collection

    def scalar(self, query, *args):
        if query.startswith("select count() from cards where nid in"):
            return sum(1 for note_id in args if note_id in self.collection.cards)
        raise AssertionError(f"unexpected query: {query}")


class FakeActionCollection:
    def __init__(self):
        self.notes = {1000: object(), 2000: object(), 2001: object()}
        self.cards = {1000, 2000, 2001}
        self.db = FakeActionDB(self)

    def get_note(self, note_id):
        if note_id not in self.notes:
            raise KeyError(note_id)
        return self.notes[note_id]

    def remove_notes(self, note_ids):
        for note_id in note_ids:
            self.notes.pop(note_id, None)
            self.cards.discard(note_id)


class NormalizationTests(unittest.TestCase):
    def test_normalizes_html_case_and_whitespace(self):
        value = normalize_field("<b> Casa </b>   Grande", DEFAULT_CONFIG["normalization"])
        self.assertEqual(value, "casa grande")


class MatchingTests(unittest.TestCase):
    def test_finds_exact_normalized_source_and_meaning_duplicate(self):
        conflicts = find_conflicts(FakeCollection(), [2000], DEFAULT_CONFIG)

        self.assertEqual(len(conflicts), 1)
        self.assertEqual(conflicts[0].new_note_id, 2000)
        self.assertEqual(conflicts[0].existing_note_id, 1000)
        self.assertEqual(conflicts[0].match_score, 1.0)
        self.assertIn("Front/source and Back/meaning", conflicts[0].match_reason)

    def test_updated_note_import_becomes_review_conflict(self):
        before = NoteSnapshot(
            note_id=123,
            model_id=1,
            note_type_name="Basic",
            deck_id=10,
            deck_name="Merge Mate Test",
            fields={"Front": "At Last", "Back": "드디어"},
            tags=[],
        )
        after = NoteSnapshot(
            note_id=123,
            model_id=1,
            note_type_name="Basic",
            deck_id=10,
            deck_name="Merge Mate Test",
            fields={"Front": "At Last", "Back": "결국"},
            tags=[],
        )

        conflicts = conflicts_from_updated_notes([UpdatedNote(before=before, after=after)])

        self.assertEqual(len(conflicts), 1)
        self.assertTrue(conflicts[0].is_update_conflict)
        self.assertEqual(conflicts[0].existing_fields["Back"], "드디어")
        self.assertEqual(conflicts[0].new_fields["Back"], "결국")
        self.assertIn("Back", conflicts[0].matched_fields)


class MergeTests(unittest.TestCase):
    def test_append_merge_preserves_existing_when_new_is_already_present(self):
        self.assertEqual(
            _merged_value("one<br>two", "two", "append_new", ""),
            "one<br>two",
        )

    def test_custom_merge_uses_custom_value(self):
        self.assertEqual(
            _merged_value("old", "new", "custom", "edited"),
            "edited",
        )


class ApplySummaryTests(unittest.TestCase):
    def test_message_includes_new_card_count_when_available(self):
        summary = ApplySummary(kept=1, skipped=2, new_cards_created=7)

        message = summary.to_message()

        self.assertIn("New cards created: 7", message)
        self.assertIn("Kept both: 1", message)
        self.assertIn("Skipped new notes: 2", message)

    def test_new_card_count_reflects_skipped_imported_notes(self):
        conflict = DuplicateConflict(
            id="2000:1000",
            new_note_id=2000,
            existing_note_id=1000,
            note_type_name="Basic",
            existing_note_type_name="Basic",
            deck_name="Import",
            existing_deck_name="Existing",
            matched_fields=[],
            match_score=1.0,
            match_reason="test",
            new_fields={},
            existing_fields={},
            selected_action=ACTION_SKIP_NEW,
        )

        summary = apply_decisions(
            FakeActionCollection(),
            [conflict],
            {"write_audit_log": False},
            imported_note_ids={2000, 2001},
            addon_module="Anki_Importer",
        )

        self.assertEqual(summary.skipped, 1)
        self.assertEqual(summary.new_cards_created, 1)


if __name__ == "__main__":
    unittest.main()
