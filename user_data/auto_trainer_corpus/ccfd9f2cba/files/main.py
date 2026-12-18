import os

class Settings:
    PROJECT_NAME: str = "Methyl Task Manager API"
    DATABASE_URL: str = os.getenv("DATABASE_URL", "sqlite:///./tasks.db")
    SECRET_KEY: str = os.getenv("SECRET_KEY", "change-this-secret-key-in-production")
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60

settings = Settings()
