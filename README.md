# Anki Merge Mate

Anki Merge Mate is an Anki add-on that helps you clean up duplicate notes after importing text files. It checks newly imported or updated notes against your existing collection and opens a review window where you can keep both notes, overwrite an existing note, skip the new note, or merge fields.

## Why You Need It

Anki's importer can add duplicates, ignore duplicates, or update existing notes before you have a chance to compare the changes. Anki Merge Mate gives you a safer review step so vocabulary cards, translations, examples, and other note fields do not get silently duplicated or overwritten.

## What It Does

- Adds a `Tools > Anki Merge Mate` menu to Anki.
- Imports TSV, CSV, or TXT files through a review-first workflow with field mapping.
- Reviews the last import or recently added notes for likely duplicates.
- Detects duplicates by comparing source fields, meaning fields, reading fields, extra fields, similar text, and optional synonym lists.
- Lets you choose what happens to each conflict: keep both, overwrite existing, skip the new note, or merge fields.
- Uses Anki collection APIs for changes, so applied decisions should be undoable through Anki.
- Can add optional tags to affected notes and can write an optional local audit log.

## Basic Use

1. Install this folder as an Anki add-on.
2. Restart Anki.
3. Open `Tools > Anki Merge Mate > Import Text File`.
4. Choose your file, note type, deck, separator, and field mapping.
5. Import the rows.
6. Review any conflicts.
7. Choose whether to keep, overwrite, skip, or merge.

The dedicated Anki Merge Mate import command imports rows as new notes first, then opens the duplicate resolver. This prevents Anki from silently updating existing notes before you can compare them.

## Menu Commands

- `Import Text File`: opens the Anki Merge Mate import dialog for TXT, TSV, or CSV files.
- `Review Last Import`: reviews the most recent import detected by Anki Merge Mate.
- `Review Recent Notes`: reviews notes added within the configured recent-notes window.
- `Settings`: opens the friendly settings window.

Anki Merge Mate can also show a `Merge Mate Import` button on the Anki home screen. This can be turned on or off in Settings.

## Import Dialog

- `File`: the text file you want to import.
- `Field separator`: choose `Tab`, `Comma`, or `Semicolon`.
- `Note type`: the Anki note type to create.
- `Deck`: the deck where imported notes should go.
- `First row contains field names`: turn this on when the first row is a header row, not a card.
- `Field mapping`: choose which file column should fill each Anki field.
- `Preview`: shows the first rows that will be imported.
- `Import with Anki Merge Mate`: imports the rows and then opens the resolver when possible duplicates are found.

## Resolver Decisions

Each possible duplicate is shown with the new note and the existing note. You choose one decision per conflict.

- `Keep both`: leaves both notes in the collection.
- `Overwrite existing`: copies the new note's values into the existing note, except protected fields, then removes the newly imported note.
- `Skip new note`: removes the newly imported note and keeps the existing note unchanged.
- `Merge fields`: combines the new note with the existing note using field-level merge choices, then removes the newly imported note.

For imports where Anki already updated an existing note, Anki Merge Mate shows the note before and after the import:

- `Keep both`: restores the original existing note and creates a separate note from the imported update.
- `Overwrite existing`: accepts Anki's imported update.
- `Skip new note`: restores the note to its original values from before import.
- `Merge fields`: merges the before-import and after-import values.

## Merge Field Choices

When you choose `Merge fields`, each field can have its own merge rule.

- `Keep existing`: keeps the value already in the existing note.
- `Use new`: replaces the existing value with the imported value.
- `Append new`: adds the imported value after the existing value, separated with `<br>`.
- `Prepend new`: adds the imported value before the existing value, separated with `<br>`.
- `Custom`: uses text you type manually.

Protected fields and fields excluded from merge are not overwritten by overwrite or merge decisions.

## Settings

Open settings from:

```text
Tools > Anki Merge Mate > Settings
```

The settings window has three tabs: `General`, `Matching`, and `Note Types`.

## General Settings

### Behavior

