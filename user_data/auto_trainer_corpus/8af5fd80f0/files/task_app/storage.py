from __future__ import annotations

import json
from pathlib import Path
from typing import Any

class JsonStorage:
    def __init__(self, file_path: Path) -> None:
        self.file_path = file_path
        self.file_path.parent.mkdir(parents=True, exist_ok=True)
        if not self.file_path.exists():
            self.save({"tasks": [], "habits": []})

    def load(self) -> dict[str, list[dict[str, Any]]]:
        raw = self.file_path.read_text(encoding="utf-8")
        data = json.loads(raw)
        return {
            "tasks": list(data.get("tasks", [])),
            "habits": list(data.get("habits", [])),
        }

    def save(self, data: dict[str, list[dict[str, Any]]]) -> None:
        self.file_path.write_text(
            json.dumps(data, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
