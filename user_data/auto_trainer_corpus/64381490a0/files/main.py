import argparse
from storage import BookmarkStore

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="CLI Bookmark and Notes Manager"
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    add_p = subparsers.add_parser("add", help="नवीन बुकमार्क किंवा नोट जोडा")
    add_p.add_argument("--title", required=True, help="शीर्षक")
    add_p.add_argument("--content", required=True, help="लिंक किंवा नोट मजकूर")
    add_p.add_argument("--tags", default="", help="स्वल्पविरामाने वेगळे केलेले टॅग")

    subparsers.add_parser("list", help="सर्व नोंदी दाखवा")

    find_p = subparsers.add_parser("find", help="टॅगनुसार नोंदी शोधा")
    find_p.add_argument("--tag", required=True, help="शोधायचा टॅग")

    del_p = subparsers.add_parser("delete", help="ID नुसार नोंद हटवा")
    del_p.add_argument("--id", type=int, required=True, help="नोंदीचा ID")

    return parser

def print_items(items: list[dict]) -> None:
    if not items:
        print("कोणत्याही नोंदी आढळल्या नाहीत.")
        return
    for item in items:
        tags_str = ", ".join(item["tags"]) if item["tags"] else "कोणतेही टॅग नाहीत"
        print(f"[{item['id']}] {item['title']}")
        print(f"    मजकूर: {item['content']}")
        print(f"    टॅग: {tags_str}")

def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    store = BookmarkStore()

    if args.command == "add":
        tags = args.tags.split(",") if args.tags else []
        created = store.add_item(args.title, args.content, tags)
        print(f"नोंद जतन झाली: #{created['id']} - {created['title']}")
    elif args.command == "list":
        print_items(store.list_items())
    elif args.command == "find":
        print_items(store.search_by_tag(args.tag))
    elif args.command == "delete":
        if store.delete_item(args.id):
            print(f"नोंद #{args.id} हटवली.")
        else:
            print(f"ID #{args.id} साठी नोंद सापडली नाही.")

if __name__ == "__main__":
    main()