- `Enable Anki Merge Mate`: turns the add-on on or off. Default: on.
- `Open resolver automatically after import`: when enabled, Anki Merge Mate tries to open the resolver after an import it can detect. Default: on.
- `Show Merge Mate Import button on Anki home screen`: adds a shortcut button to the Anki home/deck screen. Default: on.
- `Compare across different note types`: when off, notes are only compared against notes of the same note type. When on, notes can match even if their note types are different. Default: off.
- `Detect duplicates inside the imported batch`: when off, imported notes are compared against the existing collection. When on, imported notes can also be compared against other notes from the same import. Default: off.
- `Recent notes window, minutes`: controls how far back `Review Recent Notes` looks. For example, `30` means it reviews notes added in the last 30 minutes. Default: `30`.
- `Maximum candidates per new note`: limits how many possible existing-note matches are shown for each new note. Higher values show more possible matches but can make review slower and noisier. Default: `8`.
- `Auto-open delay, milliseconds`: how long Anki Merge Mate waits after an import before opening the resolver. A small delay gives Anki time to finish updating the screen. Default: `350`.
- `Default decision`: the decision pre-selected for new conflicts. The default is usually safest as `Keep both`, because it avoids deleting or overwriting anything until the user chooses otherwise. Default: `Keep both`.

### Safety and Audit

- `Add Merge Mate tags to affected notes`: adds tags such as `merge_mate::kept`, `merge_mate::merged`, or `merge_mate::overwritten` to notes affected by decisions. Default: on.
- `Write audit log in user_files`: writes a local JSONL log file named `user_files/merge_mate_audit.jsonl`. The log records decision summaries, note IDs, match scores, match reasons, and matched field names. It does not need to exist for the add-on to work. Default: off.

The `user_files` folder is ignored by Git in this repository so local audit logs are not meant to be uploaded.

## Matching Settings

The Matching tab controls what should count as a possible duplicate.

For Basic notes, `Front/source` means the `Front` field and `Back/meaning` means the `Back` field. For custom note types, configure your own fields on the `Note Types` tab.

### Duplicate Signals

- `Front/source and Back/meaning both match`: strongest default match. A note is considered a likely duplicate when both the source field and meaning field match after normalization. Default: on.
- `Front/source field matches`: matches notes with the same source word, term, sentence, or prompt. Default: on.
- `Back/meaning field matches`: matches notes with the same meaning, translation, definition, or answer. Default: on.
- `Reading or pronunciation field matches`: optionally matches notes with the same reading, pronunciation, kana, pinyin, romaji, IPA, or similar field. Default: off.
- `Example or extra field matches`: optionally matches notes with the same example sentence, hint, or other extra matching field. Default: off.
- `Similar Front/source text`: enables fuzzy matching for source fields. This can catch small spelling differences, but it may also produce more false positives. Default: off.
- `Synonyms from my list match`: lets your custom synonym list create matches. For example, `home: house, dwelling` lets `home`, `house`, and `dwelling` match each other after normalization. Default: off.

### Similar-Text Threshold

`Similar-text threshold` controls how strict fuzzy matching is when `Similar Front/source text` is enabled.

- The value ranges from `0.50` to `1.00`.
- `1.00` means the text must be almost exactly the same.
- Lower values are more forgiving and catch looser matches.
- Higher values are stricter and reduce false positives.
- The default is `0.92`, which is intentionally strict.

Example: a high threshold may catch tiny changes like extra punctuation, spacing, or a small typo. A lower threshold may also catch related-looking words that are not truly duplicates. For short vocabulary terms, keep this setting high because short words can look similar by accident.

Fuzzy matching only checks source fields, skips very short source values, and is disabled by default.

### How Text Is Compared

These settings normalize text before matching. They do not change your notes; they only change how Anki Merge Mate compares values.

- `Ignore HTML tags`: treats `<b>house</b>` like `house`. Default: on.
- `Ignore [sound:...] references`: ignores Anki sound references when comparing. Default: on.
- `Ignore letter case`: treats `House` and `house` as the same. Default: on.
- `Trim leading and trailing spaces`: ignores spaces at the start or end of a field. Default: on.
- `Collapse repeated spaces`: treats repeated spaces as a single space. Default: on.
- `Ignore punctuation`: removes punctuation before comparison. This is off by default because punctuation can matter in some languages and sentences. Default: off.
- `Ignore accents/diacritics`: treats accented and unaccented letters as equivalent. This is off by default because accents can change meaning in many languages. Default: off.

