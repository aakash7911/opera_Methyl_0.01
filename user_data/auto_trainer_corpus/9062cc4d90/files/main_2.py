import json
import os
import threading
import uuid
from typing import Optional
from app.models import Note, NoteCreate, NoteUpdate

class NoteStorage:
    def __init__(self, filepath: str = "data/notes.json") -> None:
        self.filepath = filepath
        self._lock = threading.Lock()
        self._ensure_file()

    def _ensure_file(self) -> None:
        directory = os.path.dirname(self.filepath)
        if directory:
            os.makedirs(directory, exist_ok=True)
        if not os.path.exists(self.filepath):
            with open(self.filepath, "w", encoding="utf-8") as f:
                json.dump([], f, ensure_ascii=False, indent=2)

    def _read_all(self) -> list[dict]:
        with open(self.filepath, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, list) else []

    def _write_all(self, records: list[dict]) -> None:
        temp_path = f"{self.filepath}.tmp"
        with open(temp_path, "w", encoding="utf-8") as f:
            json.dump(records, f, ensure_ascii=False, indent=2)
        os.replace(temp_path, self.filepath)

    def list_notes(self, query: Optional[str] = None, tag: Optional[str] = None) -> list[Note]:
        with self._lock:
            records = self._read_all()
            notes = [Note(**item) for item in records]

        if query:
            q = query.strip().lower()
            notes = [
                n for n in notes
                if q in n.title.lower() or q in n.content.lower() or any(q in t.lower() for t in n.tags)
            ]

        if tag:
            t_norm = tag.strip().lower()
            notes = [n for n in notes if any(t.lower() == t_norm for t in n.tags)]

        return notes

    def get_note(self, note_id: str) -> Optional[Note]:
        with self._lock:
            for item in self._read_all():
                if item.get("id") == note_id:
                    return Note(**item)
        return None

    def create_note(self, payload: NoteCreate) -> Note:
        now = Note.now_iso()
        cleaned_tags = sorted({t.strip() for t in payload.tags if t.strip()})
        note = Note(
            id=str(uuid.uuid4()),
            title=payload.title.strip(),
            content=payload.content,
            tags=cleaned_tags,
            created_at=now,
            updated_at=now,
        )
        with self._lock:
            records = self._read_all()
            records.append(note.model_dump())
            self._write_all(records)
        return note

    def update_note(self, note_id: str, payload: NoteUpdate) -> Optional[Note]:
        with self._lock:
            records = self._read_all()
            for idx, item in enumerate(records):
                if item.get("id") == note_id:
                    current = Note(**item)
                    updated_title = payload.title.strip() if payload.title is not None else current.title
                    updated_content = payload.content if payload.content is not None else current.content
                    if payload.tags is not None:
                        updated_tags = sorted({t.strip() for t in payload.tags if t.strip()})
                    else:
                        updated_tags = current.tags

                    updated = Note(
                        id=current.id,
                        title=updated_title,
                        content=updated_content,
                        tags=updated_tags,
                        created_at=current.created_at,
                        updated_at=Note.now_iso(),
                    )
                    records[idx] = updated.model_dump()
                    self._write_all(records)
                    return updated
        return None

    def delete_note(self, note_id: str) -> bool:
        with self._lock:
            records = self._read_all()
            remaining = [item for item in records if item.get("id") != note_id]
            if len(remaining) == len(records):
                return False
            self._write_all(remaining)
            return True
