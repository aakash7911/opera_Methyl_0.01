import json
from pathlib import Path
from typing import Any, Dict

DEFAULT_DATA: Dict[str, Any] = {
    "tasks": [],
    "habits": {},
}

def load_data(file_path: Path) -> Dict[str, Any]:
    if not file_path.exists():
        save_data(file_path, DEFAULT_DATA)
        return {"tasks": [], "habits": {}}
    with file_path.open("r", encoding="utf-8") as f:
        data = json.load(f)
    data.setdefault("tasks", [])
    data.setdefault("habits", {})
    return data

def save_data(file_path: Path, data: Dict[str, Any]) -> None:
    file_path.parent.mkdir(parents=True, exist_ok=True)
    with file_path.open("w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
