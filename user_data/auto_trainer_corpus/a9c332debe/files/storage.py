import json
from pathlib import Path
from typing import Any, Dict, List

DATA_FILE = Path("tasks_data.json")

def load_tasks() -> List[Dict[str, Any]]:
    if not DATA_FILE.exists():
        return []
    with DATA_FILE.open("r", encoding="utf-8") as file:
        return json.load(file)

def save_tasks(tasks: List[Dict[str, Any]]) -> None:
    with DATA_FILE.open("w", encoding="utf-8") as file:
        json.dump(tasks, file, ensure_ascii=False, indent=2)
