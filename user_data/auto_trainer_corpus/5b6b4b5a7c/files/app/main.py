from contextlib import asynccontextmanager
from fastapi import FastAPI
from app.config import settings
from app.database import Base, engine
from app.errors import register_exception_handlers
from app.routers import auth, items

@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    yield

app = FastAPI(title=settings.APP_NAME, lifespan=lifespan)
register_exception_handlers(app)

@app.get("/health", tags=["health"])
def health_check():
    return {"status": "ok"}

app.include_router(auth.router)
app.include_router(items.router)
