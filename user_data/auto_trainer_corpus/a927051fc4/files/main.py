import argparse
import sys
from database import BookVaultDatabase
from tracker import ReadingTrackerService

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="ব্যক্তিগত বইয়ের সংগ্রহ, পড়ার অগ্রগতি এবং নোট ব্যবস্থাপনা (SQLite)"
    )
    parser.add_argument(
        "--db",
        default="books_vault.db",
        help="SQLite ডাটাবেস ফাইলের পাথ (ডিফল্ট: books_vault.db)",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    add_cmd = subparsers.add_parser("add", help="নতুন বই যোগ করুন")
    add_cmd.add_argument("--title", required=True, help="বইয়ের নাম")
    add_cmd.add_argument("--author", required=True, help="লেখকের নাম")
    add_cmd.add_argument("--pages", type=int, required=True, help="মোট পৃষ্ঠা সংখ্যা")

    prog_cmd = subparsers.add_parser("progress", help="পড়ার পৃষ্ঠা আপডেট করুন")
    prog_cmd.add_argument("--book-id", type=int, required=True, help="বইয়ের আইডি")
    prog_cmd.add_argument("--page", type=int, required=True, help="বর্তমান পৃষ্ঠা নম্বর")

    note_cmd = subparsers.add_parser("note", help="কোনো পৃষ্ঠার জন্য নোট সংরক্ষণ করুন")
    note_cmd.add_argument("--book-id", type=int, required=True, help="বইয়ের আইডি")
    note_cmd.add_argument("--page", type=int, required=True, help="পৃষ্ঠা নম্বর")
    note_cmd.add_argument("--text", required=True, help="নোটের লেখা")

    list_cmd = subparsers.add_parser("list", help="বইয়ের তালিকা দেখুন")
    list_cmd.add_argument(
        "--status",
        choices=["unread", "reading", "completed"],
        default=None,
        help="অবস্থা অনুযায়ী ফিল্টার করুন",
    )

    notes_cmd = subparsers.add_parser("notes", help="নির্দিষ্ট বইয়ের সব নোট দেখুন")
    notes_cmd.add_argument("--book-id", type=int, required=True, help="বইয়ের আইডি")

    del_cmd = subparsers.add_parser("delete", help="বই এবং সংশ্লিষ্ট নোট মুছে ফেলুন")
    del_cmd.add_argument("--book-id", type=int, required=True, help="বইয়ের আইডি")

    return parser

def run_cli(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    db = BookVaultDatabase(db_path=args.db)
    service = ReadingTrackerService(db=db)

    try:
        if args.command == "add":
            book_id = service.add_new_book(args.title, args.author, args.pages)
            print(f"নতুন বই যোগ হয়েছে। বই আইডি: {book_id}")
        elif args.command == "progress":
            updated = service.log_progress(args.book_id, args.page)
            print(
                f"[{updated['id']}] {updated['title']} -> "
                f"{updated['current_page']}/{updated['total_pages']} পৃষ্ঠা "
                f"({updated['completion_pct']}%), অবস্থা: {updated['status']}"
            )
        elif args.command == "note":
            note_id = service.save_note(args.book_id, args.page, args.text)
            print(f"নোট সংরক্ষিত হয়েছে। নোট আইডি: {note_id}")
        elif args.command == "list":
            books = service.get_library_overview(status=args.status)
            if not books:
                print("কোনো বই পাওয়া যায়নি।")
            for b in books:
                print(
                    f"[{b['id']}] {b['title']} — {b['author']} | "
                    f"{b['current_page']}/{b['total_pages']} পৃষ্ঠা ({b['completion_pct']}%) | "
                    f"অবস্থা: {b['status']}"
                )
        elif args.command == "notes":
            notes = service.view_book_notes(args.book_id)
            if not notes:
                print("এই বইয়ের জন্য কোনো নোট নেই।")
            for n in notes:
                print(f"[পৃষ্ঠা {n['page_number']}] ({n['created_at']}) {n['note_text']}")
        elif args.command == "delete":
            service.remove_book(args.book_id)
            print(f"বই আইডি {args.book_id} সফলভাবে মুছে ফেলা হয়েছে।")
        return 0
    except (ValueError, LookupError) as exc:
        print(f"ত্রুটি: {exc}", file=sys.stderr)
        return 1

if __name__ == "__main__":
    raise SystemExit(run_cli())