### My Synonym Lists

Add one synonym group per line:

```text
home: house, dwelling
car: automobile, vehicle
```

The word before the colon and every comma-separated value after it are treated as equivalent for matching. Synonyms are normalized using the same normalization settings above.

## Note Type Settings

The Note Types tab tells Anki Merge Mate which fields have which role for each note type.

- `Note type`: choose which Anki note type you are configuring.
- `Guess Fields`: automatically checks fields based on common names like `Front`, `Back`, `word`, `meaning`, `translation`, `reading`, or `example`.
- `Use custom field mapping for this note type`: turns on custom field roles for the selected note type.
- `Front / word / source fields`: fields that contain the prompt, word, term, expression, sentence, or source text.
- `Back / meaning / translation fields`: fields that contain the answer, meaning, translation, definition, or gloss.
- `Reading / pronunciation fields`: fields that contain readings, pronunciations, kana, pinyin, romaji, IPA, or similar pronunciation data.
- `Extra match fields`: optional fields used for extra duplicate signals, such as examples or hints.
- `Never overwrite these fields`: fields protected from overwrite and merge actions.
- `Exclude these fields from merge`: fields skipped by merge actions. These are also treated as protected during merging.

If no custom mapping is configured, Anki Merge Mate tries to infer fields from common field names. For Basic notes, it falls back to the first field as source and the second field as meaning.

## Advanced JSON Settings

Most users should use the Settings window. Advanced users can also edit the add-on JSON config.

- `enabled`: same as `Enable Anki Merge Mate`.
- `auto_review_after_import`: same as `Open resolver automatically after import`.
- `show_home_import_button`: same as `Show Merge Mate Import button on Anki home screen`.
- `post_import_review_delay_ms`: same as `Auto-open delay, milliseconds`.
- `recent_import_minutes`: same as `Recent notes window, minutes`.
- `max_snapshot_note_ids`: maximum collection size for a full before-import snapshot. If the collection is larger, Anki Merge Mate uses a lighter new-note detection fallback and may not detect updated existing notes from that import.
- `max_candidates_per_new_note`: same as `Maximum candidates per new note`.
- `match_across_note_types`: same as `Compare across different note types`.
- `compare_with_import_batch`: same as `Detect duplicates inside the imported batch`.
- `default_action`: the internal value for the default decision. Possible values are `keep_both`, `overwrite_existing`, `skip_new`, and `merge_fields`.
- `add_audit_tags`: same as `Add Merge Mate tags to affected notes`.
- `audit_tag_prefix`: the prefix used for audit tags. The default is `merge_mate`, producing tags like `merge_mate::kept`.
- `write_audit_log`: same as `Write audit log in user_files`.
- `protected_fields`: global field names protected from overwrite and merge actions for all note types.
- `normalization`: stores the text-comparison options from `How text is compared`.
- `field_name_hints`: words used by `Guess Fields` and automatic field inference.
- `note_type_settings`: per-note-type field role settings.
- `matching`: stores the duplicate-signal options from the Matching tab.
- `fuzzy_max_existing_values`: advanced fuzzy-match performance guard. If there are too many source values to compare, fuzzy matching stops instead of doing a very slow scan.
- `synonyms`: stores the synonym groups from `My synonym lists`.

## Recommended Defaults

For most users, start with the defaults:

- Keep exact source and meaning matching enabled.
- Keep fuzzy matching disabled until you know you need it.
- Keep `Similar-text threshold` high, around `0.92`, if fuzzy matching is enabled.
- Keep audit logging disabled unless you specifically need a local decision record.
- Configure note-type fields before importing large files.

## Known Limitations

- Automatic import detection depends on Anki import entry points. If an import path is not detected, use `Review Recent Notes`.
- Very large collections may need lighter import detection, which can reduce update detection.
- Fuzzy matching can be noisy for short vocabulary words.
- Synonym matching only uses synonym lists you provide.
- Full collection replacement imports are not the main target of this add-on.
"# Anki-Merge-Mate" 
