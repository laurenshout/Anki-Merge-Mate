"""Small JSONL audit log helper for Anki Merge Mate."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path


def append_audit_event(addon_module: str, payload: dict) -> None:
    try:
        folder = Path(__file__).resolve().parent / "user_files"
        folder.mkdir(exist_ok=True)
        path = folder / "merge_mate_audit.jsonl"
        event = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "addon_module": addon_module,
            **payload,
        }
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(event, ensure_ascii=False, sort_keys=True) + "\n")
    except Exception:
        pass
