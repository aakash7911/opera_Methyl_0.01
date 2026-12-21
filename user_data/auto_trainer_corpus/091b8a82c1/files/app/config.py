from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    app_name: str = "Gestor de Tareas API"
    database_url: str = "sqlite:///./tasks.db"

    class Config:
        env_file = ".env"

settings = Settings()
