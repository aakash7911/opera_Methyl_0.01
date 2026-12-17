import json
from pathlib import Path
from typing import List
from todo_app.models import Task

class TaskStorage:
    def __init__(self, file_path: str = "tasks.json") -> None:
        self.path = Path(file_path)

    def load_tasks(self) -> List[Task]:
        if not self.path.exists():
            return []
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(raw, list):
                return []
            return [Task.from_dict(item) for item in raw]
        except (json.JSONDecodeError, KeyError, TypeError, ValueError):
            return []

    def save_tasks(self, tasks: List[Task]) -> None:
        payload = [task.to_dict() for task in tasks]
        self.path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
