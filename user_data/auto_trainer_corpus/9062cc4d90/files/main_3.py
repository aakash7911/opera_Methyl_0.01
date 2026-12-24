from typing import Optional
from fastapi import FastAPI, HTTPException, Query, status
from app.models import Note, NoteCreate, NoteUpdate
from app.storage import NoteStorage

app = FastAPI(title="Methyl Notes API", version="1.0.0")
storage = NoteStorage(filepath="data/notes.json")

@app.get("/health")
def health_check() -> dict[str, str]:
    return {"status": "ok"}

@app.get("/notes", response_model=list[Note])
def list_notes(
    q: Optional[str] = Query(default=None, description="Search keyword"),
    tag: Optional[str] = Query(default=None, description="Filter by tag"),
) -> list[Note]:
    return storage.list_notes(query=q, tag=tag)

@app.get("/notes/{note_id}", response_model=Note)
def get_note(note_id: str) -> Note:
    note = storage.get_note(note_id)
    if not note:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Note not found")
    return note

@app.post("/notes", response_model=Note, status_code=status.HTTP_201_CREATED)
def create_note(payload: NoteCreate) -> Note:
    return storage.create_note(payload)

@app.patch("/notes/{note_id}", response_model=Note)
def update_note(note_id: str, payload: NoteUpdate) -> Note:
    updated = storage.update_note(note_id, payload)
    if not updated:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Note not found")
    return updated

@app.delete("/notes/{note_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_note(note_id: str) -> None:
    deleted = storage.delete_note(note_id)
    if not deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Note not found")
