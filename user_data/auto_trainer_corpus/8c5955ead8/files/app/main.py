from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.routes import auth, items
from app.core.config import settings
from app.core.exceptions import register_exception_handlers
from app.db.session import Base, engine
from app.models import models  # noqa: F401 - ensures metadata includes all models

@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    yield

def create_app() -> FastAPI:
    app = FastAPI(title=settings.app_name, lifespan=lifespan)
    register_exception_handlers(app)
    app.include_router(auth.router)
    app.include_router(items.router)

    @app.get("/health", tags=["Health"])
    def health_check():
        return {"status": "ok"}

    return app

app = create_app()
