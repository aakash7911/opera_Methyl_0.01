from datetime import datetime
from typing import Any, Dict, List, Optional
from storage import NoteStorage

class NoteManager:
    def __init__(self, storage: NoteStorage) -> None:
        self.storage = storage
        self.notes: List[Dict[str, Any]] = self.storage.load_notes()

    def _next_id(self) -> int:
        if not self.notes:
            return 1
        return max(int(note.get("id", 0)) for note in self.notes) + 1

    def add_note(self, title: str, content: str) -> Dict[str, Any]:
        note = {
            "id": self._next_id(),
            "title": title.strip(),
            "content": content.strip(),
            "created_at": datetime.now().isoformat(timespec="seconds"),
        }
        self.notes.append(note)
        self.storage.save_notes(self.notes)
        return note

    def list_notes(self) -> List[Dict[str, Any]]:
        return list(self.notes)

    def delete_note(self, note_id: int) -> bool:
        remaining = [n for n in self.notes if int(n.get("id", -1)) != note_id]
        if len(remaining) == len(self.notes):
            return False
        self.notes = remaining
        self.storage.save_notes(self.notes)
        return True

    def search_notes(self, keyword: str) -> List[Dict[str, Any]]:
        key = keyword.strip().lower()
        return [
            n
            for n in self.notes
            if key in str(n.get("title", "")).lower()
            or key in str(n.get("content", "")).lower()
        ]
