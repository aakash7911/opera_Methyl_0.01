import sqlite3
from typing import List, Tuple, Optional

class TaskStorage:
    def __init__(self, db_path: str = "tasks.db") -> None:
        self.db_path = db_path
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS tasks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    priority TEXT NOT NULL DEFAULT 'medium',
                    completed INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
            conn.commit()

    def add_task(self, title: str, priority: str = "medium") -> int:
        with self._connect() as conn:
            cursor = conn.execute(
                "INSERT INTO tasks (title, priority, completed) VALUES (?, ?, 0)",
                (title.strip(), priority.lower()),
            )
            conn.commit()
            return int(cursor.lastrowid)

    def list_tasks(self, only_pending: bool = False) -> List[Tuple[int, str, str, bool, str]]:
        query = "SELECT id, title, priority, completed, created_at FROM tasks"
        params: Tuple = ()
        if only_pending:
            query += " WHERE completed = 0"
        query += " ORDER BY id ASC"

        with self._connect() as conn:
            rows = conn.execute(query, params).fetchall()
            return [
                (
                    int(r["id"]),
                    str(r["title"]),
                    str(r["priority"]),
                    bool(r["completed"]),
                    str(r["created_at"]),
                )
                for r in rows
            ]

    def complete_task(self, task_id: int) -> bool:
        with self._connect() as conn:
            cursor = conn.execute(
                "UPDATE tasks SET completed = 1 WHERE id = ?",
                (task_id,),
            )
            conn.commit()
            return cursor.rowcount > 0

    def delete_task(self, task_id: int) -> bool:
        with self._connect() as conn:
            cursor = conn.execute(
                "DELETE FROM tasks WHERE id = ?",
                (task_id,),
            )
            conn.commit()
            return cursor.rowcount > 0

    def get_task(self, task_id: int) -> Optional[Tuple[int, str, str, bool, str]]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT id, title, priority, completed, created_at FROM tasks WHERE id = ?",
                (task_id,),
            ).fetchone()
            if not row:
                return None
            return (
                int(row["id"]),
                str(row["title"]),
                str(row["priority"]),
                bool(row["completed"]),
                str(row["created_at"]),
            )
