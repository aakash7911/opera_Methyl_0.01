from __future__ import annotations

import argparse
from pathlib import Path

from task_app.manager import TrackerManager
from task_app.storage import JsonStorage

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Task aur habit tracker CLI")
    parser.add_argument(
        "--db",
        default="data/tracker_data.json",
        help="JSON data file ka path",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    add_task_p = subparsers.add_parser("add-task", help="Naya task add karein")
    add_task_p.add_argument("title", help="Task ka naam")
    add_task_p.add_argument(
        "--priority",
        default="medium",
        choices=["low", "medium", "high"],
        help="Task priority",
    )

    subparsers.add_parser("list-tasks", help="Saare tasks dikhayein")

    done_task_p = subparsers.add_parser("done-task", help="Task complete mark karein")
    done_task_p.add_argument("task_id", type=int, help="Task ID")

    add_habit_p = subparsers.add_parser("add-habit", help="Nayi habit add karein")
    add_habit_p.add_argument("name", help="Habit ka naam")

    check_habit_p = subparsers.add_parser("check-habit", help="Aaj ki habit check-in karein")
    check_habit_p.add_argument("habit_id", type=int, help="Habit ID")

    subparsers.add_parser("list-habits", help="Saari habits aur streaks dikhayein")
    return parser

def main() -> None:
    parser = build_parser()
    args = parser.parse_args()

    storage = JsonStorage(Path(args.db))
    manager = TrackerManager(storage)

    if args.command == "add-task":
        task = manager.add_task(args.title, args.priority)
        print(f"Task added: #{task['id']} - {task['title']} [{task['priority']}]")
    elif args.command == "list-tasks":
        tasks = manager.list_tasks()
        if not tasks:
            print("Abhi koi task nahi hai.")
            return
        for t in tasks:
            status = "DONE" if t["done"] else "TODO"
            print(f"[{status}] #{t['id']} ({t['priority']}) - {t['title']}")
    elif args.command == "done-task":
        task = manager.complete_task(args.task_id)
        print(f"Completed task #{task['id']}: {task['title']}")
    elif args.command == "add-habit":
        habit = manager.add_habit(args.name)
        print(f"Habit ready: #{habit['id']} - {habit['name']} (streak: {habit['streak']})")
    elif args.command == "check-habit":
        habit = manager.check_habit(args.habit_id)
        print(f"Habit #{habit['id']} ({habit['name']}) streak: {habit['streak']}")
    elif args.command == "list-habits":
        habits = manager.list_habits()
        if not habits:
            print("Abhi koi habit nahi hai.")
            return
        for h in habits:
            print(f"#{h['id']} {h['name']} | streak: {h['streak']} | last: {h['last_checked']}")

if __name__ == "__main__":
    main()
