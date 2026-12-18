from contextlib import asynccontextmanager
from typing import List, Optional
from fastapi import FastAPI, HTTPException, Query, status
from app import crud
from app.database import init_db
from app.models import TaskCreate, TaskResponse, TaskStatus, TaskUpdate

@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    yield

app = FastAPI(title="Gestor de Tareas API", version="1.0.0", lifespan=lifespan)

@app.post("/tasks", response_model=TaskResponse, status_code=status.HTTP_201_CREATED)
def create_task_endpoint(task: TaskCreate):
    return crud.create_task(task)

@app.get("/tasks", response_model=List[TaskResponse])
def list_tasks_endpoint(task_status: Optional[TaskStatus] = Query(default=None, alias="status")):
    return crud.list_tasks(status=task_status)

@app.get("/tasks/{task_id}", response_model=TaskResponse)
def get_task_endpoint(task_id: int):
    task = crud.get_task(task_id)
    if not task:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tarea no encontrada")
    return task

@app.patch("/tasks/{task_id}", response_model=TaskResponse)
def update_task_endpoint(task_id: int, updates: TaskUpdate):
    task = crud.update_task(task_id, updates)
    if not task:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tarea no encontrada")
    return task

@app.delete("/tasks/{task_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_task_endpoint(task_id: int):
    deleted = crud.delete_task(task_id)
    if not deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tarea no encontrada")
    return None
