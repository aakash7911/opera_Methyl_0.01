import os

class Settings:
    APP_NAME: str = "Task CRUD API"
    DATABASE_PATH: str = os.getenv("DATABASE_PATH", "app.db")
    JWT_SECRET_KEY: str = os.getenv("JWT_SECRET_KEY", "change-this-secret-in-production")
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "60"))

settings = Settings()
