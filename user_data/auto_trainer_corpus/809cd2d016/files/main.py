import argparse
from typing import List

from storage import TaskItem, TaskStorage
from timer import PomodoroTimer

def print_tasks(tasks: List[TaskItem]) -> None:
    if not tasks:
        print("登録されているタスクはありません。")
        return
    for task in tasks:
        status = "完了" if task.completed else "未完了"
        print(f"[{task.task_id}] ({status}) {task.title} - 完了セッション: {task.sessions_completed}")

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="タスク管理とポモドーロタイマーCLI")
    subparsers = parser.add_subparsers(dest="command", required=True)

    add_parser = subparsers.add_parser("add", help="新しいタスクを追加")
    add_parser.add_argument("title", help="タスク名")

    subparsers.add_parser("list", help="タスク一覧を表示")

    done_parser = subparsers.add_parser("done", help="タスクを完了にする")
    done_parser.add_argument("task_id", type=int, help="タスクID")

    del_parser = subparsers.add_parser("delete", help="タスクを削除する")
    del_parser.add_argument("task_id", type=int, help="タスクID")

    focus_parser = subparsers.add_parser("focus", help="指定タスクでタイマーを開始")
    focus_parser.add_argument("task_id", type=int, help="タスクID")
    focus_parser.add_argument("--work", type=float, default=25.0, help="作業時間（分）デフォルト25分")
    focus_parser.add_argument("--break-time", type=float, default=5.0, help="休憩時間（分）デフォルト5分")
    focus_parser.add_argument("--no-break", action="store_true", help="作業後に休憩タイマーをスキップ")

    return parser

def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    storage = TaskStorage("tasks_data.json")

    if args.command == "add":
        created = storage.add_task(args.title)
        print(f"追加しました: [{created.task_id}] {created.title}")
    elif args.command == "list":
        print_tasks(storage.load_tasks())
    elif args.command == "done":
        if storage.mark_done(args.task_id):
            print(f"タスク {args.task_id} を完了にしました。")
        else:
            print(f"タスク {args.task_id} が見つかりませんでした。")
    elif args.command == "delete":
        if storage.delete_task(args.task_id):
            print(f"タスク {args.task_id} を削除しました。")
        else:
            print(f"タスク {args.task_id} が見つかりませんでした。")
    elif args.command == "focus":
        task = storage.get_task(args.task_id)
        if not task:
            print(f"タスク {args.task_id} が見つかりませんでした。")
            return
        timer = PomodoroTimer(work_minutes=args.work, break_minutes=args.break_time)
        timer.start_work_session(task.title)
        storage.increment_session(task.task_id)
        if not args.no_break:
            timer.start_break_session()

if __name__ == "__main__":
    main()
