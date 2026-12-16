from datetime import datetime, timezone
from typing import Optional
from pydantic import BaseModel, Field, field_validator

class NoteCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=120)
    content: str = Field(..., min_length=1, max_length=10000)
    tags: list[str] = Field(default_factory=list, max_length=20)

    @field_validator("tags")
    @classmethod
    def normalize_tags(cls, value: list[str]) -> list[str]:
        cleaned = []
        seen = set()
        for tag in value:
            norm = tag.strip().lower()
            if not norm:
                raise ValueError("Tag cannot be empty or whitespace only.")
            if len(norm) > 30:
                raise ValueError("Each tag must be 30 characters or fewer.")
            if norm not in seen:
                seen.add(norm)
                cleaned.append(norm)
        return cleaned

class NoteUpdate(BaseModel):
    title: Optional[str] = Field(default=None, min_length=1, max_length=120)
    content: Optional[str] = Field(default=None, min_length=1, max_length=10000)
    tags: Optional[list[str]] = Field(default=None, max_length=20)

    @field_validator("tags")
    @classmethod
    def validate_optional_tags(cls, value: Optional[list[str]]) -> Optional[list[str]]:
        if value is None:
            return None
        return NoteCreate.normalize_tags(value)

class NoteResponse(BaseModel):
    id: int
    title: str
    content: str
    tags: list[str]
    created_at: datetime
    updated_at: datetime

class NoteStore:
    def __init__(self) -> None:
        self._notes: dict[int, NoteResponse] = {}
        self._next_id: int = 1

    def create(self, payload: NoteCreate) -> NoteResponse:
        now = datetime.now(timezone.utc)
        note = NoteResponse(
            id=self._next_id,
            title=payload.title.strip(),
            content=payload.content,
            tags=payload.tags,
            created_at=now,
            updated_at=now,
        )
        self._notes[self._next_id] = note
        self._next_id += 1
        return note

    def list_notes(self, tag: Optional[str] = None, query: Optional[str] = None) -> list[NoteResponse]:
        results = list(self._notes.values())
        if tag:
            norm_tag = tag.strip().lower()
            results = [n for n in results if norm_tag in n.tags]
        if query:
            q = query.strip().lower()
            results = [
                n for n in results
                if q in n.title.lower() or q in n.content.lower() or any(q in t for t in n.tags)
            ]
        return results

    def get(self, note_id: int) -> Optional[NoteResponse]:
        return self._notes.get(note_id)

    def update(self, note_id: int, payload: NoteUpdate) -> Optional[NoteResponse]:
        existing = self._notes.get(note_id)
        if existing is None:
            return None
        updated_title = payload.title.strip() if payload.title is not None else existing.title
        updated_content = payload.content if payload.content is not None else existing.content
        updated_tags = payload.tags if payload.tags is not None else existing.tags
        updated = NoteResponse(
            id=existing.id,
            title=updated_title,
            content=updated_content,
            tags=updated_tags,
            created_at=existing.created_at,
            updated_at=datetime.now(timezone.utc),
        )
        self._notes[note_id] = updated
        return updated

    def delete(self, note_id: int) -> bool:
        if note_id not in self._notes:
            return False
        del self._notes[note_id]
        return True

    def all_tags(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for note in self._notes.values():
            for t in note.tags:
                counts[t] = counts.get(t, 0) + 1
        return dict(sorted(counts.items()))
