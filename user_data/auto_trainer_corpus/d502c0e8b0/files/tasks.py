from datetime import datetime

class TaskManager:
    def __init__(self):
        self.tasks = []
        self.next_id = 1

    def add_task(self, title: str, priority: str = "medium") -> dict:
        task = {
            "id": self.next_id,
            "title": title.strip(),
            "priority": priority.lower(),
            "completed": False,
            "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }
        self.tasks.append(task)
        self.next_id += 1
        return task

    def complete_task(self, task_id: int) -> bool:
        for task in self.tasks:
            if task["id"] == task_id:
                task["completed"] = True
                return True
        return False

    def delete_task(self, task_id: int) -> bool:
        for index, task in enumerate(self.tasks):
            if task["id"] == task_id:
                del self.tasks[index]
                return True
        return False

    def list_tasks(self, show_completed: bool = True) -> list:
        if show_completed:
            return list(self.tasks)
        return [task for task in self.tasks if not task["completed"]]
