"""Local notes stored on the hub. Template for new integrations.

Swap the storage for Notion or Obsidian later; keep the function signatures.
"""
import json
from datetime import datetime

import config

NOTES_FILE = config.DATA_DIR / "notes.jsonl"


def _load() -> list[dict]:
    if not NOTES_FILE.exists():
        return []
    with NOTES_FILE.open() as f:
        return [json.loads(line) for line in f if line.strip()]


def save_note(text: str) -> str:
    """Save a short note for the user.

    Args:
        text: The note, in the user's words.
    """
    note = {"text": text.strip(), "saved": datetime.now().isoformat(timespec="minutes")}
    with NOTES_FILE.open("a") as f:
        f.write(json.dumps(note) + "\n")
    return f"Saved note: {note['text']}"


def search_notes(query: str, limit: int = 3) -> list[dict]:
    """Find the user's notes that best match a query. Returns the newest matches first.

    Args:
        query: Words to look for. Use an empty string to list the most recent notes.
        limit: Maximum number of notes to return.
    """
    words = [w for w in query.lower().split() if len(w) > 2]
    scored = []
    for i, note in enumerate(_load()):
        score = sum(w in note["text"].lower() for w in words) if words else 1
        if score:
            scored.append((score, i, note))
    scored.sort(key=lambda s: (s[0], s[1]), reverse=True)
    return [note for _, _, note in scored[:limit]]
