from typing import Optional
from fastapi import FastAPI, HTTPException, Query, status
from app.models import NoteCreate, NoteResponse, NoteStore, NoteUpdate

app = FastAPI(title="Notes & Tag Manager API", version="1.0.0")
store = NoteStore()

@app.get("/health")
def health_check() -> dict[str, str]:
    return {"status": "ok"}

@app.post("/notes", response_model=NoteResponse, status_code=status.HTTP_201_CREATED)
def create_note(payload: NoteCreate) -> NoteResponse:
    if not payload.title.strip():
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Title cannot be blank spaces.",
        )
    return store.create(payload)

@app.get("/notes", response_model=list[NoteResponse])
def list_notes(
    tag: Optional[str] = Query(default=None, description="Filter notes by exact tag"),
    q: Optional[str] = Query(default=None, description="Search in title, content, or tags"),
) -> list[NoteResponse]:
    return store.list_notes(tag=tag, query=q)

@app.get("/notes/{note_id}", response_model=NoteResponse)
def get_note(note_id: int) -> NoteResponse:
    if note_id <= 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="note_id must be a positive integer.",
        )
    note = store.get(note_id)
    if note is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Note with id {note_id} not found.",
        )
    return note

@app.patch("/notes/{note_id}", response_model=NoteResponse)
def update_note(note_id: int, payload: NoteUpdate) -> NoteResponse:
    if note_id <= 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="note_id must be a positive integer.",
        )
    if payload.title is not None and not payload.title.strip():
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Title cannot be blank spaces.",
        )
    updated = store.update(note_id, payload)
    if updated is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Note with id {note_id} not found.",
        )
    return updated

@app.delete("/notes/{note_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_note(note_id: int) -> None:
    if note_id <= 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="note_id must be a positive integer.",
        )
    deleted = store.delete(note_id)
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Note with id {note_id} not found.",
        )

@app.get("/tags", response_model=dict[str, int])
def list_tags() -> dict[str, int]:
    return store.all_tags()
