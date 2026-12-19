import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import List, Optional

@dataclass
class TaskItem:
    task_id: int
    title: str
    completed: bool = False
    sessions_completed: int = 0

class TaskStorage:
    def __init__(self, file_path: str = "tasks_data.json") -> None:
        self.path = Path(file_path)

    def load_tasks(self) -> List[TaskItem]:
        if not self.path.exists():
            return []
        raw_text = self.path.read_text(encoding="utf-8").strip()
        if not raw_text:
            return []
        data = json.loads(raw_text)
        return [
            TaskItem(
                task_id=int(item["task_id"]),
                title=str(item["title"]),
                completed=bool(item.get("completed", False)),
                sessions_completed=int(item.get("sessions_completed", 0)),
            )
            for item in data
        ]

    def save_tasks(self, tasks: List[TaskItem]) -> None:
        payload = [asdict(task) for task in tasks]
        self.path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    def add_task(self, title: str) -> TaskItem:
        tasks = self.load_tasks()
        next_id = max((t.task_id for t in tasks), default=0) + 1
        new_task = TaskItem(task_id=next_id, title=title.strip())
        tasks.append(new_task)
        self.save_tasks(tasks)
        return new_task

    def get_task(self, task_id: int) -> Optional[TaskItem]:
        for task in self.load_tasks():
            if task.task_id == task_id:
                return task
        return None

    def mark_done(self, task_id: int) -> bool:
        tasks = self.load_tasks()
        updated = False
        for task in tasks:
            if task.task_id == task_id:
                task.completed = True
                updated = True
        if updated:
            self.save_tasks(tasks)
        return updated

    def increment_session(self, task_id: int) -> bool:
        tasks = self.load_tasks()
        updated = False
        for task in tasks:
            if task.task_id == task_id:
                task.sessions_completed += 1
                updated = True
        if updated:
            self.save_tasks(tasks)
        return updated

    def delete_task(self, task_id: int) -> bool:
        tasks = self.load_tasks()
        filtered = [task for task in tasks if task.task_id != task_id]
        if len(filtered) == len(tasks):
            return False
        self.save_tasks(filtered)
        return True
