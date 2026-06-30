"""Text normalization helpers used by duplicate matching."""

from __future__ import annotations

import html
import re
import unicodedata


_TAG_RE = re.compile(r"<[^>]+>")
_SOUND_RE = re.compile(r"\[sound:[^\]]+\]", re.IGNORECASE)
_WHITESPACE_RE = re.compile(r"\s+")


def normalize_field(value: str, config: dict) -> str:
    text = "" if value is None else str(value)

    if config.get("strip_sound_refs", True):
        text = _SOUND_RE.sub(" ", text)

    if config.get("strip_html", True):
        text = _TAG_RE.sub(" ", text)
        text = html.unescape(text)

    if config.get("strip_accents", False):
        text = "".join(
            char
            for char in unicodedata.normalize("NFD", text)
            if unicodedata.category(char) != "Mn"
        )

    if config.get("strip_punctuation", False):
        text = "".join(
            " " if unicodedata.category(char).startswith(("P", "S")) else char
            for char in text
        )

    if config.get("case_fold", True):
        text = text.casefold()

    if config.get("collapse_whitespace", True):
        text = _WHITESPACE_RE.sub(" ", text)

    if config.get("trim", True):
        text = text.strip()

    return text
