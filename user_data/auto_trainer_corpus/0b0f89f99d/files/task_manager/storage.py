import json
from pathlib import Path
from typing import List

from .models import Task

class TaskStorage:
    def __init__(self, file_path: Path) -> None:
        self.file_path = file_path

    def load_tasks(self) -> List[Task]:
        if not self.file_path.exists():
            return []
        raw_text = self.file_path.read_text(encoding="utf-8").strip()
        if not raw_text:
            return []
        data = json.loads(raw_text)
        if not isinstance(data, list):
            raise ValueError("Invalid tasks storage format: expected a JSON list.")
        return [Task.from_dict(item) for item in data]

    def save_tasks(self, tasks: List[Task]) -> None:
        self.file_path.parent.mkdir(parents=True, exist_ok=True)
        payload = [task.to_dict() for task in tasks]
        temp_path = self.file_path.with_suffix(".tmp")
        temp_path.write_text(
            json.dumps(payload, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        temp_path.replace(self.file_path)

    def next_id(self, tasks: List[Task]) -> int:
        if not tasks:
            return 1
        return max(task.task_id for task in tasks) + 1
