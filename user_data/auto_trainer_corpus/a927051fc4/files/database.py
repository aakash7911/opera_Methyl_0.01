import sqlite3
from pathlib import Path
from typing import Any

class BookVaultDatabase:
    def __init__(self, db_path: str = "books_vault.db") -> None:
        self.db_path = Path(db_path)
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        return conn

    def _initialize(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS books (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    author TEXT NOT NULL,
                    total_pages INTEGER NOT NULL CHECK(total_pages > 0),
                    current_page INTEGER NOT NULL DEFAULT 0 CHECK(current_page >= 0),
                    status TEXT NOT NULL DEFAULT 'unread' CHECK(status IN ('unread', 'reading', 'completed')),
                    created_at TEXT NOT NULL DEFAULT (datetime('now'))
                );

                CREATE TABLE IF NOT EXISTS reading_notes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    book_id INTEGER NOT NULL,
                    page_number INTEGER NOT NULL CHECK(page_number >= 0),
                    note_text TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT (datetime('now')),
                    FOREIGN KEY (book_id) REFERENCES books(id) ON DELETE CASCADE
                );
                """
            )

    def add_book(self, title: str, author: str, total_pages: int) -> int:
        with self._connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO books (title, author, total_pages, current_page, status)
                VALUES (?, ?, ?, 0, 'unread')
                """,
                (title.strip(), author.strip(), total_pages),
            )
            return int(cursor.lastrowid)

    def update_progress(self, book_id: int, current_page: int) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT id, total_pages FROM books WHERE id = ?",
                (book_id,),
            ).fetchone()
            if row is None:
                return None

            total_pages = int(row["total_pages"])
            clamped_page = max(0, min(current_page, total_pages))

            if clamped_page == 0:
                new_status = "unread"
            elif clamped_page >= total_pages:
                new_status = "completed"
            else:
                new_status = "reading"

            conn.execute(
                """
                UPDATE books
                SET current_page = ?, status = ?
                WHERE id = ?
                """,
                (clamped_page, new_status, book_id),
            )
            updated = conn.execute("SELECT * FROM books WHERE id = ?", (book_id,)).fetchone()
            return dict(updated) if updated else None

    def add_note(self, book_id: int, page_number: int, note_text: str) -> int | None:
        with self._connect() as conn:
            book = conn.execute("SELECT id FROM books WHERE id = ?", (book_id,)).fetchone()
            if book is None:
                return None
            cursor = conn.execute(
                """
                INSERT INTO reading_notes (book_id, page_number, note_text)
                VALUES (?, ?, ?)
                """,
                (book_id, page_number, note_text.strip()),
            )
            return int(cursor.lastrowid)

    def list_books(self, status: str | None = None) -> list[dict[str, Any]]:
        with self._connect() as conn:
            if status:
                rows = conn.execute(
                    "SELECT * FROM books WHERE status = ? ORDER BY id ASC",
                    (status,),
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM books ORDER BY id ASC").fetchall()
            return [dict(r) for r in rows]

    def get_notes_for_book(self, book_id: int) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, book_id, page_number, note_text, created_at
                FROM reading_notes
                WHERE book_id = ?
                ORDER BY page_number ASC, id ASC
                """,
                (book_id,),
            ).fetchall()
            return [dict(r) for r in rows]

    def delete_book(self, book_id: int) -> bool:
        with self._connect() as conn:
            cursor = conn.execute("DELETE FROM books WHERE id = ?", (book_id,))
            return cursor.rowcount > 0
