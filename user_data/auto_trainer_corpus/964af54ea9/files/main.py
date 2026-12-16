import argparse
from pathlib import Path
from tracker.core import add_task, complete_task, habit_summary, list_tasks, log_habit
from tracker.storage import load_data, save_data

DATA_FILE = Path(__file__).resolve().parent / "data" / "tracker_data.json"

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Daily Task & Habit CLI Tracker")
    sub = parser.add_subparsers(dest="command", required=True)

    p_add = sub.add_parser("add-task", help="Add a new task")
    p_add.add_argument("title", help="Task title")

    p_done = sub.add_parser("done", help="Mark a task as completed")
    p_done.add_argument("task_id", type=int, help="Task ID")

    p_tasks = sub.add_parser("tasks", help="List tasks")
    p_tasks.add_argument("--pending", action="store_true", help="Show only pending tasks")

    p_habit = sub.add_parser("habit", help="Log today's habit completion")
    p_habit.add_argument("name", help="Habit name")

    sub.add_parser("habits", help="Show habit streaks and totals")
    return parser

def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    data = load_data(DATA_FILE)

    if args.command == "add-task":
        task = add_task(data, args.title)
        save_data(DATA_FILE, data)
        print(f"Task added [{task['id']}]: {task['title']}")

    elif args.command == "done":
        if complete_task(data, args.task_id):
            save_data(DATA_FILE, data)
            print(f"Task {args.task_id} marked done.")
        else:
            print(f"Task {args.task_id} not found.")

    elif args.command == "tasks":
        items = list_tasks(data, only_pending=args.pending)
        if not items:
            print("No tasks found.")
            return
        for t in items:
            status = "DONE" if t["done"] else "PENDING"
            print(f"[{t['id']}] ({status}) {t['title']}")

    elif args.command == "habit":
        streak = log_habit(data, args.name)
        save_data(DATA_FILE, data)
        print(f"Logged '{args.name}' for today. Current streak: {streak} day(s).")

    elif args.command == "habits":
        rows = habit_summary(data)
        if not rows:
            print("No habits logged yet.")
            return
        for r in rows:
            print(f"- {r['name']}: {r['streak']} day streak ({r['total_days']} total days)")

if __name__ == "__main__":
    main()
