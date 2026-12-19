from typing import List
from fastapi import FastAPI, HTTPException, status
from database import get_connection, init_db
from schemas import TaskCreate, TaskOut, TaskUpdate

app = FastAPI(title="Methyl Task API", version="1.0.0")

@app.on_event("startup")
def on_startup() -> None:
    init_db()

def _row_to_task(row) -> TaskOut:
    return TaskOut(
        id=row["id"],
        title=row["title"],
        description=row["description"],
        completed=bool(row["completed"]),
    )

@app.post("/tasks", response_model=TaskOut, status_code=status.HTTP_201_CREATED)
def create_task(payload: TaskCreate) -> TaskOut:
    with get_connection() as conn:
        cursor = conn.execute(
            "INSERT INTO tasks (title, description, completed) VALUES (?, ?, 0)",
            (payload.title, payload.description),
        )
        row = conn.execute("SELECT * FROM tasks WHERE id = ?", (cursor.lastrowid,)).fetchone()
        return _row_to_task(row)

@app.get("/tasks", response_model=List[TaskOut])
def list_tasks() -> List[TaskOut]:
    with get_connection() as conn:
        rows = conn.execute("SELECT * FROM tasks ORDER BY id ASC").fetchall()
        return [_row_to_task(r) for r in rows]

@app.get("/tasks/{task_id}", response_model=TaskOut)
def get_task(task_id: int) -> TaskOut:
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Task not found")
        return _row_to_task(row)

@app.patch("/tasks/{task_id}", response_model=TaskOut)
def update_task(task_id: int, payload: TaskUpdate) -> TaskOut:
    with get_connection() as conn:
        existing = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        if not existing:
            raise HTTPException(status_code=404, detail="Task not found")

        title = payload.title if payload.title is not None else existing["title"]
        description = payload.description if payload.description is not None else existing["description"]
        completed_val = (
            int(payload.completed) if payload.completed is not None else existing["completed"]
        )

        conn.execute(
            "UPDATE tasks SET title = ?, description = ?, completed = ? WHERE id = ?",
            (title, description, completed_val, task_id),
        )
        updated = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        return _row_to_task(updated)

@app.delete("/tasks/{task_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_task(task_id: int) -> None:
    with get_connection() as conn:
        cursor = conn.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Task not found")
