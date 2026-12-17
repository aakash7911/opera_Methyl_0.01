from typing import List, Optional
from todo_app.models import Task
from todo_app.storage import TaskStorage

class TaskManager:
    def __init__(self, storage: TaskStorage) -> None:
        self.storage = storage
        self.tasks: List[Task] = self.storage.load_tasks()

    def _next_id(self) -> int:
        if not self.tasks:
            return 1
        return max(task.id for task in self.tasks) + 1

    def add_task(self, title: str) -> Task:
        cleaned = title.strip()
        if not cleaned:
            raise ValueError("কাজের শিরোনাম খালি হতে পারবে না।")
        task = Task(id=self._next_id(), title=cleaned, completed=False)
        self.tasks.append(task)
        self.storage.save_tasks(self.tasks)
        return task

    def list_tasks(self) -> List[Task]:
        return list(self.tasks)

    def complete_task(self, task_id: int) -> Optional[Task]:
        for task in self.tasks:
            if task.id == task_id:
                task.completed = True
                self.storage.save_tasks(self.tasks)
                return task
        return None
