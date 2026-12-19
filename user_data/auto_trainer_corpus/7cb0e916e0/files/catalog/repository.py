from typing import List, Optional
from catalog.models import Book

class BookCatalog:
    def __init__(self) -> None:
        self._books: List[Book] = []

    def add_book(self, book: Book) -> None:
        if self.find_by_isbn(book.isbn) is not None:
            raise ValueError(f"Ya existe un libro con ISBN {book.isbn}")
        self._books.append(book)

    def find_by_isbn(self, isbn: str) -> Optional[Book]:
        for book in self._books:
            if book.isbn == isbn:
                return book
        return None

    def search(self, query: str = "", genre: str = "") -> List[Book]:
        q = query.strip().lower()
        g = genre.strip().lower()
        results = []
        for book in self._books:
            matches_query = (
                not q
                or q in book.title.lower()
                or q in book.author.lower()
                or q in book.isbn.lower()
            )
            matches_genre = not g or g == book.genre.lower()
            if matches_query and matches_genre:
                results.append(book)
        return results
