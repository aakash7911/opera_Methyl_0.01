from typing import Any, Dict, List, Optional
from app.db import get_connection

def create_task(db_path: str, title: str) -> Dict[str, Any]:
    clean_title = title.strip()
    if not clean_title:
        raise ValueError("El título de la tarea no puede estar vacío.")
    with get_connection(db_path) as conn:
        cursor = conn.execute(
            "INSERT INTO tasks (title, completed) VALUES (?, 0)",
            (clean_title,),
        )
        row = conn.execute(
            "SELECT id, title, completed, created_at FROM tasks WHERE id = ?",
            (cursor.lastrowid,),
        ).fetchone()
    return _row_to_dict(row)

def list_tasks(db_path: str) -> List[Dict[str, Any]]:
    with get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT id, title, completed, created_at FROM tasks ORDER BY id DESC"
        ).fetchall()
    return [_row_to_dict(r) for r in rows]

def toggle_task(db_path: str, task_id: int) -> Optional[Dict[str, Any]]:
    with get_connection(db_path) as conn:
        existing = conn.execute(
            "SELECT id, completed FROM tasks WHERE id = ?",
            (task_id,),
        ).fetchone()
        if existing is None:
            return None
        new_state = 0 if existing["completed"] else 1
        conn.execute(
            "UPDATE tasks SET completed = ? WHERE id = ?",
            (new_state, task_id),
        )
        row = conn.execute(
            "SELECT id, title, completed, created_at FROM tasks WHERE id = ?",
            (task_id,),
        ).fetchone()
    return _row_to_dict(row)

def delete_task(db_path: str, task_id: int) -> bool:
    with get_connection(db_path) as conn:
        cursor = conn.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
        return cursor.rowcount > 0

def _row_to_dict(row: sqlite3.Row) -> Dict[str, Any]:
    return {
        "id": row["id"],
        "title": row["title"],
        "completed": bool(row["completed"]),
        "created_at": row["created_at"],
    }
