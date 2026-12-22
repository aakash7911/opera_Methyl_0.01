import json
from pathlib import Path
from typing import List
from book_manager.models import Book

class BookStorage:
    def __init__(self, file_path: Path) -> None:
        self.file_path = file_path

    def load_books(self) -> List[Book]:
        if not self.file_path.exists():
            return []
        raw_text = self.file_path.read_text(encoding="utf-8").strip()
        if not raw_text:
            return []
        items = json.loads(raw_text)
        return [Book.from_dict(item) for item in items]

    def save_books(self, books: List[Book]) -> None:
        self.file_path.parent.mkdir(parents=True, exist_ok=True)
        payload = [book.to_dict() for book in books]
        self.file_path.write_text(
            json.dumps(payload, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
