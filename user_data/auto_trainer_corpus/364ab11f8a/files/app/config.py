import os

class Settings:
    PROJECT_NAME: str = "Methyl Task API"
    DATABASE_URL: str = os.getenv("DATABASE_URL", "sqlite:///./methyl_app.db")
    SECRET_KEY: str = os.getenv("SECRET_KEY", "change-this-to-a-strong-random-secret-key")
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60

settings = Settings()
