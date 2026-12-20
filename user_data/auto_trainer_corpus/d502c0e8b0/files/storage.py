import json
from pathlib import Path

def save_tasks(tasks: list, next_id: int, file_path: str = "tasks_data.json") -> None:
    payload = {
        "next_id": next_id,
        "tasks": tasks,
    }
    Path(file_path).write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

def load_tasks(file_path: str = "tasks_data.json") -> tuple:
    path = Path(file_path)
    if not path.exists():
        return [], 1
    data = json.loads(path.read_text(encoding="utf-8"))
    return data.get("tasks", []), data.get("next_id", 1)
