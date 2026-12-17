from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from task_app.storage import JsonStorage

class TrackerManager:
    def __init__(self, storage: JsonStorage) -> None:
        self.storage = storage

    def _now_iso(self) -> str:
        return datetime.now(timezone.utc).isoformat()

    def add_task(self, title: str, priority: str = "medium") -> dict[str, Any]:
        clean_priority = priority.lower()
        if clean_priority not in {"low", "medium", "high"}:
            raise ValueError("Priority low, medium, ya high honi chahiye.")

        data = self.storage.load()
        next_id = max([int(item["id"]) for item in data["tasks"]], default=0) + 1
        task = {
            "id": next_id,
            "title": title.strip(),
            "priority": clean_priority,
            "done": False,
            "created_at": self._now_iso(),
        }
        data["tasks"].append(task)
        self.storage.save(data)
        return task

    def complete_task(self, task_id: int) -> dict[str, Any]:
        data = self.storage.load()
        for task in data["tasks"]:
            if int(task["id"]) == task_id:
                task["done"] = True
                self.storage.save(data)
                return task
        raise KeyError(f"Task ID {task_id} nahi mila.")

    def list_tasks(self) -> list[dict[str, Any]]:
        return self.storage.load()["tasks"]

    def add_habit(self, name: str) -> dict[str, Any]:
        data = self.storage.load()
        clean_name = name.strip()
        for habit in data["habits"]:
            if habit["name"].lower() == clean_name.lower():
                return habit

        next_id = max([int(item["id"]) for item in data["habits"]], default=0) + 1
        habit = {
            "id": next_id,
            "name": clean_name,
            "streak": 0,
            "last_checked": None,
        }
        data["habits"].append(habit)
        self.storage.save(data)
        return habit

    def check_habit(self, habit_id: int) -> dict[str, Any]:
        data = self.storage.load()
        for habit in data["habits"]:
            if int(habit["id"]) == habit_id:
                today = datetime.now(timezone.utc).date().isoformat()
                if habit.get("last_checked") != today:
                    habit["streak"] = int(habit.get("streak", 0)) + 1
                    habit["last_checked"] = today
                    self.storage.save(data)
                return habit
        raise KeyError(f"Habit ID {habit_id} nahi mila.")

    def list_habits(self) -> list[dict[str, Any]]:
        return self.storage.load()["habits"]
