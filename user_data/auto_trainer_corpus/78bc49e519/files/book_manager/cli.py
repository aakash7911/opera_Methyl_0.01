import argparse
from pathlib import Path
from typing import List
from book_manager.models import VALID_STATUSES
from book_manager.service import ReadingService
from book_manager.storage import BookStorage

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="books",
        description="Command-line book collection and reading status manager",
    )
    parser.add_argument(
        "--db",
        default="data/books.json",
        help="Path to JSON storage file (default: data/books.json)",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    add_cmd = subparsers.add_parser("add", help="Add a new book")
    add_cmd.add_argument("title", help="Book title")
    add_cmd.add_argument("author", help="Author name")

    list_cmd = subparsers.add_parser("list", help="List books")
    list_cmd.add_argument(
        "--status",
        choices=VALID_STATUSES,
        default=None,
        help="Filter by reading status",
    )

    update_cmd = subparsers.add_parser("update", help="Update book status or rating")
    update_cmd.add_argument("book_id", type=int, help="Book ID")
    update_cmd.add_argument("status", choices=VALID_STATUSES, help="New status")
    update_cmd.add_argument("--rating", type=int, default=None, help="Rating (1-5)")

    delete_cmd = subparsers.add_parser("delete", help="Delete a book by ID")
    delete_cmd.add_argument("book_id", type=int, help="Book ID")

    return parser

def main(argv: List[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    storage = BookStorage(Path(args.db))
    service = ReadingService(storage)

    try:
        if args.command == "add":
            book = service.add_book(args.title, args.author)
            print(f"Added [{book.book_id}] {book.title} by {book.author} ({book.status})")
        elif args.command == "list":
            books = service.list_books(args.status)
            if not books:
                print("No books found.")
                return 0
            for b in books:
                rating_str = f" | Rating: {b.rating}/5" if b.rating is not None else ""
                print(f"[{b.book_id}] {b.title} - {b.author} [{b.status}]{rating_str}")
        elif args.command == "update":
            book = service.update_status(args.book_id, args.status, args.rating)
            rating_str = f" | Rating: {book.rating}/5" if book.rating is not None else ""
            print(f"Updated [{book.book_id}] {book.title} -> {book.status}{rating_str}")
        elif args.command == "delete":
            removed = service.delete_book(args.book_id)
            if removed:
                print(f"Deleted book {args.book_id}")
            else:
                print(f"Book {args.book_id} not found")
                return 1
    except (ValueError, LookupError) as exc:
        print(f"Error: {exc}")
        return 1

    return 0
