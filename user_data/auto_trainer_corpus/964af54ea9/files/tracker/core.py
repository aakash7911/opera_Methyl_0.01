from datetime import date, timedelta
from typing import Any, Dict, List

def add_task(data: Dict[str, Any], title: str) -> Dict[str, Any]:
    next_id = max([t["id"] for t in data["tasks"]], default=0) + 1
    task = {
        "id": next_id,
        "title": title.strip(),
        "done": False,
        "created_on": date.today().isoformat(),
    }
    data["tasks"].append(task)
    return task

def complete_task(data: Dict[str, Any], task_id: int) -> bool:
    for task in data["tasks"]:
        if task["id"] == task_id:
            task["done"] = True
            return True
    return False

def list_tasks(data: Dict[str, Any], only_pending: bool = False) -> List[Dict[str, Any]]:
    if only_pending:
        return [t for t in data["tasks"] if not t["done"]]
    return list(data["tasks"])

def _calculate_streak(dates_iso: List[str]) -> int:
    if not dates_iso:
        return 0
    unique_days = sorted({date.fromisoformat(d) for d in dates_iso}, reverse=True)
    today = date.today()
    if unique_days[0] != today and unique_days[0] != today - timedelta(days=1):
        return 0
    streak = 1
    for i in range(1, len(unique_days)):
        if unique_days[i - 1] - unique_days[i] == timedelta(days=1):
            streak += 1
        else:
            break
    return streak

def log_habit(data: Dict[str, Any], habit_name: str) -> int:
    key = habit_name.strip().lower()
    today_str = date.today().isoformat()
    habit = data["habits"].setdefault(key, {"name": habit_name.strip(), "logs": []})
    if today_str not in habit["logs"]:
        habit["logs"].append(today_str)
    return _calculate_streak(habit["logs"])

def habit_summary(data: Dict[str, Any]) -> List[Dict[str, Any]]:
    summary = []
    for habit in data["habits"].values():
        summary.append({
            "name": habit["name"],
            "total_days": len(set(habit["logs"])),
            "streak": _calculate_streak(habit["logs"]),
        })
    return summary
