from datetime import datetime
from typing import List, Dict, Any
from storage import load_notes, save_notes

def add_note(title: str, body: str) -> Dict[str, Any]:
    notes = load_notes()
    note = {
        "id": len(notes) + 1,
        "title": title.strip(),
        "body": body.strip(),
        "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }
    notes.append(note)
    save_notes(notes)
    return note

def list_notes() -> List[Dict[str, Any]]:
    return load_notes()

def search_notes(query: str) -> List[Dict[str, Any]]:
    q = query.strip().lower()
    if not q:
        return []
    notes = load_notes()
    return [
        n for n in notes
        if q in n["title"].lower() or q in n["body"].lower()
    ]
