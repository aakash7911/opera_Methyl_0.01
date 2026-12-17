import argparse
import sys
from storage import TaskStorage

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="CLI Task Manager")
    parser.add_argument("--db", default="tasks.db", help="Path to SQLite database file")
    subparsers = parser.add_subparsers(dest="command", required=True)

    add_parser = subparsers.add_parser("add", help="Add a new task")
    add_parser.add_argument("title", help="Task description")
    add_parser.add_argument(
        "--priority",
        choices=["low", "medium", "high"],
        default="medium",
        help="Task priority",
    )

    list_parser = subparsers.add_parser("list", help="List tasks")
    list_parser.add_argument(
        "--pending",
        action="store_true",
        help="Show only incomplete tasks",
    )

    done_parser = subparsers.add_parser("done", help="Mark a task as completed")
    done_parser.add_argument("task_id", type=int, help="Task ID")

    delete_parser = subparsers.add_parser("delete", help="Delete a task")
    delete_parser.add_argument("task_id", type=int, help="Task ID")

    return parser

def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    store = TaskStorage(db_path=args.db)

    if args.command == "add":
        if not args.title.strip():
            print("Error: Task title cannot be empty.", file=sys.stderr)
            return 1
        task_id = store.add_task(args.title, args.priority)
        print(f"Added task #{task_id}: {args.title.strip()} [{args.priority}]")
        return 0

    if args.command == "list":
        tasks = store.list_tasks(only_pending=args.pending)
        if not tasks:
            print("No tasks found.")
            return 0
        for task_id, title, priority, completed, created_at in tasks:
            status = "DONE" if completed else "TODO"
            print(f"[{status}] #{task_id} ({priority}) - {title} (created: {created_at})")
        return 0

    if args.command == "done":
        if store.complete_task(args.task_id):
            print(f"Marked task #{args.task_id} as completed.")
            return 0
        print(f"Task #{args.task_id} not found.", file=sys.stderr)
        return 1

    if args.command == "delete":
        if store.delete_task(args.task_id):
            print(f"Deleted task #{args.task_id}.")
            return 0
        print(f"Task #{args.task_id} not found.", file=sys.stderr)
        return 1

    return 1

if __name__ == "__main__":
    raise SystemExit(main())
