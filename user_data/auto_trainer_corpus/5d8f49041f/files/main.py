import argparse
from manager import NoteManager
from storage import NoteStorage

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="CLI Note Manager")
    subparsers = parser.add_subparsers(dest="command", required=True)

    add_p = subparsers.add_parser("add", help="Add a new note")
    add_p.add_argument("--title", required=True, help="Note title")
    add_p.add_argument("--content", required=True, help="Note content")

    subparsers.add_parser("list", help="List all notes")

    del_p = subparsers.add_parser("delete", help="Delete a note by ID")
    del_p.add_argument("--id", type=int, required=True, help="Note ID")

    search_p = subparsers.add_parser("search", help="Search notes by keyword")
    search_p.add_argument("--query", required=True, help="Search keyword")

    return parser

def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    manager = NoteManager(NoteStorage("notes.json"))

    if args.command == "add":
        created = manager.add_note(args.title, args.content)
        print(f"குறிப்பு சேர்க்கப்பட்டது (ID: {created['id']}): {created['title']}")
    elif args.command == "list":
        notes = manager.list_notes()
        if not notes:
            print("குறிப்புகள் எதுவும் இல்லை.")
            return
        for n in notes:
            print(f"[{n['id']}] {n['title']} ({n['created_at']}) - {n['content']}")
    elif args.command == "delete":
        if manager.delete_note(args.id):
            print(f"குறிப்பு {args.id} நீக்கப்பட்டது.")
        else:
            print(f"ID {args.id} கொண்ட குறிப்பு கிடைக்கவில்லை.")
    elif args.command == "search":
        matches = manager.search_notes(args.query)
        if not matches:
            print("பொருந்தும் குறிப்புகள் எதுவும் கிடைக்கவில்லை.")
            return
        for n in matches:
            print(f"[{n['id']}] {n['title']} - {n['content']}")

if __name__ == "__main__":
    main()
