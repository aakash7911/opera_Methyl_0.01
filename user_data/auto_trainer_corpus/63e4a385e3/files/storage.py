import json
from pathlib import Path
from typing import Any

class NoteStorage:
    def __init__(self, file_path: str = "notes_data.json") -> None:
        self.path = Path(file_path)
        if not self.path.exists():
            self._write_notes([])

    def _read_notes(self) -> list[dict[str, Any]]:
        raw = self.path.read_text(encoding="utf-8").strip()
        if not raw:
            return []
        data = json.loads(raw)
        return data if isinstance(data, list) else []

    def _write_notes(self, notes: list[dict[str, Any]]) -> None:
        self.path.write_text(
            json.dumps(notes, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def add_note(self, title: str, content: str) -> dict[str, Any]:
        notes = self._read_notes()
        next_id = max((item.get("id", 0) for item in notes), default=0) + 1
        note = {"id": next_id, "title": title.strip(), "content": content.strip()}
        notes.append(note)
        self._write_notes(notes)
        return note

    def list_notes(self) -> list[dict[str, Any]]:
        return self._read_notes()

    def search_notes(self, keyword: str) -> list[dict[str, Any]]:
        needle = keyword.strip().lower()
        return [
            item
            for item in self._read_notes()
            if needle in item.get("title", "").lower()
            or needle in item.get("content", "").lower()
        ]

    def delete_note(self, note_id: int) -> bool:
        notes = self._read_notes()
        remaining = [item for item in notes if item.get("id") != note_id]
        if len(remaining) == len(notes):
            return False
        self._write_notes(remaining)
        return True
