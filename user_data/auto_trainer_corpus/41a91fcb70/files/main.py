import argparse
from todo_app.manager import TaskManager
from todo_app.storage import TaskStorage

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="সহজ Python CLI টু-ডু ম্যানেজার")
    parser.add_argument(
        "--db",
        default="tasks.json",
        help="ডেটা সংরক্ষণের JSON ফাইলের পথ (ডিফল্ট: tasks.json)",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    add_parser = subparsers.add_parser("add", help="নতুন কাজ যোগ করুন")
    add_parser.add_argument("title", help="কাজের বিবরণ")

    subparsers.add_parser("list", help="সব কাজ দেখুন")

    done_parser = subparsers.add_parser("done", help="কাজ সম্পন্ন হিসেবে চিহ্নিত করুন")
    done_parser.add_argument("id", type=int, help="কাজের আইডি")

    return parser

def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    manager = TaskManager(TaskStorage(args.db))

    if args.command == "add":
        try:
            task = manager.add_task(args.title)
            print(f"যোগ করা হয়েছে: [{task.id}] {task.title}")
        except ValueError as exc:
            print(f"ত্রুটি: {exc}")
    elif args.command == "list":
        tasks = manager.list_tasks()
        if not tasks:
            print("কোনো কাজ পাওয়া যায়নি।")
            return
        for task in tasks:
            status = "সম্পন্ন" "✓" if task.completed else "বাকি"
            print(f"{task.id}. [{status}] {task.title}")
    elif args.command == "done":
        task = manager.complete_task(args.id)
        if task is None:
            print(f"{args.id} আইডির কোনো কাজ পাওয়া যায়নি।")
        else:
            print(f"সম্পন্ন হিসেবে চিহ্নিত হয়েছে: [{task.id}] {task.title}")

if __name__ == "__main__":
    main()
