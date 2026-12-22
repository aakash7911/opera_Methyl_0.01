from contextlib import asynccontextmanager
from fastapi import FastAPI
from app.database import init_db
from app.routes import router as tasks_router

@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield

app = FastAPI(title="Task Manager API", version="1.0.0", lifespan=lifespan)
app.include_router(tasks_router)

@app.get("/")
def health_check():
    return {"status": "ok", "service": "Task Manager API"}
