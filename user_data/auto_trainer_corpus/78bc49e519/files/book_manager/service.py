from typing import List
from book_manager.models import Book, VALID_STATUSES
from book_manager.storage import BookStorage

class ReadingService:
    def __init__(self, storage: BookStorage) -> None:
        self.storage = storage

    def add_book(self, title: str, author: str) -> Book:
        books = self.storage.load_books()
        next_id = max((b.book_id for b in books), default=0) + 1
        book = Book(
            book_id=next_id,
            title=title.strip(),
            author=author.strip(),
            status="unread",
        )
        books.append(book)
        self.storage.save_books(books)
        return book

    def list_books(self, status_filter: str | None = None) -> List[Book]:
        books = self.storage.load_books()
        if status_filter:
            if status_filter not in VALID_STATUSES:
                raise ValueError(f"Invalid status: {status_filter}")
            return [b for b in books if b.status == status_filter]
        return books

    def update_status(self, book_id: int, status: str, rating: int | None = None) -> Book:
        if status not in VALID_STATUSES:
            raise ValueError(f"Invalid status: {status}")
        if rating is not None and not (1 <= rating <= 5):
            raise ValueError("Rating must be between 1 and 5")

        books = self.storage.load_books()
        for book in books:
            if book.book_id == book_id:
                book.status = status
                if rating is not None:
                    book.rating = rating
                self.storage.save_books(books)
                return book
        raise LookupError(f"Book with id {book_id} not found")

    def delete_book(self, book_id: int) -> bool:
        books = self.storage.load_books()
        remaining = [b for b in books if b.book_id != book_id]
        if len(remaining) == len(books):
            return False
        self.storage.save_books(remaining)
        return True
