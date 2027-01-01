import argparse
from pathlib import Path
import sys
from typing import Sequence

from .models import Task
from .storage import TaskStorage
from .validators import ValidationError, validate_task_id, validate_title

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="task_cli",
        description="Simple multi-file Python CLI task manager.",
    )
    parser.add_argument(
        "--db",
        default="tasks.json",
        help="Path to JSON storage file (default: tasks.json)",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    add_parser = subparsers.add_parser("add", help="Add a new task")
    add_parser.add_argument("title", help="Task description")

    subparsers.add_parser("list", help="List all tasks")

    done_parser = subparsers.add_parser("done", help="Mark a task as completed")
    done_parser.add_argument("task_id", help="Numeric task ID")

    delete_parser = subparsers.add_parser("delete", help="Delete a task")
    delete_parser.add_argument("task_id", help="Numeric task ID")

    return parser

def cmd_add(storage: TaskStorage, raw_title: str) -> int:
    title = validate_title(raw_title)
    tasks = storage.load_tasks()
    task = Task(task_id=storage.next_id(tasks), title=title, done=False)
    tasks.append(task)
    storage.save_tasks(tasks)
    print(f"Added task #{task.task_id}: {task.title}")
    return 0

def cmd_list(storage: TaskStorage) -> int:
    tasks = storage.load_tasks()
    if not tasks:
        print("No tasks found.")
        return 0
    for task in tasks:
        status = "DONE" if task.done else "TODO"
        print(f"[{status}] #{task.task_id} - {task.title}")
    return 0

def cmd_done(storage: TaskStorage, raw_id: str) -> int:
    task_id = validate_task_id(raw_id)
    tasks = storage.load_tasks()
    for task in tasks:
        if task.task_id == task_id:
            task.done = True
            storage.save_tasks(tasks)
            print(f"Completed task #{task.task_id}: {task.title}")
            return 0
    print(f"Task #{task_id} not found.", file=sys.stderr)
    return 1

def cmd_delete(storage: TaskStorage, raw_id: str) -> int:
    task_id = validate_task_id(raw_id)
    tasks = storage.load_tasks()
    remaining = [task for task in tasks if task.task_id != task_id]
    if len(remaining) == len(tasks):
        print(f"Task #{task_id} not found.", file=sys.stderr)
        return 1
    storage.save_tasks(remaining)
    print(f"Deleted task #{task_id}.")
    return 0

def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    storage = TaskStorage(Path(args.db))

    try:
        if args.command == "add":
            return cmd_add(storage, args.title)
        if args.command == "list":
            return cmd_list(storage)
        if args.command == "done":
            return cmd_done(storage, args.task_id)
        if args.command == "delete":
            return cmd_delete(storage, args.task_id)
    except ValidationError as exc:
        print(f"Validation error: {exc}", file=sys.stderr)
        return 2
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        print(f"Storage error: {exc}", file=sys.stderr)
        return 3

    return 1

if __name__ == "__main__":
    raise SystemExit(main())
