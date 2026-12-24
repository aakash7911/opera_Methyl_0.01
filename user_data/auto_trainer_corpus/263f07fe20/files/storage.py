import json
from pathlib import Path
from typing import Any, Dict, List

DATA_FILE = Path("expenses.json")

def load_expenses(file_path: Path = DATA_FILE) -> List[Dict[str, Any]]:
    if not file_path.exists():
        return []
    with file_path.open("r", encoding="utf-8") as f:
        data = json.load(f)
    return data if isinstance(data, list) else []

def save_expenses(expenses: List[Dict[str, Any]], file_path: Path = DATA_FILE) -> None:
    with file_path.open("w", encoding="utf-8") as f:
        json.dump(expenses, f, indent=2, ensure_ascii=False)
