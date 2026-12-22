import logging
from fastapi import FastAPI
from app.config import settings
from app.database import engine, Base
from app import models  # noqa: F401 - ensures models are registered on Base.metadata
from app.error_handlers import register_error_handlers
from app.routers import auth, items

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)

def create_app() -> FastAPI:
    app = FastAPI(
        title=settings.APP_NAME,
        version="1.0.0",
        description="FastAPI CRUD backend with SQLite, JWT Bearer authentication, and structured error handling.",
    )

    Base.metadata.create_all(bind=engine)
    register_error_handlers(app)

    @app.get("/health", tags=["Health"])
    def health_check():
        return {"status": "ok", "service": settings.APP_NAME}

    app.include_router(auth.router)
    app.include_router(items.router)

    return app

app = create_app()
