from contextlib import asynccontextmanager
import sqlite3
from typing import List
from fastapi import FastAPI, HTTPException, status

from database import get_db, init_db
from schemas import TaskCreate, TaskResponse, TaskUpdate

@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    yield

app = FastAPI(title="Task Manager API", version="1.0.0", lifespan=lifespan)

def _row_to_task(row: sqlite3.Row) -> TaskResponse:
    return TaskResponse(
        id=row["id"],
        title=row["title"],
        description=row["description"],
        completed=bool(row["completed"]),
    )

@app.post("/tasks", response_model=TaskResponse, status_code=status.HTTP_201_CREATED)
def create_task(payload: TaskCreate) -> TaskResponse:
    try:
        with get_db() as conn:
            cursor = conn.execute(
                "INSERT INTO tasks (title, description, completed) VALUES (?, ?, ?)",
                (payload.title.strip(), payload.description, int(payload.completed)),
            )
            task_id = cursor.lastrowid
            row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
            if row is None:
                raise HTTPException(status_code=500, detail="Failed to load created task")
            return _row_to_task(row)
    except sqlite3.Error as exc:
        raise HTTPException(status_code=500, detail=f"Database error: {exc}") from exc

@app.get("/tasks", response_model=List[TaskResponse])
def list_tasks() -> List[TaskResponse]:
    try:
        with get_db() as conn:
            rows = conn.execute("SELECT * FROM tasks ORDER BY id DESC").fetchall()
            return [_row_to_task(r) for r in rows]
    except sqlite3.Error as exc:
        raise HTTPException(status_code=500, detail=f"Database error: {exc}") from exc

@app.get("/tasks/{task_id}", response_model=TaskResponse)
def get_task(task_id: int) -> TaskResponse:
    if task_id <= 0:
        raise HTTPException(status_code=400, detail="Task ID must be a positive integer")
    try:
        with get_db() as conn:
            row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
            if row is None:
                raise HTTPException(status_code=404, detail="Task not found")
            return _row_to_task(row)
    except HTTPException:
        raise
    except sqlite3.Error as exc:
        raise HTTPException(status_code=500, detail=f"Database error: {exc}") from exc

@app.patch("/tasks/{task_id}", response_model=TaskResponse)
def update_task(task_id: int, payload: TaskUpdate) -> TaskResponse:
    if task_id <= 0:
        raise HTTPException(status_code=400, detail="Task ID must be a positive integer")
    updates = payload.model_dump(exclude_unset=True)
    if not updates:
        raise HTTPException(status_code=400, detail="No fields provided for update")

    if "title" in updates and updates["title"] is not None:
        cleaned = updates["title"].strip()
        if not cleaned:
            raise HTTPException(status_code=422, detail="Title cannot be blank")
        updates["title"] = cleaned

    set_clauses = []
    params = []
    for key, value in updates.items():
        set_clauses.append(f"{key} = ?")
        params.append(int(value) if key == "completed" and value is not None else value)
    params.append(task_id)

    try:
        with get_db() as conn:
            existing = conn.execute("SELECT id FROM tasks WHERE id = ?", (task_id,)).fetchone()
            if existing is None:
                raise HTTPException(status_code=404, detail="Task not found")
            conn.execute(f"UPDATE tasks SET {', '.join(set_clauses)} WHERE id = ?", params)
            row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
            return _row_to_task(row)
    except HTTPException:
        raise
    except sqlite3.Error as exc:
        raise HTTPException(status_code=500, detail=f"Database error: {exc}") from exc

@app.delete("/tasks/{task_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_task(task_id: int) -> None:
    if task_id <= 0:
        raise HTTPException(status_code=400, detail="Task ID must be a positive integer")
    try:
        with get_db() as conn:
            cursor = conn.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
            if cursor.rowcount == 0:
                raise HTTPException(status_code=404, detail="Task not found")
    except HTTPException:
        raise
    except sqlite3.Error as exc:
        raise HTTPException(status_code=500, detail=f"Database error: {exc}") from exc
