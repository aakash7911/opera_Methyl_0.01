from typing import List, Optional
from app.database import get_db_connection
from app.models import TaskCreate, TaskStatus, TaskUpdate

def _row_to_dict(row) -> dict:
    return {
        "id": row["id"],
        "title": row["title"],
        "description": row["description"],
        "status": row["status"],
        "due_date": row["due_date"],
        "created_at": row["created_at"],
    }

def create_task(task: TaskCreate) -> dict:
    with get_db_connection() as conn:
        cursor = conn.execute(
            """
            INSERT INTO tasks (title, description, status, due_date)
            VALUES (?, ?, ?, ?)
            """,
            (
                task.title,
                task.description,
                task.status.value,
                task.due_date.isoformat() if task.due_date else None,
            ),
        )
        task_id = cursor.lastrowid
        row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        return _row_to_dict(row)

def list_tasks(status: Optional[TaskStatus] = None) -> List[dict]:
    with get_db_connection() as conn:
        if status is not None:
            rows = conn.execute(
                "SELECT * FROM tasks WHERE status = ? ORDER BY id DESC",
                (status.value,),
            ).fetchall()
        else:
            rows = conn.execute("SELECT * FROM tasks ORDER BY id DESC").fetchall()
        return [_row_to_dict(r) for r in rows]

def get_task(task_id: int) -> Optional[dict]:
    with get_db_connection() as conn:
        row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        return _row_to_dict(row) if row else None

def update_task(task_id: int, updates: TaskUpdate) -> Optional[dict]:
    existing = get_task(task_id)
    if not existing:
        return None

    payload = updates.model_dump(exclude_unset=True)
    if not payload:
        return existing

    new_title = payload.get("title", existing["title"])
    new_description = payload.get("description", existing["description"])
    new_status = (
        payload["status"].value
        if "status" in payload and payload["status"] is not None
        else existing["status"]
    )
    if "due_date" in payload:
        new_due_date = payload["due_date"].isoformat() if payload["due_date"] else None
    else:
        new_due_date = existing["due_date"]

    with get_db_connection() as conn:
        conn.execute(
            """
            UPDATE tasks
            SET title = ?, description = ?, status = ?, due_date = ?
            WHERE id = ?
            """,
            (new_title, new_description, new_status, new_due_date, task_id),
        )
        row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        return _row_to_dict(row)

def delete_task(task_id: int) -> bool:
    with get_db_connection() as conn:
        cursor = conn.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
        return cursor.rowcount > 0
