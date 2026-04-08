from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    BOT_TOKEN: str
    DATABASE_URL: str = "sqlite+aiosqlite:///./bot_onestep.db"
    REDIS_URL: str = "redis://localhost:6379"
    GROQ_API_KEY: str = ""
    ADMIN_IDS: list[int] = []
    LOG_LEVEL: str = "INFO"

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"


settings = Settings()