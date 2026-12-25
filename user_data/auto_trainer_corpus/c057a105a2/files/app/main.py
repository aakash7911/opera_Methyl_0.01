from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.config import settings
from app.database import Base, engine
from app.exceptions import register_exception_handlers
from app.routers import auth_router, items_router

@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    yield

app = FastAPI(
    title=settings.APP_NAME,
    version="1.0.0",
    lifespan=lifespan,
)

register_exception_handlers(app)

app.include_router(auth_router.router)
app.include_router(items_router.router)

@app.get("/health", tags=["Health"])
def health_check():
    return {"status": "ok"}
