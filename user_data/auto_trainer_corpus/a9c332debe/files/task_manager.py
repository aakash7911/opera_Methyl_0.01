from datetime import datetime
from typing import Any, Dict, List, Optional
from storage import load_tasks, save_tasks

def add_task(title: str) -> Dict[str, Any]:
    tasks = load_tasks()
    next_id = max((item["id"] for item in tasks), default=0) + 1
    new_task = {
        "id": next_id,
        "title": title.strip(),
        "done": False,
        "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }
    tasks.append(new_task)
    save_tasks(tasks)
    return new_task

def list_tasks() -> List[Dict[str, Any]]:
    return load_tasks()

def complete_task(task_id: int) -> Optional[Dict[str, Any]]:
    tasks = load_tasks()
    for item in tasks:
        if item["id"] == task_id:
            item["done"] = True
            save_tasks(tasks)
            return item
    return None
