from fastapi import FastAPI
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError
from app.config import settings
from app.database import Base, engine
from app.routes.tasks import router as tasks_router

Base.metadata.create_all(bind=engine)

app = FastAPI(title=settings.app_name)

@app.exception_handler(SQLAlchemyError)
async def sqlalchemy_exception_handler(_, exc: SQLAlchemyError):
    return JSONResponse(
        status_code=500,
        content={"detail": f"Error de base de datos: {str(exc)}"},
    )

@app.get("/health")
def health_check():
    return {"status": "ok", "app": settings.app_name}

app.include_router(tasks_router)
