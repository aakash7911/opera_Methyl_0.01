from contextlib import asynccontextmanager
from typing import List
from fastapi import FastAPI, HTTPException, status

import database
from models import TaskCreate, TaskResponse, TaskUpdate

@asynccontextmanager
async def lifespan(app: FastAPI):
    database.init_db()
    yield

app = FastAPI(title="Task Manager API", version="1.0.0", lifespan=lifespan)

@app.post("/tasks", response_model=TaskResponse, status_code=status.HTTP_201_CREATED)
def add_task(payload: TaskCreate):
    return database.create_task(
        title=payload.title,
        description=payload.description or "",
        completed=payload.completed,
    )

@app.get("/tasks", response_model=List[TaskResponse])
def read_tasks():
    return database.list_tasks()

@app.get("/tasks/{task_id}", response_model=TaskResponse)
def read_task(task_id: int):
    task = database.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    return task

@app.put("/tasks/{task_id}", response_model=TaskResponse)
def edit_task(task_id: int, payload: TaskUpdate):
    updated = database.update_task(
        task_id=task_id,
        title=payload.title,
        description=payload.description,
        completed=payload.completed,
    )
    if not updated:
        raise HTTPException(status_code=404, detail="Task not found")
    return updated

@app.delete("/tasks/{task_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_task(task_id: int):
    deleted = database.delete_task(task_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Task not found")
    return None
