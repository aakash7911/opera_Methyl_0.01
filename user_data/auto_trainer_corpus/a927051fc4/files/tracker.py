from typing import Any
from database import BookVaultDatabase

class ReadingTrackerService:
    def __init__(self, db: BookVaultDatabase) -> None:
        self.db = db

    def add_new_book(self, title: str, author: str, total_pages: int) -> int:
        if not title.strip() or not author.strip():
            raise ValueError("বইয়ের নাম এবং লেখকের নাম খালি রাখা যাবে না।")
        if total_pages <= 0:
            raise ValueError("মোট পৃষ্ঠা সংখ্যা ০-এর বেশি হতে হবে।")
        return self.db.add_book(title, author, total_pages)

    def log_progress(self, book_id: int, page: int) -> dict[str, Any]:
        if page < 0:
            raise ValueError("পৃষ্ঠা নম্বর ঋণাত্মক হতে পারে না।")
        updated = self.db.update_progress(book_id, page)
        if updated is None:
            raise LookupError(f"আইডি {book_id} যুক্ত কোনো বই পাওয়া যায়নি।")
        total = updated["total_pages"]
        current = updated["current_page"]
        updated["completion_pct"] = round((current / total) * 100, 1) if total > 0 else 0.0
        return updated

    def save_note(self, book_id: int, page_number: int, note_text: str) -> int:
        if not note_text.strip():
            raise ValueError("নোট খালি রাখা যাবে না।")
        if page_number < 0:
            raise ValueError("পৃষ্ঠা নম্বর ঋণাত্মক হতে পারে না।")
        note_id = self.db.add_note(book_id, page_number, note_text)
        if note_id is None:
            raise LookupError(f"আইডি {book_id} যুক্ত কোনো বই পাওয়া যায়নি।")
        return note_id

    def get_library_overview(self, status: str | None = None) -> list[dict[str, Any]]:
        valid_statuses = {"unread", "reading", "completed"}
        if status is not None and status not in valid_statuses:
            raise ValueError("অবস্থা অবশ্যই 'unread', 'reading', অথবা 'completed' হতে হবে।")
        books = self.db.list_books(status=status)
        for book in books:
            total = book["total_pages"]
            current = book["current_page"]
            book["completion_pct"] = round((current / total) * 100, 1) if total > 0 else 0.0
        return books

    def view_book_notes(self, book_id: int) -> list[dict[str, Any]]:
        books = {b["id"]: b for b in self.db.list_books()}
        if book_id not in books:
            raise LookupError(f"আইডি {book_id} যুক্ত কোনো বই পাওয়া যায়নি।")
        return self.db.get_notes_for_book(book_id)

    def remove_book(self, book_id: int) -> None:
        deleted = self.db.delete_book(book_id)
        if not deleted:
            raise LookupError(f"আইডি {book_id} যুক্ত কোনো বই পাওয়া যায়নি।")
