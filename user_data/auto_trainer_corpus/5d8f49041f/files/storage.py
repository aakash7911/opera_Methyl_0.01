import json
from pathlib import Path
from typing import Any, Dict, List

class NoteStorage:
    def __init__(self, file_path: str = "notes.json") -> None:
        self.path = Path(file_path)

    def load_notes(self) -> List[Dict[str, Any]]:
        if not self.path.exists():
            return []
        try:
            with self.path.open("r", encoding="utf-8") as f:
                data = json.load(f)
                return data if isinstance(data, list) else []
        except (json.JSONDecodeError, OSError):
            return []

    def save_notes(self, notes: List[Dict[str, Any]]) -> None:
        with self.path.open("w", encoding="utf-8") as f:
            json.dump(notes, f, ensure_ascii=False, indent=2)
