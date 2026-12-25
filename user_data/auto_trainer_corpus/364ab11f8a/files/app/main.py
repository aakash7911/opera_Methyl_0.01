from contextlib import asynccontextmanager
from fastapi import FastAPI
from app.config import settings
from app.database import Base, engine
from app.errors import register_exception_handlers
from app.routers import auth, items

@asynccontextmanager
async def lifespan(_: FastAPI):
    Base.metadata.create_all(bind=engine)
    yield

app = FastAPI(title=settings.PROJECT_NAME, lifespan=lifespan)
register_exception_handlers(app)
app.include_router(auth.router)
app.include_router(items.router)

@app.get("/health")
def health_check():
    return {"status": "ok"}
