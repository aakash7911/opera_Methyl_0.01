from typing import Dict, List
from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.auth import (
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)
from app.models import (
    TaskCreate,
    TaskOut,
    TaskUpdate,
    TokenResponse,
    UserLogin,
    UserRegister,
)

app = FastAPI(title="Task Manager API", version="1.0.0")
security = HTTPBearer()

users_db: Dict[str, str] = {}
tasks_db: Dict[int, TaskOut] = {}
task_id_counter: int = 1

def get_current_user(credentials: HTTPAuthorizationCredentials = Depends(security)) -> str:
    token = credentials.credentials
    username = decode_access_token(token)
    if not username or username not in users_db:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="अमान्य या समाप्त टोकन",
        )
    return username

@app.post("/register", status_code=status.HTTP_201_CREATED)
def register_user(payload: UserRegister) -> dict:
    if payload.username in users_db:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="यह यूज़रनेम पहले से मौजूद है",
        )
    users_db[payload.username] = hash_password(payload.password)
    return {"message": "यूज़र सफलतापूर्वक पंजीकृत हो गया", "username": payload.username}

@app.post("/login", response_model=TokenResponse)
def login_user(payload: UserLogin) -> TokenResponse:
    hashed = users_db.get(payload.username)
    if not hashed or not verify_password(payload.password, hashed):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="गलत यूज़रनेम या पासवर्ड",
        )
    token = create_access_token(data={"sub": payload.username})
    return TokenResponse(access_token=token)

@app.post("/tasks", response_model=TaskOut, status_code=status.HTTP_201_CREATED)
def create_task(payload: TaskCreate, current_user: str = Depends(get_current_user)) -> TaskOut:
    global task_id_counter
    new_task = TaskOut(
        id=task_id_counter,
        owner=current_user,
        title=payload.title,
        description=payload.description,
        completed=payload.completed,
    )
    tasks_db[task_id_counter] = new_task
    task_id_counter += 1
    return new_task

@app.get("/tasks", response_model=List[TaskOut])
def list_tasks(current_user: str = Depends(get_current_user)) -> List[TaskOut]:
    return [task for task in tasks_db.values() if task.owner == current_user]

@app.get("/tasks/{task_id}", response_model=TaskOut)
def get_task(task_id: int, current_user: str = Depends(get_current_user)) -> TaskOut:
    task = tasks_db.get(task_id)
    if not task or task.owner != current_user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="टास्क नहीं मिला")
    return task

@app.patch("/tasks/{task_id}", response_model=TaskOut)
def update_task(
    task_id: int,
    payload: TaskUpdate,
    current_user: str = Depends(get_current_user),
) -> TaskOut:
    task = tasks_db.get(task_id)
    if not task or task.owner != current_user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="टास्क नहीं मिला")
    updated = task.model_copy(
        update={k: v for k, v in payload.model_dump(exclude_unset=True).items()}
    )
    tasks_db[task_id] = updated
    return updated

@app.delete("/tasks/{task_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_task(task_id: int, current_user: str = Depends(get_current_user)) -> None:
    task = tasks_db.get(task_id)
    if not task or task.owner != current_user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="टास्क नहीं मिला")
    del tasks_db[task_id]
