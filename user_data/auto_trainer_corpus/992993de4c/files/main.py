import argparse
from manager import add_note, list_notes, search_notes

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="कमांड-लाइन नोट्स मैनेजर")
    subparsers = parser.add_subparsers(dest="command", required=True)

    add_p = subparsers.add_parser("add", help="नया नोट जोड़ें")
    add_p.add_argument("title", help="नोट का शीर्षक")
    add_p.add_argument("body", help="नोट का विवरण")

    subparsers.add_parser("list", help="सभी नोट्स देखें")

    search_p = subparsers.add_parser("search", help="नोट्स खोजें")
    search_p.add_argument("query", help="खोज शब्द")

    return parser

def main() -> None:
    parser = build_parser()
    args = parser.parse_args()

    if args.command == "add":
        note = add_note(args.title, args.body)
        print(f"नोट सहेजा गया (#{note['id']}): {note['title']}")
    elif args.command == "list":
        notes = list_notes()
        if not notes:
            print("कोई नोट नहीं मिला।")
            return
        for n in notes:
            print(f"[{n['id']}] {n['title']} ({n['created_at']}) - {n['body']}")
    elif args.command == "search":
        matches = search_notes(args.query)
        if not matches:
            print("मिलता-जुलता कोई नोट नहीं मिला।")
            return
        for n in matches:
            print(f"[{n['id']}] {n['title']} - {n['body']}")

if __name__ == "__main__":
    main()
